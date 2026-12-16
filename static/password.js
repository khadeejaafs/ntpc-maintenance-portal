// Show/hide buttons for password fields + live "passwords match" check.
document.querySelectorAll('.pw-toggle').forEach(btn => {
  btn.addEventListener('click', () => {
    const input = document.getElementById(btn.dataset.target);
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    btn.innerHTML = show ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
    btn.title = show ? 'Hide password' : 'Show password';
  });
});

function passwordHelper(pwId, confirmId, lengthHintId, matchHintId, submitId) {
  const pw = document.getElementById(pwId), pw2 = document.getElementById(confirmId);
  const lenHint = document.getElementById(lengthHintId), matchHint = document.getElementById(matchHintId);
  const submit = document.getElementById(submitId);

  function check() {
    const longEnough = pw.value.length >= 6;
    lenHint.textContent = pw.value ? (longEnough ? '✓ Length OK' : `${6 - pw.value.length} more character(s) needed`) : 'At least 6 characters';
    lenHint.className = pw.value ? (longEnough ? 'text-success' : 'text-danger') : 'text-muted';

    let match = false;
    if (!pw2.value) { matchHint.innerHTML = '&nbsp;'; matchHint.className = 'text-muted'; }
    else if (pw.value === pw2.value) { match = true; matchHint.textContent = '✓ Passwords match'; matchHint.className = 'text-success'; }
    else { matchHint.textContent = '✗ Passwords do not match'; matchHint.className = 'text-danger'; }

    pw2.setCustomValidity(pw2.value && !match ? 'Passwords do not match' : '');
    submit.disabled = !(longEnough && match);
    submit.style.opacity = submit.disabled ? .6 : 1;
  }
  pw.addEventListener('input', check);
  pw2.addEventListener('input', check);
  check();
}
