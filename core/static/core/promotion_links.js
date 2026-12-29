const promotionBuilder = document.getElementById("promotion-builder");
if (promotionBuilder) {
    const channel = document.getElementById("promotion-channel");
    const campaign = document.getElementById("promotion-campaign");
    const lesson = document.getElementById("promotion-lesson");
    const variant = document.getElementById("promotion-variant");
    const output = document.getElementById("promotion-generated");
    function refreshPromotionUrl() {
        const url = new URL(channel.value);
        url.searchParams.set("utm_campaign", campaign.value);
        for (const option of lesson.options) {
            option.disabled = !!option.value && option.dataset.campaign !== campaign.value;
        }
        if (lesson.selectedOptions[0]?.disabled) lesson.value = "";
        lesson.disabled = !Array.from(lesson.options).some(option => option.value && !option.disabled);
        if (lesson.value) url.searchParams.set("lesson", lesson.value);
        if (variant.value) url.searchParams.set("utm_content", variant.value);
        output.value = url.href;
    }
    promotionBuilder.addEventListener("change", refreshPromotionUrl);
    refreshPromotionUrl();
    promotionBuilder.hidden = false;
}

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
