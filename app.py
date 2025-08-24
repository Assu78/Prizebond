from flask import Flask, render_template, request, redirect, url_for, session
from bs4 import BeautifulSoup
import requests
import io
import pandas as pd
import re
import time
from flask_babel import Babel, get_locale, _


# ----------------- Flask Setup -----------------
app = Flask(__name__)
app.secret_key = "your_secret_key_here"  # <-- Needed for session to store language

# ----------------- Babel Setup -----------------
babel = Babel(app)


babel = Babel(app, locale_selector=lambda: session.get('lang', 'en'))



@app.context_processor
def inject_locale():
    return {'current_locale': str(session.get('lang', 'en'))}

# ----------------- Cache Setup -----------------
find_cache = {}
CACHE_EXPIRY = 60 * 60  # 1 hour

# --- Scrape numbers function ---
def scrape_numbers(url):
    try:
        page = requests.get(url, timeout=10)
        if page.status_code != 200:
            return [], [], [], f"❌ Could not retrieve data from {url} (HTTP {page.status_code})"

        soup = BeautifulSoup(page.content, 'html.parser')
        first_prize, second_prize, third_prize = [], [], []

        if "urdupoint.com" in url:
            nums = soup.find_all("span", class_="show_num")
            numbers = [n.text.strip() for n in nums]
            if len(numbers) >= 3:
                first_prize = numbers[:1]
                second_prize = numbers[1:2]
                third_prize = numbers[2:]

        elif "allprizebond.pk" in url:
            first = soup.find_all("div", class_="first-draw-list")
            second = soup.find_all("div", class_="second-draw-list")
            third = soup.find_all("div", class_="third-draw-list")
            first_prize = [n.text.strip() for n in first]
            second_prize = [n.text.strip() for n in second]
            third_prize = [n.text.strip() for n in third]

        elif "forextrading.pk" in url:
            first = soup.find_all("td", class_="first_td")
            second = soup.find_all("td", class_="second_td")
            third = soup.find_all("td", class_="third_td")
            first_prize = [n.text.strip() for n in first]
            second_prize = [n.text.strip() for n in second]
            third_prize = [n.text.strip() for n in third]

        else:
            return [], [], [], "❌ Unsupported website. Please use one of the listed sources."

        if not (first_prize or second_prize or third_prize):
            return [], [], [], "⚠ No prize bond numbers found. The website may not be updated yet."

        return first_prize, second_prize, third_prize, None

    except requests.exceptions.RequestException:
        return [], [], [], "❌ Could not connect to the website. Please check the link."
    except Exception as e:
        return [], [], [], f"⚠ Error parsing numbers: {str(e)}"

# ----------------- Routes -----------------
@app.route("/")
def home():
    return redirect(url_for('index'))

@app.route("/set_lang/<lang>")
def set_lang(lang):
    if lang in ['en', 'ur']:
        session['lang'] = lang
    return redirect(request.referrer or url_for('index'))

@app.route("/index", methods=["GET", "POST"])
def index():
    first_prize, second_prize, third_prize = [], [], []
    matched_numbers = []
    error_file = None
    error_url = None
    file_content = None

    if request.method == "POST":
        url = request.form.get("url", "").strip()

        # --- Validate file upload first ---
        uploaded_file = request.files.get("file")
        if not uploaded_file or uploaded_file.filename == "":
            error_file = _("Please upload a .txt or .xlsx file containing your bond numbers.")
        else:
            try:
                if uploaded_file.filename.endswith(".txt"):
                    file_content = uploaded_file.read().decode("utf-8").split()
                elif uploaded_file.filename.endswith(".xlsx"):
                    df = pd.read_excel(io.BytesIO(uploaded_file.read()), header=None)
                    file_content = df[0].astype(str).tolist()
                else:
                    error_file = _("Only .txt or .xlsx files are allowed.")
            except Exception:
                error_file = _("Could not read the uploaded file. Please check the format.")

        # --- Validate URL only if file passed ---
        if not error_file:
            if not url:
                error_url = _("Please provide a valid prize bond result link.")
            else:
                first_prize, second_prize, third_prize, url_error = scrape_numbers(url)
                if url_error:
                    error_url = _(url_error)

        # --- Show results only if BOTH are valid ---
        if not error_url and not error_file and file_content:
            all_winning_numbers = set(first_prize + second_prize + third_prize)
            matched_numbers = list(all_winning_numbers & set(file_content))
            matched_numbers.sort()

    return render_template(
        "index.html",
        first_prize=first_prize,
        second_prize=second_prize,
        third_prize=third_prize,
        matched_numbers=matched_numbers,
        error_file=error_file,
        error_url=error_url
    )



