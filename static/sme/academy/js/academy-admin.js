(function (API, schema) {
  const configNode = document.querySelector('#academy-management-data');
  if (!configNode) return;
  const config = JSON.parse(configNode.textContent);
  const root = document.querySelector('#academyContent');
  const dialog = document.querySelector('#academyManageDialog');
  const form = document.querySelector('#academyManageForm');
  const fieldsRoot = document.querySelector('#academyManageFields');
  const errorsRoot = document.querySelector('#academyManageErrors');
  const title = document.querySelector('#academyManageDialogTitle');
  let mentorMode = '';
  let currentEntity = 'courses'; let currentItems = []; let editingId = null; let csvMode = false; let csvValidated = false;
  const esc = value => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
  const labelFor = item => item.title || item.name || item.prompt || item.label || item.display_name || item.slug || `#${item.id}`;
  const groups = () => [...new Set(Object.values(schema.entities).map(item => item.group))];
  function notify(message, failed = false) {
    const target = document.querySelector('#toasts');
    if (!target) return;
    const toast = document.createElement('div');
    toast.className = `toast${failed ? ' manage-toast-error' : ''}`;
    toast.setAttribute('role', failed ? 'alert' : 'status');
    toast.textContent = message;
    target.append(toast);
    setTimeout(() => toast.remove(), failed ? 8000 : 5500);
  }

  async function options(field) {
    if (field.type === 'choice') return (config.choices[field.choice] || []).map(([value,label]) => ({ id:value, label }));
    if (field.type !== 'relation') return [];
    return (await API.list(config.endpoints[field.source])).map(item => ({ id:item.id, label:labelFor(item) }));
  }
  async function input(field, value) {
    if (field.name === 'kind') return `<label>Calendar type<select name="kind"><option value="external" ${!value || value === 'external' ? 'selected' : ''}>External event</option><option value="internal" ${value === 'internal' ? 'selected' : ''}>Internal showcase</option><option value="milestone" ${value === 'milestone' ? 'selected' : ''}>Milestone</option></select></label>`;
    const required = field.required || (!field.optional && field.type === 'relation') ? ' required' : '';
    if (field.type === 'checkbox') return `<label class="manage-check"><input name="${field.name}" type="checkbox" ${value ? 'checked' : ''}> ${esc(field.label)}</label>`;
    if (field.type === 'textarea') return `<label>${esc(field.label)}<textarea name="${field.name}"${required}>${esc(value)}</textarea></label>`;
    if (field.type === 'relation' || field.type === 'choice') {
      const items = await options(field);
      return `<label>${esc(field.label)}<select name="${field.name}"${required}><option value="">${field.optional ? 'None' : 'Choose'}</option>${items.map(item => `<option value="${esc(item.id)}" ${String(value ?? '') === String(item.id) ? 'selected' : ''}>${esc(item.label)}</option>`).join('')}</select></label>`;
    }
    const shown = field.type === 'datetime-local' && value ? String(value).slice(0,16) : (field.type === 'json' ? JSON.stringify(value || []) : value ?? '');
    return `<label>${esc(field.label)}<input name="${field.name}" type="${field.type === 'json' ? 'text' : field.type}" value="${esc(shown)}"${required}></label>`;
  }
  async function open(entityKey, id = null) {
    if (!id && schema.entities[entityKey].noCreate) return;
    mentorMode = ''; csvMode = false; csvValidated = false; document.querySelector('#academyManageSave').textContent = 'Save';
    currentEntity = entityKey; editingId = id;
    const entity = schema.entities[entityKey];
    const item = id ? currentItems.find(row => row.id === id) || await API.request(`${config.endpoints[entityKey]}${id}/`) : {};
    title.textContent = `${id ? 'Edit' : 'Add'} ${entity.label}`;
    fieldsRoot.innerHTML = (await Promise.all(entity.fields.map(field => input(field, item[field.name])))).join('');
    errorsRoot.hidden = true; errorsRoot.textContent = '';
    dialog.showModal();
  }
  function openFundingImport(entity = 'funding') {
    mentorMode = '';
    currentEntity = entity; editingId = null; csvMode = true; csvValidated = false;
    title.textContent = currentEntity === 'events' ? 'Import events' : 'Import funding opportunities';
    fieldsRoot.innerHTML = `<label>CSV file<input name="funding_csv" type="file" accept=".csv,text/csv" required></label><p><a class="btn secondary small" href="${config.endpoints[currentEntity]}csv-template/">Download CSV template</a></p>`;
    errorsRoot.hidden = true; errorsRoot.textContent = '';
    document.querySelector('#academyManageSave').textContent = 'Preview CSV'; dialog.showModal();
  }
  function recordData() {
    const entity = schema.entities[currentEntity]; const data = {}; let hasFile = false;
    entity.fields.forEach(field => {
      const control = form.elements[field.name];
      if (field.type === 'file') { if (control.files[0]) hasFile = true; return; }
      if (field.type === 'checkbox') data[field.name] = control.checked;
      else if (field.type === 'number') { if (control.value === '') { if (field.optional) data[field.name] = null; return; } data[field.name] = Number(control.value); }
      else if (field.type === 'relation') data[field.name] = control.value === '' ? null : Number(control.value);
      else if (field.type === 'json') { try { data[field.name] = JSON.parse(control.value || '[]'); } catch (_) { throw new Error(`${field.label} must be valid JSON.`); } }
      else data[field.name] = control.value;
    });
    if (!hasFile) return data;
    const output = new FormData(); Object.entries(data).forEach(([key,value]) => output.append(key, typeof value === 'object' ? JSON.stringify(value) : value));
    entity.fields.filter(field => field.type === 'file').forEach(field => { const file = form.elements[field.name].files[0]; if (file) output.append(field.name, file); });
    return output;
  }
  function renderRows() {
    const entity = schema.entities[currentEntity];
    const rows = currentItems.map(item => `<article class="manage-row"><div><strong>${esc(labelFor(item))}</strong><small>${esc(item.slug || item.status || (currentEntity === 'mentors' ? `${item.email || ''} · ${item.email_verified ? 'Email verified' : 'Email not verified'} · ${item.is_approved ? 'Approved' : 'Pending approval'} · ${item.is_active ? 'Visible' : 'Hidden'} · ${item.future_slots || 0} future slots${!item.future_slots ? ' — mentor needs to publish availability' : ''}` : '') || (item.is_published === false ? 'Draft' : ''))}</small></div><div><button class="btn secondary small" data-manage-edit="${item.id}">Edit</button><button class="btn secondary small danger" data-manage-remove="${item.id}">Archive / remove</button></div></article>`).join('');
    document.querySelector('#academyManageList').innerHTML = rows || '<section class="panel"><p>No records yet. Use Add to create the first one.</p></section>';
    document.querySelector('#academyManageEntityTitle').textContent = entity.label;
  }
  async function loadOnboarding() {
    const target = document.querySelector('#mentorOnboarding');
    if (!target) return;
    target.hidden = currentEntity !== 'mentors';
    if (target.hidden) return;
    const data = await API.request(`${config.endpoints.mentors}onboarding/`);
    target.innerHTML = `<section class="panel"><h3>Mentor onboarding</h3><p>Invite → accept → create password → verify email → approve and publish → mentor adds availability → businesses book.</p><p class="notice">System SMTP: ${data.mail.smtp_configured && data.mail.transactional_enabled ? 'Configured; review delivery below' : 'Needs configuration'} · Public HTTPS email links: ${data.mail.public_https_origin ? 'Configured' : 'Needs public app URL'}</p><h4>Invitations</h4>${data.invitations.map(item => `<article class="manage-row"><div><strong>${esc(item.name)}</strong><small>${esc(item.email)} · ${esc(item.status)} · Email: ${esc(item.email_status)}</small></div>${['pending','expired'].includes(item.status) ? `<button class="btn secondary small" data-mentor-resend="${item.id}">Resend invitation</button>` : ''}</article>`).join('') || '<p>No invitations yet. Add a mentor or upload a CSV.</p>'}</section>`;
  }
  async function openMentor(mode) {
    mentorMode = mode; editingId = null; csvMode = false;
    currentEntity = 'mentors';
    title.textContent = mode === 'invite' ? 'Add mentor' : 'Import mentors CSV';
    const fields = [{name:'name', label:'Full name', type:'text', required:true}, {name:'email', label:'Email address', type:'email', required:true}, ...schema.entities.mentors.fields.filter(field => ['biography','mentor_type','industry_sector','academic_discipline','technical_expertise','experience','years_of_experience','location','latitude','longitude'].includes(field.name))];
    fieldsRoot.innerHTML = mode === 'invite' ? '<p class="manage-help">The mentor receives an invitation and sets their own password. Email verification and administrator approval are required before publication.</p>' + (await Promise.all(fields.map(field => input(field, '')))).join('') : `<p>UTF-8 CSV, up to 500 mentors. All rows are validated before invitations are saved.</p><label>Mentors CSV<input type="file" name="mentor_csv" accept=".csv,text/csv" required></label><a href="${config.endpoints.mentors}csv-template/">Download mentor CSV template</a>`;
    errorsRoot.hidden = true;
    document.querySelector('#academyManageSave').textContent = mode === 'invite' ? 'Send mentor invitation' : 'Import and invite';
    dialog.showModal();
  }
  async function select(entityKey) {
    const add = document.querySelector('[data-manage-add]');
    if (add) add.hidden = !!schema.entities[entityKey].noCreate;
    currentEntity = entityKey;
    document.querySelectorAll('[data-manage-entity]').forEach(button => {
      if (button.dataset.manageEntity === entityKey) button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    });
    currentItems = await API.list(config.endpoints[entityKey]);
    renderRows();
    for (const selector of ['[data-mentor-invite]','[data-mentor-import]']) document.querySelector(selector).hidden = entityKey !== 'mentors';
    const csv = document.querySelector('[data-funding-import]');
    if (csv) { csv.hidden = !['funding','events'].includes(entityKey); csv.textContent = entityKey === 'events' ? 'Import events CSV' : 'Import funding CSV'; }
    await loadOnboarding();
  }
  async function render() {
    const workspace = document.querySelector('#academyApp');
    if (workspace) workspace.scrollTop = 0;
    document.querySelector('#pageTitle').textContent = 'Administration';
    document.querySelectorAll('[data-route]').forEach(button => button.classList.toggle('active', button.dataset.route === 'manage'));
    root.innerHTML = `<section class="banner manage-banner"><div class="banner-copy"><span class="eyebrow">BUSINESS SUPPORT ADMINISTRATION</span><h2>Administration</h2><p>Manage mentor onboarding, learning and business support content in one place.</p></div></section><div class="manage-layout"><aside class="panel manage-menu">${groups().map(group => `<section><h3>${esc(group)}</h3>${Object.entries(schema.entities).filter(([,item]) => item.group === group).map(([key,item]) => `<button type="button" data-manage-entity="${key}">${esc(item.label)}</button>`).join('')}</section>`).join('')}</aside><section><div class="page-heading"><div><h2 id="academyManageEntityTitle">Content</h2><p>Changes are immediately backed by the Academy database.</p></div><div class="manage-heading-actions"><button class="btn secondary" data-mentor-import hidden>Import mentors CSV</button><button class="btn" data-mentor-invite hidden>Add mentor</button><button class="btn secondary" data-funding-import hidden>Import funding CSV</button><button class="btn" data-manage-add>Add item</button></div></div><div id="mentorOnboarding" hidden></div><div id="academyManageList" tabindex="0" aria-label="Management records"></div></section></div>`;
    await select(currentEntity);
  }
  root.addEventListener('click', async event => {
    if (event.target.closest('[data-mentor-invite]')) return openMentor('invite');
    if (event.target.closest('[data-mentor-import]')) return openMentor('csv');
    const resend = event.target.closest('[data-mentor-resend]');
    if (resend) {
      resend.disabled = true;
      try { await API.request(`${config.endpoints.mentors}resend-invitation/`, {method:'POST', body:JSON.stringify({invitation_id:Number(resend.dataset.mentorResend)})}); notify('Replacement invitation saved. Review its email delivery status below.'); await loadOnboarding(); }
      catch (error) { notify(error.message, true); resend.disabled = false; }
      return;
    }
    const entity = event.target.closest('[data-manage-entity]'); if (entity) return select(entity.dataset.manageEntity);
    if (event.target.closest('[data-manage-add]')) return open(currentEntity);
    if (event.target.closest('[data-funding-import]')) return openFundingImport(currentEntity);
    const edit = event.target.closest('[data-manage-edit]'); if (edit) return open(currentEntity, Number(edit.dataset.manageEdit));
    const remove = event.target.closest('[data-manage-remove]');
    if (remove && window.confirm('Archive or remove this record? Learner history will be preserved.')) { await API.remove(config.endpoints[currentEntity], Number(remove.dataset.manageRemove)); await select(currentEntity); }
  });
  form.addEventListener('submit', async event => {
    event.preventDefault(); const save = document.querySelector('#academyManageSave'); save.disabled = true;
    try {
      if (mentorMode) {
        const importingMentors = mentorMode === 'csv';
        const payload = mentorMode === 'csv' ? new FormData() : Object.fromEntries(new FormData(form));
        if (mentorMode === 'csv') payload.append('file', form.elements.mentor_csv.files[0]);
        await API.request(`${config.endpoints.mentors}${mentorMode === 'csv' ? 'import-csv/' : 'invite/'}`, {method:'POST',body:mentorMode === 'csv' ? payload : JSON.stringify(payload)});
        dialog.close(); mentorMode = ''; notify(importingMentors ? 'Mentor invitations saved. Review their email delivery status below.' : 'Mentor invitation saved. Review its email delivery status below.'); await select('mentors');
      } else if (csvMode) {
        const payload = new FormData(); payload.append('file', form.elements.funding_csv.files[0]);
        const result = await API.request(`${config.endpoints[currentEntity]}${csvValidated ? 'import-csv/' : 'preview-csv/'}`, { method: 'POST', body: payload });
        if (!csvValidated) { csvValidated = true; form.elements.funding_csv.disabled = true; errorsRoot.hidden = false; errorsRoot.textContent = `${result.rows.length} valid row(s): ${result.rows.map(row => row.title || row.slug).join('; ')}. Choose Import to save.`; save.textContent = 'Import CSV'; }
        else { dialog.close(); await select(currentEntity); }
      } else {
        const previous = currentItems.find(item => item.id === editingId);
        const saved = await API.save(config.endpoints[currentEntity], recordData(), editingId);
        dialog.close();
        if (currentEntity === 'mentors' && !previous?.is_approved && saved.is_approved) {
          notify('Mentor approved.');
        } else notify(currentEntity === 'mentors' ? 'Mentor profile updated.' : 'Changes saved.');
        await select(currentEntity);
      }
    }
    catch (error) { const message = Object.entries(error.fields || {}).map(([key,value]) => `${key}: ${Array.isArray(value) ? value.join(' ') : value}`).join(' ') || error.message; if (dialog.open) { errorsRoot.hidden = false; errorsRoot.textContent = message; } else notify(message, true); }
    finally { save.disabled = false; }
  });
  dialog.querySelectorAll('[data-dialog-close]').forEach(button => button.addEventListener('click', () => dialog.close()));
  window.AcademyAdmin = { render, open, openFundingImport, canManage: true };
})(window.AcademyAdminAPI, window.AcademyAdminSchema);
