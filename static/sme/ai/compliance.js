(() => {
  'use strict';
  const root = document.getElementById('agent-studio');
  if (!root) return;
  const byId = id => document.getElementById(id);
  const base = root.dataset.api;
  const state = {profile: {}, declarations: [], rules: [], records: [], sources: [], context: null};
  const nullable = value => value === '' ? null : value === 'true';
  const numberOrNull = value => value === '' ? null : value;
  function element(tag, text, className) { const item = document.createElement(tag); if (text !== undefined) item.textContent = text; if (className) item.className = className; return item; }
  function message(text, error = false) { const area = byId('studio-message'); area.className = `alert ${error ? 'alert-danger' : 'alert-success'}`; area.textContent = text; window.SMEFeedback.notify(text, error ? 'danger' : 'success'); }
  async function api(path, method = 'GET', data) {
    const headers = {'Accept': 'application/json', 'X-CSRFToken': root.querySelector('[name=csrfmiddlewaretoken]').value};
    if (data && !(data instanceof FormData)) headers['Content-Type'] = 'application/json';
    return window.SMEFeedback.request(base + path, {method, headers, credentials: 'same-origin', body: data instanceof FormData ? data : data === undefined ? undefined : JSON.stringify(data)});
  }
  function select(id, values, placeholder = '') {
    const area = byId(id), value = area.value;
    area.replaceChildren();
    if (placeholder) { const item = element('option', placeholder); item.value = ''; area.append(item); }
    values.forEach(([key, label]) => { const item = element('option', label); item.value = key; area.append(item); });
    if ([...area.options].some(item => item.value === value)) area.value = value;
  }
  function fillProfile() {
    const profile = state.profile;
    Object.entries({'legal-name': 'legal_name', 'registration-number': 'registration_number', 'entity-type': 'entity_type', 'business-country': 'country', 'incorporation-date': 'incorporation_date', 'financial-year-end': 'financial_year_end', 'employee-count': 'employee_count', 'business-description': 'business_description'}).forEach(([id, key]) => { byId(id).value = profile[key] ?? ''; });
    Object.entries({'employees-hours': 'employees_24h_month', 'personal-data': 'processes_personal_data', 'vat-registered': 'vat_registered'}).forEach(([id, key]) => { byId(id).value = profile[key] == null ? '' : String(profile[key]); });
  }
  function renderDeclaration(item) {
    const row = element('div', undefined, 'studio-row'); const text = element('div');
    text.append(element('strong', `${item.annual_turnover} ${item.currency}`), element('small', `${item.period_start} to ${item.period_end} · taxable supplies ${item.taxable_supplies_12m ?? 'unknown'}`));
    const edit = element('button', 'Edit', 'btn btn-outline-secondary btn-sm'); edit.type = 'button';
    edit.addEventListener('click', () => {
      byId('turnover-id').value = item.id;
      Object.entries({'turnover-start': 'period_start', 'turnover-end': 'period_end', 'annual-turnover': 'annual_turnover', 'turnover-currency': 'currency', 'taxable-supplies': 'taxable_supplies_12m', 'expected-supplies': 'expected_taxable_supplies_12m', 'turnover-evidence': 'evidence_id', 'turnover-notes': 'notes'}).forEach(([id, key]) => { byId(id).value = item[key] ?? ''; });
    });
    row.append(text, edit); return row;
  }
  function fillTracking() {
    const record = state.records.find(item => item.rule_id === Number(byId('compliance-rule').value));
    byId('compliance-status').value = record?.status || 'open';
    byId('compliance-period').value = record?.period_end || '';
    byId('compliance-due').value = record?.due_date || '';
    byId('compliance-evidence').value = record?.evidence_id || '';
    byId('compliance-notes').value = record?.notes || '';
  }
  async function refresh() {
    const [profile, declarations, rules, records, assessment, sources, revisions, context] = await Promise.all(['business-profile/', 'turnover-declarations/', 'compliance-rules/', 'compliance-records/', 'compliance-assessment/', 'sources/', 'business-data-revisions/', 'context/'].map(path => api(path)));
    Object.assign(state, {profile, declarations, rules, records, sources, context});
    fillProfile();
    select('compliance-rule', rules.map(item => [item.id, item.title]));
    for (const id of ['turnover-evidence', 'compliance-evidence']) select(id, sources.map(item => [item.id, `${item.title} · ${item.status}`]), 'No supporting source');
    fillTracking();
    byId('turnover-list').replaceChildren(...declarations.map(renderDeclaration));
    byId('compliance-scope').textContent = `${assessment.basis} ${assessment.limitations}`;
    byId('compliance-checks').replaceChildren(...assessment.checks.map(check => {
      const box = element('div', undefined, 'studio-source');
      box.append(element('h3', check.title), element('span', check.finding.replaceAll('_', ' '), 'studio-tag'), element('p', check.reason), element('p', check.summary), element('small', `Source checked ${check.source_checked_on} · Review due ${check.review_due_on} · ${check.version}`, 'studio-muted'));
      const link = element('a', ' Official source'); link.href = check.official_source; link.target = '_blank'; link.rel = 'noopener noreferrer'; box.append(link); return box;
    }));
    byId('business-revisions').replaceChildren(...revisions.results.map(revision => {
      const details = element('details', undefined, 'mb-3'); details.append(element('summary', `${revision.record_type} · ${new Date(revision.created_at).toLocaleString()}`), element('pre', JSON.stringify({before: revision.before, after: revision.after}, null, 2))); return details;
    }));
    byId('create-compliance-agent').disabled = !context.can_manage;
    root.querySelectorAll('[data-admin]').forEach(form => form.querySelectorAll('input,select,textarea,button').forEach(control => { control.disabled = !context.is_admin; }));
  }
  function form(id, action) {
    byId(id).addEventListener('submit', async event => {
      event.preventDefault(); const submit = event.target.querySelector('button:not([type]),button[type=submit]'); if (submit) submit.disabled = true;
      try { await action(); await refresh(); } catch (error) { message(error.message, true); }
      finally { if (submit) submit.disabled = !state.context?.is_admin; }
    });
  }
  let previousDescription = null;
  let pendingRefinement = null;
  function applyRefinement(result) {
    const field = byId('business-description');
    previousDescription = field.value;
    field.value = result.refined_text;
    field.dispatchEvent(new Event('input', {bubbles:true}));
    pendingRefinement = null;
    byId('apply-business-refinement').classList.add('d-none');
    byId('undo-business-refinement').disabled = false;
    byId('business-refinement-status').textContent = 'AI refinement inserted as an unsaved draft. Edit it as needed, then click Save company details.';
    window.SMEFeedback.notify('AI draft ready. Review and edit it, then save company details.', 'success');
  }
  byId('refine-business-description').addEventListener('click', async () => {
    const field=byId('business-description');
    const original=field.value;
    if(original.trim().length<3) {byId('business-refinement-status').textContent='Enter a short description of what your business does first.';window.SMEFeedback.notify(byId('business-refinement-status').textContent,'warning');return;}
    const trigger=byId('refine-business-description'); trigger.disabled=true;window.SMEFeedback.busy(true,'Finding the right words','Shaping your description into a clear, editable draft.');
    byId('business-refinement-status').textContent='Refinement queued. The worker will use your configured AI model; your saved details are unchanged.';
    try {
      const queued=await api('business-profile/refine/','POST',{description:original});
      const job=await window.smeWaitForJob(queued.job_id);
      const result=job.result;
      const details=byId('business-refinement-details');details.replaceChildren();
      details.append(element('p','Process areas: '+(result.process_areas.join(', ') || 'Clarification needed')));
      details.append(element('p','Suggested retrieval terms: '+result.suggested_search_query));
      details.append(element('p',result.notice));
      const reference=element('a','Process-framework reference');reference.href=result.reference;reference.target='_blank';reference.rel='noopener noreferrer';details.append(reference);
      if(field.value===original) applyRefinement(result);
      else {pendingRefinement=result;byId('apply-business-refinement').classList.remove('d-none');byId('business-refinement-status').textContent='Refinement is ready. Your edits were preserved; choose Apply refinement if you want to replace them.';}
    } catch(error) {byId('business-refinement-status').textContent=error.message+' Your existing text has been preserved.';window.SMEFeedback.notify(byId('business-refinement-status').textContent,'danger');}
    finally {window.SMEFeedback.busy(false);trigger.disabled=!state.context?.is_admin;}
  });
  byId('apply-business-refinement').addEventListener('click', () => {if(pendingRefinement) applyRefinement(pendingRefinement);});
  byId('undo-business-refinement').addEventListener('click', () => {
    if(previousDescription!==null) {byId('business-description').value=previousDescription;previousDescription=null;byId('undo-business-refinement').disabled=true;byId('business-refinement-status').textContent='Previous text restored. Save company details when ready.';}
  });
  form('business-profile-form', async () => {
    await api('business-profile/', 'PATCH', {legal_name: byId('legal-name').value, registration_number: byId('registration-number').value, entity_type: byId('entity-type').value, country: byId('business-country').value, incorporation_date: byId('incorporation-date').value || null, financial_year_end: byId('financial-year-end').value || null, employee_count: byId('employee-count').value === '' ? null : Number(byId('employee-count').value), employees_24h_month: nullable(byId('employees-hours').value), processes_personal_data: nullable(byId('personal-data').value), vat_registered: nullable(byId('vat-registered').value), business_description: byId('business-description').value}); message('Company details saved with a change history.');
  });
  form('turnover-form', async () => {
    const id = byId('turnover-id').value;
    await api(id ? `turnover-declarations/${id}/` : 'turnover-declarations/', id ? 'PATCH' : 'POST', {period_start: byId('turnover-start').value, period_end: byId('turnover-end').value, annual_turnover: byId('annual-turnover').value, currency: byId('turnover-currency').value, taxable_supplies_12m: numberOrNull(byId('taxable-supplies').value), expected_taxable_supplies_12m: numberOrNull(byId('expected-supplies').value), evidence_id: byId('turnover-evidence').value ? Number(byId('turnover-evidence').value) : null, notes: byId('turnover-notes').value}); message('Annual declaration saved. Ledger data remains the separate calculated financial source.');
  });
  byId('new-turnover').addEventListener('click', () => { byId('turnover-form').reset(); byId('turnover-id').value = ''; });
  form('business-import-form', async () => { const data = new FormData(); data.append('file', byId('business-import-file').files[0]); await api('import-business-details/', 'POST', data); message('Company details imported with an audit history.'); });
  form('compliance-record-form', async () => {
    const rule_id = Number(byId('compliance-rule').value); const previous = state.records.find(item => item.rule_id === rule_id);
    await api(previous ? `compliance-records/${previous.id}/` : 'compliance-records/', previous ? 'PATCH' : 'POST', {rule_id, period_end: byId('compliance-period').value || null, status: byId('compliance-status').value, due_date: byId('compliance-due').value || null, evidence_id: byId('compliance-evidence').value ? Number(byId('compliance-evidence').value) : null, notes: byId('compliance-notes').value}); message('Compliance tracking saved. Filing and legal status still require confirmation.');
  });
  byId('compliance-rule').addEventListener('change', fillTracking);
  byId('business-template').addEventListener('click', () => {
    const today = new Date(), end = today.toISOString().slice(0, 10); today.setFullYear(today.getFullYear() - 1);
    const template = {profile: {legal_name: 'Your company legal name', entity_type: 'private_company', country: 'ZA', employee_count: null, processes_personal_data: null, vat_registered: null}, annual_declarations: [{period_start: today.toISOString().slice(0, 10), period_end: end, annual_turnover: '0.00', currency: 'ZAR', taxable_supplies_12m: null, expected_taxable_supplies_12m: null, notes: 'Replace example values with owner-approved figures.'}]};
    const url = URL.createObjectURL(new Blob([JSON.stringify(template, null, 2)], {type: 'application/json'})); const link = element('a'); link.href = url; link.download = 'sme-company-details-template.json'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  byId('create-compliance-agent').addEventListener('click', async () => {
    try { const agents = await api('agents/'); if (agents.some(item => item.name === 'Compliance Advisor')) { message('Compliance Advisor is already available in SME Advisor.'); return; } await api('agents/', 'POST', {name: 'Compliance Advisor', function: 'compliance', objective: 'Review the company profile, annual declarations and compliance screen. Explain missing evidence, use official rule citations, and propose a checklist for administrator review. Do not certify compliance.', tools: ['compliance', 'knowledge'], source_ids: [], enabled: true}); root.dispatchEvent(new Event('studio:reload')); message('Compliance Advisor added. Select it in SME Advisor to run a screening report.'); } catch (error) { message(error.message, true); }
  });
  root.addEventListener('studio:refreshed', () => refresh().catch(error => message(error.message, true)));
})();
