document.querySelectorAll('[data-study-share]').forEach(function (link) {
  link.addEventListener('click', async function (event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (!navigator.share && !navigator.clipboard) return;
    event.preventDefault();
    const section = link.closest('section');
    const status = section.querySelector('[data-study-share-status]');
    const includeTip = section.querySelector('[data-share-include-tip]');
    const title = link.dataset.shareTitle || '합격한걸음 무료 체험';
    const text = includeTip && includeTip.checked ? link.dataset.shareTip : title;
    try {
      if (navigator.share) {
        await navigator.share({title: title, text: text, url: link.href});
        status.textContent = '공유 창을 열었어요.';
      } else {
        await navigator.clipboard.writeText(text + '\n' + link.href);
        status.textContent = '공부 카드 링크를 복사했어요.';
      }
    } catch (error) {
      if (error.name !== 'AbortError') status.textContent = '링크를 길게 눌러 주소를 복사하거나 카드를 열 수 있어요.';
    }
  });
});
