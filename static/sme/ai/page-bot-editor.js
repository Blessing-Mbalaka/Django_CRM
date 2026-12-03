(() => {
  'use strict';
  const root = document.getElementById('page-bot-editor'); if(!root) return;
  const el = id => document.getElementById('pb-' + id);
  const status = document.getElementById('page-bot-editor-status');
  let settings;
  const labels = {profile:'Saved company profile', knowledge:'Verified company knowledge', financial:'Financial records and ledger summaries', operations:'Permitted project tasks and activity summaries', funding:'Stored funding directory (funding pages)', products:'Company products and services'};
  function option(value, text) {const o = document.createElement('option'); o.value = value; o.textContent = text; return o;}
  async function api(method = 'GET', data) {
    const response = await fetch('/api/v1/ai/studio/page-bots/configuration/', {method, credentials:'same-origin',
      headers:{'Content-Type':'application/json','X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value},
      body:data === undefined ? undefined : JSON.stringify(data)});
    const result = await response.json(); if(!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result));
    return result;
  }
  function fill() {
    const saved = settings.bots.find(bot => bot.page === el('page').value);
    const bot = saved || {name:'SME Bot', greeting:'Hello! What would you like to understand about your business?', instructions:'',
      agent:null, model:'tinyllama:latest', capabilities:settings.capabilities, enabled:true, generate_explanation:true, retrieval_limit:5};
    ['name','greeting','instructions','model'].forEach(key => {el(key).value = bot[key];});
    el('agent').value = bot.agent || ''; el('limit').value = bot.retrieval_limit;
    el('enabled').checked = bot.enabled; el('generate').checked = bot.generate_explanation;
    el('capabilities').querySelectorAll('input').forEach(c => {c.checked = bot.capabilities.includes(c.value);});
  }
  el('page').addEventListener('change', fill);
  async function profile(method = 'GET', data) {
    const response = await fetch('/api/v1/ai/studio/page-bots/company-profile/', {method, credentials:'same-origin',
      headers:{'Content-Type':'application/json','X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value},
      body:data === undefined ? undefined : JSON.stringify(data)});
    const result = await response.json(); if(!response.ok) throw new Error(JSON.stringify(result)); return result;
  }
  document.getElementById('pb-profile-form').addEventListener('submit', async event => {
    event.preventDefault(); const button = event.submitter; button.disabled = true;
    try {
      await profile('PATCH', {business_description:el('profile-description').value, industry:el('profile-industry').value,
        location:el('profile-location').value, interests:el('profile-interests').value});
      status.textContent = 'Company context saved. New questions will retrieve the updated profile.'; status.className = 'alert alert-success';
    } catch(error) {status.textContent = error.message; status.className = 'alert alert-danger';}
    finally {button.disabled = false;}
  });
  document.getElementById('page-bot-editor-form').addEventListener('submit', async event => {
    event.preventDefault(); const button = event.submitter; button.disabled = true;
    try {
      settings = await api('PUT', {page:el('page').value, name:el('name').value, greeting:el('greeting').value,
        instructions:el('instructions').value, model:el('model').value, agent:el('agent').value ? Number(el('agent').value) : null,
        capabilities:[...el('capabilities').querySelectorAll('input:checked')].map(c => c.value),
        enabled:el('enabled').checked, generate_explanation:el('generate').checked, retrieval_limit:Number(el('limit').value)});
      status.textContent = 'Assistant saved. Reload a workspace to use its updated settings.'; status.className = 'alert alert-success';
    } catch(error) {status.textContent = error.message; status.className = 'alert alert-danger';}
    finally {button.disabled = false;}
  });
  (async () => {
    try {
      settings = await api();
      settings.pages.forEach(page => el('page').append(option(page, page === 'general' ? 'General (default for all pages)' : page)));
      settings.agents.forEach(agent => el('agent').append(option(agent.id, agent.name)));
      settings.capabilities.forEach(capability => {const label = document.createElement('label'); label.className = 'd-block mb-2';
        const input = document.createElement('input'); input.type = 'checkbox'; input.value = capability;
        label.append(input, document.createTextNode(' ' + labels[capability])); el('capabilities').append(label);
      }); fill();
      const company = await profile();
      el('profile-description').value = company.business_description || '';
      ['industry', 'location', 'interests'].forEach(field => {el('profile-' + field).value = company[field] || '';});
      status.textContent = 'Company settings loaded.';
    } catch(error) {status.textContent = error.message; status.className = 'alert alert-warning'; root.querySelectorAll('input,textarea,select,button').forEach(c => {c.disabled = true;});}
  })();
})();
