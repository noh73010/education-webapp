/* Drafts are not graded. A stable server receipt makes a repeated POST safe. */
(() => {
  const form = document.getElementById('mission-answer-form');
  if (!form) return;
  const status = document.getElementById('draft-status');
  const retryButton = document.getElementById('draft-retry');
  const finalDialog = document.getElementById('final-submit-dialog');
  const buttons = [
    ...form.querySelectorAll('button[type="submit"]'),
    ...document.querySelectorAll(`button[type="submit"][form="${form.id}"]`),
  ];
  const revisionField = form.elements.draft_revision;
  let revision = revisionField?.value || '';
  const key = 'mission-draft:' + form.elements.work_token.value;
  const allowed = ['submitted_answer', 'submitted_answers', 'is_correct', 'confidence_level'];
  let timer, queue = Promise.resolve(), submitting = false, lastSubmitter = null;
  const showRetry = (show = true) => {
    if (retryButton) retryButton.hidden = !show;
  };
  let dirty = false;
  const restore = (answers) => {
    for (const name of allowed) {
      if (!answers[name]) continue;
      const fields = [...form.querySelectorAll(`[name="${name}"]`)];
      fields.forEach((field, index) => {
        if (field.type === 'radio' || field.type === 'checkbox') field.checked = answers[name].includes(field.value);
        else field.value = answers[name][index] || '';
      });
    }
  };
  restore(JSON.parse(document.getElementById('draft-answers').textContent));
  try {
    const local = JSON.parse(sessionStorage.getItem(key));
    const sameBase = local && (Object.prototype.hasOwnProperty.call(local, 'baseRevision')
      ? (local.baseRevision === revision || Date.parse(local.baseRevision) === Date.parse(revision))
      : (!form.dataset.serverUpdated || local.at > Date.parse(form.dataset.serverUpdated)));
    if (sameBase) {
      restore(local.answers);
      dirty = true;
      status.textContent = '이 기기에 남아 있던 답안을 복원했어요. 답안을 다시 선택하면 서버에 저장합니다.';
    }
  } catch (_) { /* Private browsing/storage restrictions do not block learning. */ }
  const capture = () => {
    const data = new FormData(form), answers = {};
    for (const name of allowed) answers[name] = data.getAll(name);
    try { sessionStorage.setItem(key, JSON.stringify({answers, at: Date.now(), baseRevision: revision})); } catch (_) {}
    return data;
  };
  let leaving = false;
  const save = () => {
    if (!dirty || submitting || leaving) return;
    const data = capture();
    dirty = false;
    queue = queue.catch(() => {}).then(async () => {
      if (submitting) return;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      try {
        if (revisionField) data.set('draft_revision', revision);
        const response = await fetch(form.dataset.draftUrl, {method: 'POST', body: data, credentials: 'same-origin', signal: controller.signal, keepalive: true});
        if (response.status === 409) {
          status.textContent = (await response.json()).error;
          showRetry(false);
          return;
        }
        if (!response.ok || response.redirected) throw new Error('not saved');
        const result = await response.json();
        if (result.revision) {
          revision = result.revision;
          if (revisionField) revisionField.value = revision;
          try {
            const local = JSON.parse(sessionStorage.getItem(key));
            if (local) { local.baseRevision = revision; sessionStorage.setItem(key, JSON.stringify(local)); }
          } catch (_) {}
        }
        status.textContent = result.submitted ? '이미 제출된 답안입니다.' : '답안을 임시 저장했어요. 아직 제출하거나 채점하지 않았습니다.';
        showRetry(false);
        // Keep local fallback until submission; local storage is scoped to this unique work token.
      } catch (_) {
        dirty = true;
        status.textContent = '저장하지 못했어요. 답안은 이 기기에 남아 있으며, 다시 선택하거나 인터넷 연결이 돌아오면 다시 저장합니다.';
        showRetry();
      } finally {
        clearTimeout(timeout);
      }
    });
  };
  form.addEventListener('input', () => {
    dirty = true;
    lastSubmitter = null;
    capture();
    status.textContent = '저장 중…';
    clearTimeout(timer);
    timer = setTimeout(save, 500);
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden' && !submitting) {
      clearTimeout(timer);
      save();
    }
  });
  window.addEventListener('online', save);
  window.addEventListener('offline', () => { status.textContent = '오프라인입니다. 답안은 이 탭에 유지되지만 제출은 연결 후 가능합니다.'; });
  function applyReview(button, result) {
    revision = result.revision;
    revisionField.value = revision;
    button.value = result.marked ? 'unmark_review' : 'mark_review';
    button.setAttribute('aria-pressed', String(result.marked));
    button.textContent = result.marked ? '★ 다시 보기 해제' : '☆ 나중에 다시 보기';
    const current = document.querySelector('.exam-question-number[aria-current="step"]');
    current.classList.toggle('is-marked', result.marked);
    current.classList.toggle('is-answered', result.answered);
    current.textContent = current.value;
    if (result.marked) {
      const star = document.createElement('span');
      star.setAttribute('aria-hidden', 'true');
      star.textContent = '★';
      current.append(star);
    }
    current.setAttribute('aria-label', current.value + '번, ' + (result.answered ? '응답' : '미응답')
      + (result.marked ? ', 나중에 다시 볼 문제' : ''));
    const finalButton = document.getElementById('open-final-submit-dialog');
    finalButton.dataset.answeredCount = result.answered_count;
    finalButton.dataset.currentAnswered = result.answered ? '1' : '0';
    document.getElementById('desk-answered').textContent = result.answered_count;
    document.getElementById('desk-unanswered').textContent = Number(finalButton.dataset.totalCount) - result.answered_count;
    document.querySelectorAll('[data-marked-count]').forEach(el => { el.textContent = result.marked_count; });
  }

  const submit = async (submitter) => {
    if (submitting) return;
    lastSubmitter = submitter;
    if (!navigator.onLine) {
      if (finalDialog?.open) finalDialog.close();
      status.textContent = '인터넷 연결 후 다시 시도해 주세요. 선택한 답안은 이 기기에 남아 있습니다.';
      showRetry();
      return;
    }
    const inlineReview = form.dataset.examNavigation && ['mark_review', 'unmark_review'].includes(submitter?.value);
    const data = capture();
    if (submitter?.name) data.append(submitter.name, submitter.value);
    clearTimeout(timer);
    submitting = true;
    const enabledButtons = buttons.filter(button => !button.disabled);
    enabledButtons.forEach(button => { button.disabled = true; });
    showRetry(false);
    if (finalDialog?.open) finalDialog.close();
    if (!inlineReview) status.textContent = '답안과 이동 상태를 저장하고 있어요…';

    // Keep draft and navigation writes ordered. Otherwise a slow draft POST can
    // contend with the next POST on SQLite and make a successful click look lost.
    await queue.catch(() => {});
    if (!inlineReview) status.textContent = '답안과 이동 상태를 저장하고 있어요…';

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
      if (revisionField) data.set('draft_revision', revision);
      const destination = submitter?.getAttribute('formaction') || form.getAttribute('action') || window.location.href;
      const response = await fetch(destination, {
        headers: form.dataset.examNavigation ? {'X-Exam-Navigation': '1', 'X-Inline-Review': inlineReview ? '1' : '0'} : {},
        method: 'POST', body: data, credentials: 'same-origin', signal: controller.signal,
      });
      let nextUrl;
      if (response.ok && form.dataset.examNavigation && response.headers.get('content-type')?.includes('application/json')) {
        const result = await response.json();
        if (inlineReview && typeof result.marked === 'boolean') {
          applyReview(submitter, result);
          if (status.textContent === '저장 중…') status.textContent = '답안을 저장했어요.';
          lastSubmitter = null;
          return;
        }
        nextUrl = result.destination;
      } else if (response.ok && response.redirected && !response.url.includes('/login/')) {
        nextUrl = response.url;
      }
      if (nextUrl) {
        leaving = true;
        try { sessionStorage.removeItem(key); } catch (_) {}
        window.location.assign(nextUrl);
        return;
      }
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      status.textContent = html.getElementById('submission-error')?.textContent.trim()
        || `저장 요청을 완료하지 못했어요 (HTTP ${response.status}). 선택한 답안은 유지됩니다.`;
      showRetry(response.status !== 409);
    } catch (_) {
      status.textContent = '통신이 끊겨 저장 결과를 확인하지 못했어요. 선택한 답안은 유지되며, 같은 동작을 다시 시도해도 중복 채점되지 않습니다.';
      showRetry();
    } finally {
      clearTimeout(timeout);
      if (!leaving) {
        submitting = false;
        enabledButtons.forEach(button => { button.disabled = false; });
        if (inlineReview && document.activeElement === document.body) submitter.focus({preventScroll: true});
        if (inlineReview && dirty) save();
      }
    }
  };

  window.addEventListener('pageshow', event => {
    if (event.persisted && leaving) window.location.reload();
  });

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    submit(event.submitter);
  });

  retryButton?.addEventListener('click', () => {
    status.textContent = '다시 저장 중…';
    showRetry(false);
    if (lastSubmitter) submit(lastSubmitter);
    else save();
  });
})();
