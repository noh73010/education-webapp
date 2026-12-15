(() => {
  const config = document.querySelector('[data-tax-metrics-url]');
  if (!config || navigator.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  const sent = new Set();
  const send = (stage, node) => {
    if (document.visibilityState !== 'visible') return;
    const source = node.dataset.taxSource || 'direct';
    const key = [stage, source, new Date().toLocaleDateString('en-CA', {timeZone:'Asia/Seoul'})].join('/');
    if (sent.has(key)) return;
    sent.add(key);
    const data = new URLSearchParams({stage, source, csrfmiddlewaretoken: config.value});
    fetch(config.dataset.taxMetricsUrl, {method:'POST', body:data, credentials:'same-origin', keepalive:true})
      .then(r => { if (!r.ok) sent.delete(key); }).catch(() => sent.delete(key));
  };
  const nodes = Array.from(document.querySelectorAll('[data-tax-stage]'));
  const visible = new Set();
  const check = node => {
    send(node.dataset.taxStage, node);
    if (node.dataset.taxStage === 'home_prompt' && node.parentElement.open) send('home_open', node);
  };
  if (!('IntersectionObserver' in window)) return;
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (entry.isIntersecting && entry.intersectionRatio >= 0.5) {
        visible.add(entry.target);
        check(entry.target);
      } else visible.delete(entry.target);
    }
  }, {threshold: [0, 0.5]});
  for (const node of nodes) {
    observer.observe(node);
    if (node.dataset.taxStage === 'home_prompt') {
      node.parentElement.addEventListener('toggle', () => { if (visible.has(node)) check(node); });
    }
  }
  document.addEventListener('visibilitychange', () => visible.forEach(check));
})();
