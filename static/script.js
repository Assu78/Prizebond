// form niceties: when user clicks Replace, open file chooser
document.addEventListener('DOMContentLoaded', () => {
  const replaceBtn = document.getElementById('replaceBtn');
  const fileInput = document.getElementById('fileInput');
  if (replaceBtn && fileInput) {
    replaceBtn.addEventListener('click', () => fileInput.click());
  }

  // disable check button on submit to prevent double submits
  const form = document.getElementById('checkerForm');
  const checkBtn = document.getElementById('checkBtn');
  if (form && checkBtn) {
    form.addEventListener('submit', () => {
      checkBtn.disabled = true;
      checkBtn.innerText = 'Checking...';
    });
  }
});
