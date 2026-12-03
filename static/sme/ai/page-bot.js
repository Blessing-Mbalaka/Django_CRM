(() => {
  'use strict';
  const root = document.getElementById('sme-page-bot');
  if (!root) return;
  const el = id => document.getElementById('sme-bot-' + id);
  const base = root.dataset.api;
  const active = new Set(['queued', 'running', 'retrying']);
  const state = {page: '', conversation: null, busy: false, polling: false, sending: false, retry: null, signature: ''};
  const node = (tag, text, cls) => {const n = document.createElement(tag); if(text !== undefined) n.textContent = text; if(cls) n.className = cls; return n;};
  function requestKey() {
    if(typeof crypto.randomUUID === 'function') return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
    const hex = [...bytes].map(n => n.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
  }
  async function api(path, method = 'GET', body) {
    const response = await fetch(base + path, {method, credentials: 'same-origin', headers: {
      Accept: 'application/json', 'Content-Type': 'application/json',
      'X-CSRFToken': root.querySelector('[name=csrfmiddlewaretoken]').value
    }, body: body === undefined ? undefined : JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : Array.isArray(data) ? data.join(' ') : 'Unable to load SME Bot. Please try again.');
    return data;
  }
  function setOpen(open) {
    el('panel').hidden = !open;
    el('launch').setAttribute('aria-expanded', String(open));
    if(open) el('question').focus();
    try {sessionStorage.setItem('sme-page-bot-open', open ? '1' : '0');} catch (_) { /* Optional UI preference. */ }
  }
  function safeLink(url, text) {
    try {const u = new URL(url, location.origin); if(!['https:', 'http:'].includes(u.protocol)) return null;
      const a = node('a', text); a.href = u.href; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;
    } catch (_) {return null;}
  }
  function render(messages) {
    const signature = JSON.stringify(messages);
    if(signature === state.signature) return;
    state.signature = signature;
    const area = el('messages');
    const atBottom = area.scrollHeight - area.scrollTop - area.clientHeight < 50;
    area.replaceChildren(); el('followups').replaceChildren();
    state.busy = messages.some(message => active.has(message.status));
    messages.forEach(message => {
      area.append(node('div', message.question, 'sme-bot-message user'));
      const bubble = node('div', undefined, 'sme-bot-message assistant');
      if(message.status === 'completed') {
        bubble.append(node('div', message.result.answer || 'Your supporting records are ready.'));
        if(message.result.limitation) bubble.append(node('small', message.result.limitation));
        const sources = message.result.sources || [];
        if(sources.length) {
          const details = node('details'); details.append(node('summary', `Supporting records (${sources.length})`));
          sources.forEach(source => {const part = node('div', undefined, 'sme-bot-source');
            part.append(node('strong', `${source.id} · ${source.title}`), node('span', source.text));
            if(source.url) {const link = safeLink(source.url, 'Check original opportunity'); if(link) part.append(link);}
            details.append(part);
          }); bubble.append(details);
        }
      } else if(message.status === 'failed') {
        bubble.textContent = message.error || 'This request could not finish. Please try again.';
      } else {bubble.textContent = message.status === 'retrying' ? 'Retrying in the background…' : 'Finding your company records and preparing an answer…';}
      area.append(bubble);
    });
    const last = messages.at(-1);
    if(last?.status === 'completed') (last.result.follow_ups || []).forEach(text => {
      const button = node('button', text); button.type = 'button'; button.addEventListener('click', () => {el('question').value = text; el('question').focus();}); el('followups').append(button);
    });
    el('send').disabled = state.busy || state.sending;
    el('status').textContent = state.busy ? 'Thinking continues while you browse. If queued for a long time, ask your administrator to check the AI worker.' : '';
    if(atBottom) area.scrollTop = area.scrollHeight;
  }
  async function histories() {
    const data = await api('conversations/?path=' + encodeURIComponent(location.pathname));
    el('history').replaceChildren(node('option', 'Saved chats'));
    el('history').firstChild.value = '';
    data.conversations.forEach(c => {const option = node('option', c.title); option.value = c.id; el('history').append(option);});
    el('history').value = state.conversation || '';
    return data.conversations;
  }
  async function loadConversation(id) {
    const data = await api(`conversations/${id}/`);
    if(data.page !== state.page) return;
    state.conversation = data.id; render(data.messages); el('history').value = data.id;
  }
  async function refresh() {
    if(state.polling || document.hidden || root.hidden) return;
    state.polling = true;
    try {
      const activity = await api('activity/');
      const elsewhere = activity.messages.filter(m => m.page !== state.page && active.has(m.status));
      el('badge').hidden = !activity.messages.some(m => active.has(m.status));
      el('launch').title = elsewhere.length ? `${elsewhere.length} conversation(s) still thinking on other pages` : 'Open your company assistant';
      if(state.conversation) await loadConversation(state.conversation);
    } catch(error) {el('status').textContent = error.message;}
    finally {state.polling = false;}
  }
  el('launch').addEventListener('click', () => setOpen(el('panel').hidden));
  el('close').addEventListener('click', () => {setOpen(false); el('launch').focus();});
  root.addEventListener('keydown', event => {if(event.key === 'Escape') {setOpen(false); el('launch').focus();}});
  el('new').addEventListener('click', () => {state.conversation = null; state.retry = null; state.signature = ''; render([]); el('history').value = ''; el('question').focus();});
  el('history').addEventListener('change', () => {if(el('history').value) loadConversation(el('history').value).catch(error => {el('status').textContent = error.message;});});
  el('form').addEventListener('submit', async event => {
    event.preventDefault();
    const question = el('question').value.trim();
    if(!question || state.busy || state.sending) return;
    const identity = JSON.stringify([question, state.conversation]);
    if(state.retry?.identity !== identity) state.retry = {identity, key: requestKey()};
    state.sending = true; el('send').disabled = true; el('status').textContent = 'Saving your question…';
    try {
      const message = await api('conversations/', 'POST', {question, path: location.pathname,
        conversation_id: state.conversation, request_key: state.retry.key});
      state.conversation = message.conversation_id; state.retry = null; el('question').value = '';
      await histories(); await loadConversation(state.conversation);
    } catch(error) {el('status').textContent = error.message;}
    finally {state.sending = false; el('send').disabled = state.busy;}
  });
  el('question').addEventListener('keydown', event => {if(event.key === 'Enter' && !event.shiftKey) {event.preventDefault(); el('form').requestSubmit();}});
  (async () => {
    try {
      const context = await api('context/?path=' + encodeURIComponent(location.pathname));
      if(!context.enabled) return;
      state.page = context.page; el('name').textContent = context.name;
      el('page').textContent = context.page === 'general' ? 'Your business companion' : context.page + ' assistant';
      el('greeting').textContent = context.greeting; el('config').hidden = !context.is_admin;
      root.hidden = false;
      const chats = await histories(); if(chats.length) await loadConversation(chats[0].id);
      let open = false; try {open = sessionStorage.getItem('sme-page-bot-open') === '1';} catch (_) {}
      setOpen(open); await refresh();
      setInterval(refresh, 5000);
      document.addEventListener('visibilitychange', () => {if(!document.hidden) refresh();});
    } catch (_) {root.hidden = true;}
  })();
})();
