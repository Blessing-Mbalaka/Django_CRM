/* Shared, accessible feedback for every SME bot workspace action. */
(() => {
  'use strict';
  const root = document.getElementById('agent-studio');
  if (!root) return;
  let lastMessage = '', lastAt = 0;
  function notify(message, tone = 'info') {
    if (!message) return;
    message = String(message);
    if (message === lastMessage && Date.now() - lastAt < 1500) return;
    lastMessage = message; lastAt = Date.now();
    if (window.JBSToast) window.JBSToast.show(message, tone, {duration: tone === 'danger' ? 12000 : 5000});
    else {
      const area = document.getElementById('studio-message');
      if (area) {area.className = 'alert alert-' + tone; area.textContent = message;}
    }
  }
  function validationText(value, prefix = '') {
    if (typeof value === 'string') return prefix ? prefix + ': ' + value : value;
    if (Array.isArray(value)) return value.map(item => validationText(item, prefix)).filter(Boolean).join(' ');
    if (value && typeof value === 'object') return Object.entries(value).slice(0,4).map(([key,item]) => validationText(item, ['detail','error','non_field_errors'].includes(key) ? prefix : key.replaceAll('_',' '))).join(' ');
    return '';
  }
  function errorText(status, body) {
    if (status === 401) return 'Your session has ended. Please sign in again.';
    if (status === 403) return String(body?.detail || '').includes('CSRF') ? 'Please refresh this page and try again. Your session needs to be renewed.' : (validationText(body) || 'You do not have permission for this action. Ask your company administrator for access.');
    if (status === 413) return 'This file is too large for the server. Textbooks may be up to 300 MB; if yours is smaller, ask your administrator to check the server upload limit.';
    if (status === 429) return 'Too many requests are being processed. Please wait a moment and try again.';
    if (status >= 500) return 'The service is temporarily unavailable. Please try again later. Check the page before submitting again.';
    if (status === 404) return 'This item is no longer available. Refresh the page and try again.';
    if (body?.error || body?.detail) return validationText(body.error || body.detail);
    return validationText(body) || 'This action could not be completed. Please check your details and try again.';
  }
  async function request(url, options = {}) {
    const upload = options.body instanceof FormData;
    const controller = new AbortController();
    const timer = upload ? null : setTimeout(() => controller.abort(), 60000);
    try {
      const response = await fetch(url, {...options, signal: controller.signal});
      let body;
      try {body = await response.json();}
      catch (_) {throw new Error(errorText(response.status >= 400 ? response.status : 500, {}));}
      if (!response.ok) {const error = new Error(errorText(response.status, body));error.payload = body;throw error;}
      if (response.status === 202) notify('Request queued. Follow Background tasks for progress.', 'info');
      return body;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('This is taking longer than expected. Please try again later. A queued background task may still be running.');
      if (error instanceof TypeError) throw new Error('Cannot reach the application right now. Check your connection and try again.');
      throw error;
    } finally {if (timer) clearTimeout(timer);}
  }
  const formMessages = {'ask-form':'Preparing your advisor request...', 'agent-form':'Saving your agent...', 'upload-form':'Uploading your document. Please keep this page open until it is queued...', 'review-form':'Saving your source review...', 'configuration-form':'Saving your AI configuration...', 'business-profile-form':'Saving your company details...', 'turnover-form':'Saving your declaration...', 'workflow-form':'Saving your workflow...', 'domain-form':'Adding your business domain...'};
  document.addEventListener('submit', event => {
    if (root.contains(event.target)) {notify(formMessages[event.target.id] || 'Submitting your request...', 'info');if(['ask-form','upload-form'].includes(event.target.id)) busy(true);}
  }, true);
  document.addEventListener('invalid', event => {
    if (root.contains(event.target)) {
      const label = event.target.labels?.[0]?.textContent?.trim() || 'This field';
      notify(label + ': ' + event.target.validationMessage, 'warning');
    }
  }, true);
  document.addEventListener('click', event => {
    const item = event.target.closest('button,[data-bot-section]');
    if (!item || item.disabled || (!root.contains(item) && !item.matches('[data-bot-section]'))) return;
    if (item.matches('[data-bot-section]')) {notify('Opened ' + item.textContent.trim() + '.', 'info');return;}
    if (item.type === 'submit' && item.form) return;
    const text = item.textContent.trim();
    const messages = {'refine-business-description':'Preparing an AI refinement. Your current text will be preserved.', 'new-agent':'New agent form ready.', 'new-workflow':'New workflow form ready.', 'new-turnover':'New reporting period ready.', 'refresh-data':'Refreshing company information...', 'business-template':'Preparing your company-details template...', 'more-runs':'Loading older reports...', 'undo-business-refinement':'Restoring your previous text...', 'apply-business-refinement':'Applying the refinement as an unsaved draft...'};
    notify(messages[item.id] || (text ? text + ' requested.' : 'Action requested.'), 'info');
  }, true);
  function busy(active, title='Preparing your answer', description='Bringing the relevant details together.') {
    const panel=document.getElementById('sme-answer-loading');
    if(!panel) return;
    panel.hidden=!active;
    if(active) panel.classList?.remove('is-checked','is-review');
    const form=document.getElementById('ask-form');
    if(form) form.setAttribute('aria-busy',String(active));
    document.getElementById('sme-loading-title').textContent=title;
    document.getElementById('sme-loading-description').textContent=description;
  }
  function progress(job) {
    const panel=document.getElementById('sme-answer-loading');
    if(!panel || panel.hidden) return;
    const stage=job.execution?.progress || 0;
    let title='Preparing your answer', description='Your request is in line. We will take it from here.';
    if(job.status==='retrying') {title='Taking a little longer';description='We hit a temporary delay and are trying again.';}
    else if(job.status==='running') {
      title=job.kind==='ingest' ? 'Organising your library' : job.kind==='refine' ? 'Finding the right words' : stage>=85 ? 'Checking against your sources' : stage>=75 ? 'Putting it together' : stage>=40 ? 'Checking the details' : 'Calculating and reviewing';
      description=job.kind==='ingest' ? 'Preparing your document for easier searching.' : stage>=85 ? 'Reviewing references and wording against the available evidence.' : stage>=75 ? 'Preparing a clear response for you to review.' : 'Working with the information available to your business.';
    }
    document.getElementById('sme-loading-title').textContent=title;
    document.getElementById('sme-loading-description').textContent=description;
  }
  document.getElementById('sme-loading-minimise')?.addEventListener('click',() => busy(false));
  async function evidenceChecked(evidenceOnly = false) {
    const panel=document.getElementById('sme-answer-loading');
    if(!panel || panel.hidden) return;
    panel.classList?.add('is-checked');
    if(evidenceOnly) panel.classList?.add('is-review');
    document.getElementById('sme-loading-title').textContent=evidenceOnly ? 'Your explanation needs another try' : 'Evidence checks complete';
    document.getElementById('sme-loading-description').textContent=evidenceOnly ? 'The AI could not produce a usable explanation. Your question and supporting records are kept so you can try again.' : 'References and supported wording checks reviewed. Your answer is ready for your review.';
    await new Promise(resolve => setTimeout(resolve,850));
  }
  window.SMEFeedback = {notify, request, errorText, validationText, busy, progress, evidenceChecked};
})();
