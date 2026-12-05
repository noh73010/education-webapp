document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy-promotion]");
    if (!button) return;
    const input = document.getElementById(button.dataset.copyPromotion);
    const status = document.getElementById("promotion-copy-status");
    try {
        await navigator.clipboard.writeText(input.value);
        status.textContent = "홍보 주소를 복사했습니다.";
    } catch {
        input.focus();
        input.select();
        status.textContent = "주소를 선택했습니다. 길게 누르거나 복사 단축키를 사용하세요.";
    }
});
