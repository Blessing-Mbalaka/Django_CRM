(() => {
  'use strict';
  const root = document.getElementById('agent-studio');
  if (!root) return;
  const base = root.dataset.api;
  const byId = id => document.getElementById(id);
  const state = {agents: [], sources: [], workflows: [], websites: [], evidence: [], context: null, nextRuns: null};
  const toolNames = {financial: 'Live financial data', operations: 'Operational activity', knowledge: 'Verified knowledge', web_browser: 'Website browser', maturity: 'Author-model maturity review', forecast: 'Revenue scenario', compliance: 'Compliance screening'};
  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  function showMessage(message, failed = false) {
    const area = byId('studio-message');
    area.className = `alert ${failed ? 'alert-danger' : 'alert-success'}`;
    area.textContent = message;
    window.SMEFeedback.notify(message, failed ? 'danger' : 'success');
  }
  const accessLabel = node('label', 'Who may use this source?');
  accessLabel.htmlFor = 'source-access-tool';
  const accessSelect = node('select', undefined, 'form-select mb-2');
  accessSelect.id = 'source-access-tool';
  [['restricted','Company administrators only (default)'],['company','Shared company guidance'],
    ['accounting','Accounting permission'],['finance','Finance permission'],['billing','Invoicing permission'],
    ['expenses','Expenses permission'],['payroll','Payroll permission (excluded from bots)']].forEach(([value,label]) => {
      const option = node('option',label); option.value = value; accessSelect.append(option);
    });
  byId('review-form').prepend(accessLabel, accessSelect);
  async function api(path, method = 'GET', data) {
    const csrf = root.querySelector('[name=csrfmiddlewaretoken]').value;
    const headers = {'X-CSRFToken': csrf, 'Accept': 'application/json'};
    if (data && !(data instanceof FormData)) headers['Content-Type'] = 'application/json';
    try {
      return await window.SMEFeedback.request(path.startsWith('http') ? path : base + path, {method, headers, credentials: 'same-origin', body: data instanceof FormData ? data : data === undefined ? undefined : JSON.stringify(data)});
    } catch (error) {
      if (error.payload?.status === 'failed') renderRun(error.payload, byId('run-result'));
      throw error;
    }
  }
  function button(text, action, className = 'btn btn-outline-secondary btn-sm') {
    const result = node('button', text, className);
    result.type = 'button';
    result.addEventListener('click', async () => {
      result.disabled = true;
      try {await action();} catch (error) {showMessage(error.message, true);}
      finally {result.disabled = false;}
    });
    return result;
  }
  function row(title, detail, action) {
    const result = node('div', undefined, 'studio-row');
    const text = node('div');
    text.append(node('strong', title), node('small', detail));
    result.append(text);
    if (action) result.append(action);
    return result;
  }
  function options(id, values, selected = [], placeholder) {
    const select = byId(id);
    select.replaceChildren();
    if (placeholder !== undefined) {
      const item = node('option', placeholder);
      item.value = '';
      select.append(item);
    }
    values.forEach(value => {
      const item = node('option', value.label);
      item.value = String(value.value);
      item.selected = selected.map(String).includes(String(value.value));
      select.append(item);
    });
  }
  function selectTab(section, updateHistory = true) {
    if (section === 'configuration' && root.dataset.platformAdmin !== 'true') section = 'advisor';
    root.querySelectorAll('.studio-panel').forEach(item => item.classList.toggle('d-none', item.id !== 'tab-' + section));
    document.querySelectorAll('[data-bot-section]').forEach(item => {
      const active = item.dataset.botSection === section;
      item.classList.toggle('is-active', active);
      if(active) item.setAttribute('aria-current','page'); else item.removeAttribute('aria-current');
    });
    root.dataset.section = section;
    if(updateHistory) history.pushState({section}, '', section === 'advisor' ? '/ai/studio/' : '/ai/studio/' + section + '/');
    if(section === 'history') loadRuns().catch(error => showMessage(error.message,true));
  }
  function enforcePermissions() {
    root.querySelectorAll('[data-admin]').forEach(item => {
      item.querySelectorAll('input,textarea,select,button').forEach(control => { control.disabled = !state.context.is_admin; });
      item.classList.toggle('opacity-50', !state.context.is_admin);
    });
    root.querySelectorAll('[data-manage]').forEach(item => { item.disabled = !state.context.can_manage; });
  }
  function fillConfiguration(config) {
    state.config = config;
    byId('ai-provider').value = config.provider;
    byId('ai-model').value = config.model || (config.provider === 'ollama' ? 'tinyllama:latest' : '');
    byId('embedding-model').value = config.embedding_model || '';
    byId('local-rag-fallback').checked = config.allow_local_fallback;
    byId('cloud-data').checked = config.allow_cloud_data;
    byId('web-enabled').checked = config.web_enabled;
    byId('key-status').textContent = config.has_api_key ? 'A company API key is saved. Leave blank to keep it.' : 'No company API key is saved.';
    byId('provider-state').textContent = config.provider === 'local' ? 'Local evidence report is active. It works without an API key and does not provide conversational AI.' : config.provider === 'ollama' ? `Ollama: ${config.model || 'tinyllama:latest'} (local AI model)` : `Gemini: ${config.model || 'model not configured'} - ${config.allow_cloud_data ? 'cloud processing approved' : 'cloud processing not approved'}`;
  }
  function updateReadiness() {
    if(!state.context) return;
    const [kind,id] = byId('run-target').value.split(':');
    const agent = kind === 'agent' ? state.agents.find(item => item.id === Number(id)) : null;
    const compliance = agent?.tools.includes('compliance');
    const knowledge = state.context.knowledge || {total:0,verified:0};
    const missing = state.context.compliance?.missing_details || [];
    const tiny = state.config?.provider === 'ollama' && state.config.model.toLowerCase().startsWith('tinyllama');
    const area = byId('advisor-readiness'); area.replaceChildren();
    if(compliance) {
      byId('provider-state').textContent=tiny ? 'Your selected local AI will explain the compliance screening. This may take a moment.' : 'Built-in compliance screening runs immediately. AI explanation is optional and may take longer.';
      area.append(node('p','Compliance uses built-in official-source rules. No website or textbook upload is required.'));
      if(missing.length) {area.append(node('p','Please go to Company & Compliance and fill in: '+missing.join(', ')+'. Missing values remain unknown.')); const link=node('a','Fill in company details');link.href='/ai/studio/business/';area.append(link);}
      else area.append(node('p',tiny ? 'Company facts are available. Your selected AI will explain the built-in findings; uploads are optional.' : 'Company facts are available. Default screening returns directly without waiting for a model.'));
    }
    area.append(node('p',knowledge.total === 0 ? 'No uploads yet. Company procedure and textbook evidence are currently unavailable.' : knowledge.verified === 0 ? 'Uploads exist, but none are verified. They are excluded from answers until reviewed.' : knowledge.verified+' verified source(s) available; each agent uses only its selected sources.'));
    byId('web-source-options').classList.toggle('d-none',!agent?.tools.includes('web_browser'));
    if(!agent?.tools.includes('web_browser')) byId('run-urls').value='';
    byId('ai-explanation').disabled=!!compliance && (missing.length>0 || tiny);
    if(compliance && tiny && !missing.length) byId('ai-explanation').checked=true;
    else if(compliance && missing.length) byId('ai-explanation').checked=false;
    renderData();
    if(compliance) {byId('connected-data-title').textContent='Compliance readiness'; const pane=byId('live-data');pane.replaceChildren(node('p','Six built-in South African checks; no live website call is needed.')); pane.append(node('p',missing.length ? 'Company details still needed: '+missing.join(', ') : 'Declared company facts are available. Review each finding and its official source.'));}
    else byId('connected-data-title').textContent='Connected company data';
  }
  function renderData() {
    const data = state.context.data;
    byId('company-label').textContent = `${state.context.company.name} · ${state.context.company.code}`;
    const area = byId('live-data');
    area.replaceChildren();
    const stats = node('div', undefined, 'studio-stats');
    const latest = data.periods.at(-1);
    const metrics = [['Ledger revenue', latest?.revenue ?? 'Unknown'], ['Ledger net profit', latest?.net_profit ?? 'Unknown']];
    metrics.forEach(([label, value]) => { const tile = node('div', undefined, 'studio-stat'); tile.append(node('span', label), node('strong', `${value} ${data.ledger_currency}`)); stats.append(tile); });
    area.append(stats, node('p', `As of ${data.as_of}${latest ? ` · month starting ${latest.period}${latest.complete_month ? '' : ' (partial)'}` : ''}`, 'studio-muted mt-3'));
    Object.entries(data.billing_by_currency || {}).forEach(([currency, values]) => area.append(row(`${currency} invoice balances`, `Outstanding ${values.outstanding} · Overdue ${values.overdue} · ${values.invoice_count} issued invoices`)));
    (data.warnings || []).forEach(warning => area.append(node('p', warning, 'studio-muted')));
  }
  function originalDownload(source) {
    if(!source.download_url) return node('small','Original file not retained for this older source.','studio-muted');
    const link=node('a','Download original','btn btn-outline-primary btn-sm');link.href=source.download_url;link.download='';
    link.addEventListener('click',() => window.SMEFeedback.notify('Your document download is starting.','info'));return link;
  }
  function sourceActions(source) {
    const actions=node('div',undefined,'d-flex flex-wrap gap-2');actions.append(button('Review preview',() => previewSource(source.id)));
    if(source.download_url) actions.append(originalDownload(source));return actions;
  }
  function renderLists() {
    const previousTarget = byId('run-target').value;
    options('run-target', [...state.agents.filter(item => item.enabled).map(item => ({value: `agent:${item.id}`, label: `Agent · ${item.name}`})), ...state.workflows.filter(item => item.enabled).map(item => ({value: `workflow:${item.id}`, label: `Workflow · ${item.name}`}))], [previousTarget], 'Select an agent or workflow');
    const selectedSources = [...byId('agent-sources').selectedOptions].map(item => item.value);
    options('agent-sources', state.sources.map(item => ({value: item.id, label: `${item.title} · ${item.status}`})), selectedSources);
    for (const number of [1, 2, 3]) {
      const id = `workflow-step-${number}`;
      options(id, state.agents.filter(item => item.enabled).map(item => ({value: item.id, label: item.name})), [byId(id).value], number === 1 ? 'Select first agent' : 'No additional agent');
    }
    byId('agent-list').replaceChildren(...state.agents.map(agent => row(agent.name, `${agent.enabled ? 'Enabled' : 'Disabled'} · ${agent.tools.map(tool => toolNames[tool]).join(', ')}`, button('Edit', () => editAgent(agent)))));
    byId('source-list').replaceChildren(...state.sources.filter(source => (!root.dataset.domain || String(source.domain_id) === root.dataset.domain) && (!byId('library-status').value || source.status === byId('library-status').value) && source.title.toLowerCase().includes(byId('library-search').value.toLowerCase())).map(source => row(source.title, `${source.kind} · ${source.status} · ${source.chunk_count} chunks`, sourceActions(source))));
    byId('website-list').replaceChildren(...state.websites.map(website => row(website.hostname, website.enabled ? 'Allowed' : 'Disabled', state.context.is_admin ? button(website.enabled ? 'Disable' : 'Enable', async () => { await api(`websites/${website.id}/`, 'PATCH', {enabled: !website.enabled}); await refresh(); }) : null)));
    byId('workflow-list').replaceChildren(...state.workflows.map(workflow => {
      const actions=node('div',undefined,'studio-actions');actions.append(button('Edit',()=>editWorkflow(workflow)));
      if(workflow.enabled) actions.append(button('Use workflow',()=>root.dispatchEvent(new CustomEvent('studio:choose-advisor',{detail:{target:'workflow:'+workflow.id,question:'Review our business records and maturity using the evidence available to each advisor.'}}))));
      return row(workflow.name,`${workflow.enabled?'Enabled':'Disabled'} · ${workflow.agent_ids.map(id=>state.agents.find(item=>item.id===id)?.name||id).join(' → ')}`,actions);
    }));
    for (const id of ['agent-list', 'source-list', 'website-list', 'workflow-list']) if (!byId(id).children.length) byId(id).append(node('p', 'No records yet.', 'text-muted'));
  }
  async function refresh() {
    const [context, config, agents, sources, websites, workflows, evidence] = await Promise.all(['context/', 'configuration/', 'agents/', 'sources/', 'websites/', 'workflows/', 'maturity-evidence/'].map(path => api(path)));
    Object.assign(state, {context, agents, sources, websites, workflows, evidence});
    fillConfiguration(config);
    if (config.provider === 'ollama') byId('provider-state').textContent = 'Ollama local model: ' + (config.model || 'tinyllama:latest');
    renderLists();
    updateReadiness();
    enforcePermissions();
    root.dispatchEvent(new Event('studio:refreshed'));
  }
  function editAgent(agent) {
    byId('agent-id').value = agent.id;
    byId('agent-name').value = agent.name;
    byId('agent-objective').value = agent.objective;
    byId('agent-function').value = agent.function;
    byId('agent-enabled').checked = agent.enabled;
    root.querySelectorAll('[name=agent-tool]').forEach(item => { item.checked = agent.tools.includes(item.value); });
    [...byId('agent-sources').options].forEach(item => { item.selected = agent.source_ids.includes(Number(item.value)); });
  }
  function editWorkflow(workflow) {
    byId('workflow-id').value = workflow.id;
    byId('workflow-name').value = workflow.name;
    byId('workflow-enabled').checked = workflow.enabled;
    [1, 2, 3].forEach(number => { byId(`workflow-step-${number}`).value = workflow.agent_ids[number - 1] || ''; });
  }
  async function previewSource(id) {
    const source = await api(`sources/${id}/`);
    byId('source-preview').classList.remove('d-none');
    byId('source-download').replaceChildren(originalDownload(source));
    byId('preview-title').textContent = `${source.title} · ${source.status}`;
    byId('cleaning-report').textContent = JSON.stringify({author: source.author, source_url: source.source_url, license: source.license, checksum: source.checksum, ...source.cleaning_report}, null, 2);
    byId('preview-text').value = source.cleaned_text;
    byId('preview-text').dataset.chunkCount = source.chunk_count;
    byId('review-id').value = source.id;
    byId('review-notes').value = source.review_notes;
    byId('review-status').value = source.status;
    byId('source-access-tool').value = source.access_tool || 'restricted';
  }
  function conversation(run) {
    state.parentRunId=run?.id || null;
    byId('conversation-context').classList.toggle('d-none',!run);
    byId('new-conversation').classList.toggle('d-none',!run);
    byId('conversation-context').textContent=run ? 'Continuing: '+run.question.slice(0,220) : '';
    byId('question').placeholder=run ? 'Ask a follow-up about this answer...' : 'Ask about your company records, procedures or compliance.';
  }
  byId('new-conversation').addEventListener('click',() => {conversation(null);byId('question').value='';showMessage('New conversation ready.');});
  function renderRun(run, area) {
    area.classList.remove('d-none');
    area.replaceChildren(node('h2', `Run ${run.id} · ${run.status}`));
    if (run.error) area.append(node('p', run.error, 'text-danger'));
    if (run.result.notice) area.append(node('p', run.result.notice));
    (run.result.steps || []).forEach(step => {
      area.append(node('h3', step.agent_name), node('p', step.completion.answer, 'studio-answer'));
      if(step.completion.evidence_rows?.length) {
        const section=node('section',undefined,'studio-findings');
        section.append(node('h4','What to check and what to do'),node('p','Use this checklist to confirm what has been done and what records to add.','studio-muted'));
        const toolbar=node('div',undefined,'studio-findings-toolbar');
        const search=node('input');search.type='search';search.placeholder='Filter findings...';search.className='form-control';search.setAttribute('aria-label','Filter findings and evidence');toolbar.append(search);
        const count=node('span',step.completion.evidence_rows.length+' findings','studio-tag');toolbar.append(count);section.append(toolbar);
        const wrap=node('div',undefined,'studio-findings-scroll');const table=node('table',undefined,'table studio-findings-table');
        const head=node('thead');const heading=node('tr');for(const label of ['Item & status','What the records show','What to do','Where to check']) {const th=node('th',label);th.scope='col';heading.append(th);}head.append(heading);table.append(head);
        const body=node('tbody');
        for(const item of step.completion.evidence_rows) {
          const row=node('tr');const first=node('td');first.append(node('strong',item.area),node('span',item.finding,'studio-finding-status'));
          const detail=node('td');detail.append(node('p',item.detail),node('small',item.basis,'studio-muted'));
          const reference=node('td');
          const sourceLabels={'T:maturity':'Your maturity profile','T:financial':'Your financial records','T:operations':'Your business activity','T:forecast':'Your revenue forecast'};
          reference.append(node('small',sourceLabels[item.reference] || (item.reference?.startsWith('R:') ? 'Official guidance' : 'Supporting document')));
          if(item.reference==='T:maturity') {const link=node('a','Review maturity details');link.href='/ai/studio/maturity/';reference.append(link);}
          if(item.url) {try {const url=new URL(item.url);if(['https:','http:'].includes(url.protocol)) {const link=node('a',item.reference==='T:maturity' ? 'Read the research' : 'Open source');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';reference.append(link);}} catch(_) {}}
          if(item.download_url) {const download=node('a','Download original');download.href=item.download_url;download.download='';reference.append(download);}
          row.append(first,detail,node('td',item.action),reference);body.append(row);
        }
        search.addEventListener('input',() => {let visible=0;for(const row of body.children) {row.hidden=!row.textContent.toLowerCase().includes(search.value.toLowerCase());if(!row.hidden) visible++;}count.textContent=visible+' findings';});
        table.append(body);wrap.append(table);section.append(wrap);area.append(section);
      }
      if(step.completion.evidence_check) area.append(node('p',step.completion.evidence_check.message,'alert alert-info'));
      if(step.completion.metrics) {
        const metrics=step.completion.metrics;
        const metricsDetails=node('details',undefined,'studio-response-metrics');metricsDetails.append(node('summary','Response metrics'));const table=node('table',undefined,'table table-sm mt-3');
        const caption=node('caption','Response metrics');caption.style.captionSide='top';table.append(caption);
        const body=node('tbody');
        for(const [label,value] of [['Model response time',metrics.response_seconds==null ? 'Unavailable' : metrics.response_seconds+' s'],['Model load time',metrics.load_seconds==null ? 'Unavailable' : metrics.load_seconds+' s'],['Input tokens',metrics.input_tokens??'Unavailable'],['Output tokens',metrics.output_tokens??'Unavailable'],['Generation speed',metrics.tokens_per_second==null ? 'Unavailable' : metrics.tokens_per_second+' tokens/s'],['Missing-information wording adjusted',metrics.wording_guard_applied ? 'Yes' : 'No']]) {
          const row=node('tr');const heading=node('th',label);heading.scope='row';row.append(heading,node('td',String(value)));body.append(row);
        }
        table.append(body);metricsDetails.append(table);area.append(metricsDetails);
      }
      if(step.completion.missing_details?.length) { const link=node('a','Go to Company & Compliance to fill in details','btn btn-outline-primary mb-3');link.href='/ai/studio/business/';area.append(link); }
      if (step.query_plan) area.append(node('p', 'Search wording: ' + step.query_plan.search_query, 'studio-muted'));
      if(step.completion.suggested_agent_id) area.append(button('Switch to Finance Advisor',() => {byId('run-target').value='agent:'+step.completion.suggested_agent_id;conversation(null);byId('question').value=run.question;selectTab('advisor');updateReadiness();byId('question').focus();}));
      (step.completion.suggested_queries || []).forEach(query => area.append(button(query, () => {byId('question').value=query; selectTab('advisor');})));
      (step.completion.evidence_rows ? [] : step.completion.recommendations).forEach(item => area.append(node('p', `${item.text} [${item.citations.join(', ')}]`, 'studio-source')));
      (step.warnings || []).forEach(item => area.append(node('p', item, 'text-warning')));
      (step.completion.evidence_rows ? [] : step.sources).forEach(source => {
        const box = node('div', undefined, 'studio-source');
        box.append(node('strong', `[${source.id}] ${source.title}`), node('p', `${source.kind} · ${source.locator} · ${source.license}`), node('p', source.text));
        if (source.url) {
          try {
            const url = new URL(source.url);
            if (['https:', 'http:'].includes(url.protocol)) { const link = node('a', 'Open source'); link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer'; box.append(link); }
          } catch (_) { /* Source text remains available when no valid link exists. */ }
        }
        area.append(box);
      });
      const details = node('details');
      details.append(node('summary', 'Tool results and provenance'), node('pre', JSON.stringify(step.tools, null, 2)));
      area.append(details, node('p', step.completion.limitation, 'studio-muted mt-2'));
    });
    if(run.status==='completed') area.append(button('Ask a follow-up',() => {byId('run-target').value=run.agent_id ? 'agent:'+run.agent_id : 'workflow:'+run.workflow_id;conversation(run);byId('question').value='';selectTab('advisor');updateReadiness();byId('question').focus();}));
    const audit = node('details');
    audit.append(node('summary', 'Execution stages'), node('pre', JSON.stringify(run.events, null, 2)));
    area.append(audit, button('Download run report (JSON)', () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(run, null, 2)], {type: 'application/json'}));
      const link = node('a'); link.href = url; link.download = `sme-agent-run-${run.id}.json`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    }, 'btn btn-outline-secondary btn-sm mt-3'));
  }
  async function loadRuns(next = false) {
    const result = await api(next ? state.nextRuns : 'runs/');
    state.nextRuns = result.next;
    if (!next) byId('run-list').replaceChildren();
    result.results.forEach(run => byId('run-list').append(row(run.question, `Run ${run.id} · ${run.status} · ${new Date(run.created_at).toLocaleString()}`, button('Open', () => renderRun(run, byId('history-result'))))));
    byId('more-runs').classList.toggle('d-none', !state.nextRuns);
    if (!result.results.length && !next) byId('run-list').append(node('p', 'No runs yet. Ask the advisor to create your first evidence report.'));
  }
  function form(id, action) {
    byId(id).addEventListener('submit', async event => {
      event.preventDefault();
      const submit = event.target.querySelector('button[type=submit],button:not([type])');
      if (submit) submit.disabled = true;
      try { await action(); } catch (error) { showMessage(error.message, true); }
      finally { if(['ask-form','upload-form'].includes(id)) window.SMEFeedback.busy(false); if (submit) submit.disabled = false; if (state.context) enforcePermissions(); }
    });
  }
  byId('preview-last-chunks').addEventListener('click', async () => {try { const count=Number(byId('preview-text').dataset.chunkCount || 0); const page=Math.max(1,Math.ceil(count/20)); const chunks=await api('sources/'+byId('review-id').value+'/chunks/?page='+page); byId('preview-text').value=chunks.results.map(item => '['+item.locator+']\n'+item.text).join('\n\n'); }catch(error){showMessage(error.message,true);} });
  byId('library-search').addEventListener('input', renderLists);
  byId('library-status').addEventListener('change', renderLists);
  root.addEventListener('studio:filter', renderLists);
  document.querySelectorAll('[data-bot-section]').forEach(item => item.addEventListener('click', event => {if(item.dataset.botSection === 'page-bots') return; event.preventDefault(); selectTab(item.dataset.botSection);}));
  window.addEventListener('popstate', () => {const last=location.pathname.split('/').filter(Boolean).at(-1);selectTab(last === 'studio' ? 'advisor' : last,false);});
  selectTab(root.dataset.section || 'advisor', false);
  byId('run-target').addEventListener('change', () => {conversation(null);updateReadiness();});

  Object.entries(toolNames).forEach(([key, label]) => {
    const wrap = node('div', undefined, 'form-check'); const input = node('input'); input.type = 'checkbox'; input.name = 'agent-tool'; input.value = key; input.id = `tool-${key}`; input.className = 'form-check-input'; input.checked = ['financial', 'knowledge', 'operations'].includes(key);
    const text = node('label', label); text.htmlFor = input.id; wrap.append(input, text); byId('agent-tools').append(wrap);
  });
  form('ask-form', async () => {
    const [kind, id] = byId('run-target').value.split(':');
    const data = {background: true, ai_explanation: byId('ai-explanation').checked, optimise_query: byId('optimise-query').checked, question: byId('question').value, request_key: crypto.randomUUID(), web_urls: byId('run-urls').value.split('\n').map(item => item.trim()).filter(Boolean)};
    if(state.parentRunId) data.parent_run_id=state.parentRunId;
    data[kind === 'agent' ? 'agent_id' : 'workflow_id'] = Number(id);
    byId('run-status').textContent = 'Reading tools and evidence…';
    try {
      let run = await api('runs/', 'POST', data);
      if (run.job_id) { const job = await window.smeWaitForJob(run.job_id); run = await api('runs/' + job.result.run_id + '/'); }
      const explanationFailed = run.result?.steps?.some(step => step.completion.response_mode === 'evidence_only');
      if(run.result?.steps?.some(step => step.completion.evidence_check)) await window.SMEFeedback.evidenceChecked(run.result.steps.some(step => ['evidence_only','repaired'].includes(step.completion.evidence_check?.status)));
      renderRun(run, byId('run-result'));
      if (explanationFailed) {
        showMessage('AI could not finish an explanation. Your question is kept so you can try again.', true);
      } else {
        conversation(run);byId('question').value='';showMessage('Advisor run completed. Review the sources and tool results.');
      }
    }
    finally { byId('run-status').textContent = ''; }
  });
  form('agent-form', async () => {
    const id = byId('agent-id').value;
    await api(id ? `agents/${id}/` : 'agents/', id ? 'PATCH' : 'POST', {name: byId('agent-name').value, objective: byId('agent-objective').value, function: byId('agent-function').value, tools: [...root.querySelectorAll('[name=agent-tool]:checked')].map(item => item.value), source_ids: [...byId('agent-sources').selectedOptions].map(item => Number(item.value)), enabled: byId('agent-enabled').checked});
    await refresh(); showMessage('Agent saved for your company.');
  });
  byId('new-agent').addEventListener('click', () => { byId('agent-form').reset(); byId('agent-id').value = ''; });
  form('upload-form', async () => { const upload = new FormData(byId('upload-form')); upload.set('background', 'true'); if (!upload.get('domain_id')) upload.delete('domain_id'); const queued = await api('sources/upload/', 'POST', upload); if (queued.job_id) await window.smeWaitForJob(queued.job_id); await refresh(); showMessage('Source cleaned and queued for review. Open its preview before verifying.'); });
  form('website-import-form', async () => { await api('sources/import-website/', 'POST', {title: byId('import-title').value, url: byId('import-url').value, license: byId('import-license').value, rights_confirmed: byId('import-rights').checked}); await refresh(); showMessage('Website page imported for review.'); });
  form('review-form', async () => { await api(`sources/${byId('review-id').value}/review/`, 'POST', {status: byId('review-status').value, review_notes: byId('review-notes').value, access_tool: byId('source-access-tool').value}); await refresh(); await previewSource(byId('review-id').value); showMessage('Source review saved.'); });
  form('configuration-form', async () => { await api('configuration/', 'PATCH', {provider: byId('ai-provider').value, model: byId('ai-model').value, embedding_model: byId('embedding-model').value, allow_local_fallback: byId('local-rag-fallback').checked, api_key: byId('ai-key').value, clear_api_key: byId('clear-key').checked, allow_cloud_data: byId('cloud-data').checked, web_enabled: byId('web-enabled').checked}); byId('ai-key').value = ''; byId('clear-key').checked = false; await refresh(); showMessage('Company AI configuration saved.'); });
  form('website-form', async () => { await api('websites/', 'POST', {hostname: byId('website-host').value, enabled: true}); byId('website-host').value = ''; await refresh(); showMessage('Website added to your company allowlist.'); });
  form('workflow-form', async () => { const id = byId('workflow-id').value; await api(id ? `workflows/${id}/` : 'workflows/', id ? 'PATCH' : 'POST', {name: byId('workflow-name').value, agent_ids: [1, 2, 3].map(number => byId(`workflow-step-${number}`).value).filter(Boolean).map(Number), enabled: byId('workflow-enabled').checked}); await refresh(); showMessage('Ordered workflow saved.'); });
  byId('new-workflow').addEventListener('click', () => { byId('workflow-form').reset(); byId('workflow-id').value = ''; });
  byId('more-runs').addEventListener('click', () => loadRuns(true).then(() => showMessage('Older reports loaded.')).catch(error => showMessage(error.message, true)));
  byId('test-gemini').addEventListener('click', async () => {
    const trigger=byId('test-gemini');trigger.disabled=true;
    try {const result=await api('configuration/test-gemini/','POST',{});byId('gemini-test-result').textContent=result.model+': '+result.answer;showMessage(result.message);}
    catch(error) {byId('gemini-test-result').textContent=error.message;showMessage(error.message,true);}
    finally {trigger.disabled=false;}
  });
  byId('refresh-data').addEventListener('click', () => refresh().then(() => showMessage('Company information refreshed.')).catch(error => showMessage(error.message, true)));
  root.addEventListener('studio:reload', () => refresh().catch(error => showMessage(error.message, true)));
  root.addEventListener('studio:choose-advisor', async event => {
    try {
      await refresh();conversation(null);
      byId('run-target').value=event.detail.target;
      byId('question').value=event.detail.question;
      selectTab('advisor');updateReadiness();byId('question').focus();
      showMessage('Advisor selected. Review your question, then submit to run.');
    } catch(error) {showMessage(error.message,true);}
  });
  refresh().catch(error => showMessage(error.message, true));
})();
