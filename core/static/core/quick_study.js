const quickTimer = document.querySelector('[data-quick-until]');
if (quickTimer) {
    const deadline = Number(quickTimer.dataset.quickUntil) * 1000;
    const timeLabel = quickTimer.querySelector('[data-time-left]');
    const status = quickTimer.querySelector('[role="status"]');
    const update = () => {
        const seconds = Math.min(60, Math.max(0, Math.ceil((deadline - Date.now()) / 1000)));
        timeLabel.textContent = `${seconds}초 남음`;
        if (seconds === 0) {
            quickTimer.removeAttribute('data-running');
            status.textContent = '1분 목표 시간이 지났어요. 풀던 답안을 계속 제출할 수 있어요.';
            return;
        }
        window.setTimeout(update, 250);
    };
    quickTimer.setAttribute('data-running', '');
    update();
}