# ----------------- Find Bond Route (unchanged) -----------------
@app.route("/find", methods=["GET", "POST"])
def find_bond():
    import re, time
    result_data = []
    error_message = None
    draws_checked = 0  # how many draw pages we actually checked

    # Provide the dropdown options to the template
    series_dict = {
        "100 Series": "https://www.forextrading.pk/prizebond/100-draw-result/",
        "200 Series": "https://www.forextrading.pk/prizebond/200-draw-result/",
        "750 Series": "https://www.forextrading.pk/prizebond/750-draw-result/",
        "1500 Series": "https://www.forextrading.pk/prizebond/1500-draw-result/",
        "7500 Series": "https://www.forextrading.pk/prizebond/7500-draw-result/",
        "15000 Series": "https://www.forextrading.pk/prizebond/15000-draw-result/",
        "25000 Series": "https://www.forextrading.pk/prizebond/25000-draw-result/",
        "25000 Premium": "https://www.forextrading.pk/prizebond/25000-premium-draw-result/",
        "40000 Series": "https://www.forextrading.pk/prizebond/40000-draw-result/"
    }

    # Per-series draw limits
    draw_limit_dict = {
        series_dict["100 Series"]: 25,
        series_dict["200 Series"]: 25,
        series_dict["750 Series"]: 25,
        series_dict["1500 Series"]: 25,
        series_dict["7500 Series"]: 25,
        series_dict["15000 Series"]: 10,
        series_dict["25000 Series"]: 10,
        series_dict["25000 Premium"]: 10,
        series_dict["40000 Series"]: 10,
    }

    # Helper: get cached or scrape draw results
    def get_cached_draw_results(series_url, max_draws):
        CACHE_EXPIRY = 3600  # 1 hour
        now = time.time()
        if series_url in find_cache:
            cached_time, cached_data = find_cache[series_url]
            if now - cached_time < CACHE_EXPIRY:
                return cached_data

        draw_results = []
        try:
            res = requests.get(series_url, timeout=10)
            if res.status_code != 200:
                return draw_results

            soup = BeautifulSoup(res.text, "html.parser")
            draw_links = soup.select("a.view_bond_link")[:max_draws]

            for link in draw_links:
                href = link.get("href")
                if not href:
                    continue
                draw_url = href if href.startswith("http") else "https://www.forextrading.pk" + href
                try:
                    draw_res = requests.get(draw_url, timeout=10)
                    if draw_res.status_code != 200:
                        continue
                    draw_soup = BeautifulSoup(draw_res.text, "html.parser")

                    # Full page text
                    full_text = draw_soup.get_text(" ", strip=True)

                    # ----------------- Extract DATE -----------------
                    draw_date = "Unknown Date"
                    date_patterns = [
                        r'(\d{2}-\d{2}-\d{4})',
                        r'(\d{2}/\d{2}/\d{4})',
                        r'([0-3]?\d\s+[A-Za-z]{3,9}\s+\d{4})',
                        r'([A-Za-z]{3,9}\s+[0-3]?\d,\s*\d{4})'
                    ]
                    for pat in date_patterns:
                        m = re.search(pat, full_text)
                        if m:
                            draw_date = m.group(1).strip()
                            break

                    # ----------------- Extract CITY -----------------
                    city = ""
                    city_patterns = [
                        r'held at\s+([A-Za-z\s]+?)(?:\s+on|\s+dated|$)',
                        r'at\s+([A-Za-z\s]+?)(?:\s+on|\s+dated|$)',
                        r'Draw\s*#?\s*\d+\s*([A-Za-z\s]+)'
                    ]
                    for cpat in city_patterns:
                        mcity = re.search(cpat, full_text, flags=re.IGNORECASE)
                        if mcity:
                            city = mcity.group(1).strip()
                            break
                    if not city:
                        known_cities = ["Karachi", "Lahore", "Multan", "Faisalabad", "Rawalpindi",
                                        "Quetta", "Hyderabad", "Peshawar", "Muzaffarabad", "Bahawalpur"]
                        for c in known_cities:
                            if re.search(rf'\b{c}\b', full_text, flags=re.IGNORECASE):
                                city = c
                                break
                    if not city:
                        city = "Unknown City"

                    numbers_text = full_text
                    draw_results.append({"url": draw_url, "date": draw_date, "city": city, "text": numbers_text})

                except Exception:
                    continue

            find_cache[series_url] = (now, draw_results)

        except Exception:
            return draw_results

        return draw_results

    # Handle form submission
    if request.method == "POST":
        numbers_input = request.form.get("bond_numbers", "").strip()
        selected_series = request.form.get("series", "")

        if not numbers_input:
            error_message = _("⚠️ Please enter at least one 6-digit bond number.")
        elif not selected_series:
            error_message = _("⚠️ Please select a prize bond series.")
        else:
            try:
                user_numbers = [n.strip() for n in numbers_input.replace(",", " ").split() if n.strip().isdigit()]
                if not user_numbers or not all(len(n) == 6 for n in user_numbers):
                    error_message = _("⚠️ All bond numbers must be 6 digits.")
                else:
                    limit = draw_limit_dict.get(selected_series, 10)
                    draw_results = get_cached_draw_results(selected_series, limit)

                    draws_checked = len(draw_results)

                    for draw in draw_results:
                        matches = [num for num in user_numbers if num in draw["text"]]
                        for mnum in matches:
                            result_data.append({
                                "number": mnum,
                                "date": draw["date"],
                                "city": draw["city"],
                                "link": draw["url"]
                            })

                    if not result_data and not error_message:
                        # Fixed: use % after _() for dynamic translation
                        error_message = _("❌ No matches found in the latest %(draws)d draws.") % {"draws": draws_checked}

            except Exception as e:
                error_message = _("⚠️ Unexpected error: %(err)s") % {"err": str(e)}

    return render_template(
        "find.html",
        result_data=result_data,
        error_message=error_message,
        draws_checked=draws_checked,
        series_dict=series_dict
    )


# ----------------- Run App -----------------
if __name__ == "__main__":
    app.run(debug=True)
