document.querySelectorAll('[data-password-toggle]').forEach(function (passwordToggle) {
  const fieldLabel = passwordToggle.getAttribute('aria-label').replace(/ 표시$/, '');
  passwordToggle.addEventListener('click', function () {
    const input = document.getElementById(passwordToggle.getAttribute('aria-controls'));
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    passwordToggle.setAttribute('aria-pressed', String(reveal));
    passwordToggle.setAttribute('aria-label', fieldLabel + (reveal ? ' 숨기기' : ' 표시'));
    passwordToggle.textContent = reveal ? '숨기기' : '보기';
  });
});
