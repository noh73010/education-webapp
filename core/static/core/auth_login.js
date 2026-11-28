const passwordToggle = document.querySelector('[data-password-toggle]');
if (passwordToggle) {
  passwordToggle.addEventListener('click', function () {
    const input = document.getElementById(passwordToggle.getAttribute('aria-controls'));
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    passwordToggle.setAttribute('aria-pressed', String(reveal));
    passwordToggle.setAttribute('aria-label', reveal ? '비밀번호 숨기기' : '비밀번호 표시');
    passwordToggle.textContent = reveal ? '숨기기' : '보기';
  });
}
