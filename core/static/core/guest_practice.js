/* Save optional confidence without navigating away from the explanation. */
document.querySelectorAll('.guest-confidence').forEach(function (section) {
  const form = section.closest('form');
  const status = section.querySelector('[role="status"]');
  let saving = false;
  section.addEventListener('click', async function (event) {
    const button = event.target.closest('button[name="confidence"]');
    if (!button) return;
    event.preventDefault();
    if (saving) return;
    saving = true;
    const controls = Array.from(form.querySelectorAll('button[type="submit"], button.main-button'));
    const data = new FormData(form);
    data.set('action', 'confidence');
    data.set('confidence', button.getAttribute('aria-pressed') === 'true' ? '' : button.value);
    controls.forEach(function (control) { control.disabled = true; });
    status.textContent = '반영 중이에요…';
    const controller = new AbortController();
    const timeout = setTimeout(function () { controller.abort(); }, 12000);
    try {
      const response = await fetch(form.getAttribute('action') || window.location.href, {
        method: 'POST', body: data, credentials: 'same-origin', signal: controller.signal,
        headers: {'X-Requested-With': 'XMLHttpRequest'}
      });
      if (response.redirected) throw new Error('문제 상태가 변경됐어요. 새로고침 후 다시 선택해 주세요.');
      const result = await response.json();
      if (!response.ok || !result.saved) throw new Error(result.error || '선택을 반영하지 못했어요. 다시 눌러 주세요.');
      const review = document.querySelector('[data-first-review-button]');
      if (review) review.hidden = !result.confidence;
      section.querySelectorAll('button[name="confidence"]').forEach(function (control) {
        control.setAttribute('aria-pressed', String(control.value === result.confidence));
      });
      status.textContent = result.confidence ? '✓ 이 체험에 반영했어요. 복습할 문제로 안내합니다.' : '선택을 해제했어요. 필요하면 다시 선택할 수 있어요.';
    } catch (error) {
      status.textContent = error.name === 'AbortError' ? '응답이 늦어지고 있어요. 연결을 확인하고 다시 눌러 주세요.'
        : error instanceof TypeError || error instanceof SyntaxError
        ? '연결을 확인하고 다시 눌러 주세요. 선택을 반영하지 못했어요.' : error.message;
    } finally {
      clearTimeout(timeout);
      saving = false;
      controls.forEach(function (control) { control.disabled = false; });
    }
  });
});

// Open the requested explanation without expanding every result at once.
document.querySelectorAll('a[href^="#review-"]').forEach(function (link) {
  link.addEventListener('click', function () {
    const target = document.getElementById(link.getAttribute('href').slice(1));
    const details = target && target.closest('details');
    if (details) details.open = true;
  });
});
// The guest explicitly requested saving before signing in; keep the write as POST.
const saveContinuation = document.querySelector('form[data-auto-save]');
if (saveContinuation) {
  const submit = saveContinuation.querySelector('button[value="save"], button[value="save_first"]');
  if (typeof saveContinuation.requestSubmit === 'function') saveContinuation.requestSubmit(submit);
  else submit.click();
}
