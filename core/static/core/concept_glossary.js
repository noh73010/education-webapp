(() => {
  const dialog = document.createElement('dialog');
  if (!dialog.showModal) return;
  dialog.id = 'lesson-definition';
  dialog.setAttribute('aria-labelledby', 'definition-title');
  dialog.innerHTML = '<h2 id="definition-title"></h2><p></p><form method="dialog"><button>읽던 문장으로</button></form>';
  const terms = JSON.parse(document.getElementById('lesson-terms').textContent);
  const pattern = new RegExp(Object.keys(terms).join('|'), 'g');
  let origin;
  for (const block of document.querySelectorAll('.theory-content, .cbt-question-card, .result-correct, .result-wrong')) {
    const seen = new Set();
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
      if (node.parentElement.closest('a,button,label,summary,script,style,h1,h2,h3')) continue;
      const value = node.textContent;
      const parts = document.createDocumentFragment();
      let offset = 0;
      for (const match of value.matchAll(pattern)) {
        const term = match[0];
        if (seen.has(term)) continue;
        seen.add(term);
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = term;
        button.className = 'lesson-term';
        button.setAttribute('aria-haspopup', 'dialog');
        button.setAttribute('aria-label', term + ' 뜻 보기');
        button.onclick = () => {
          if (!dialog.isConnected) document.body.append(dialog);
          origin = button;
          dialog.querySelector('h2').textContent = term;
          dialog.querySelector('p').textContent = terms[term];
          dialog.showModal();
        };
        parts.append(value.slice(offset, match.index), button);
        offset = match.index + term.length;
      }
      if (offset) {
        parts.append(value.slice(offset));
        node.replaceWith(parts);
      }
    }
  }
  dialog.addEventListener('close', () => origin?.focus({preventScroll:true}));
})();
