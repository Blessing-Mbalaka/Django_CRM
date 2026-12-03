(() => {
  const root = document.getElementById('agent-studio');
  if (!root) return;
  const get = id => document.getElementById(id);
  const base = root.dataset.api;
  async function api(path, method = 'GET', data) {
    return window.SMEFeedback.request(base + path, {method, credentials:'same-origin', headers: {'Content-Type':'application/json','X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value}, body:data === undefined ? undefined : JSON.stringify(data)});
  }
  function button(label, action) {
    const item = document.createElement('button'); item.type='button'; item.className='btn btn-outline-secondary btn-sm'; item.textContent=label;
    item.onclick=async () => {item.disabled=true;try {await action();} catch(error) {window.SMEFeedback.notify(error.message,'danger');} finally {item.disabled=false;}}; return item;
  }
  async function domains() {
    const list = await api('domains/');
    const select = get('source-domain'), selected = select.value;
    select.replaceChildren(new Option('Unclassified',''), ...list.map(item => new Option(item.name,item.id)));
    select.value=selected;
    get('library-domains').replaceChildren(button('All domains', () => {root.dataset.domain='';root.dispatchEvent(new Event('studio:filter'));}), ...list.map(item => button(item.name+' · '+item.source_count, () => {root.dataset.domain=String(item.id);root.dispatchEvent(new Event('studio:filter'));})));
  }
  const jobStates = new Map();
  async function jobs() {
    const data = await api('jobs/');
    get('background-jobs').replaceChildren(...data.results.slice(0,8).map(job => {
      const previous=jobStates.get(job.id);jobStates.set(job.id,job.status);
      if(previous && previous!==job.status) {
        if(job.status==='completed') window.SMEFeedback.notify('Background '+job.kind+' task completed.','success');
        if(job.status==='failed') window.SMEFeedback.notify(job.error || 'Background task failed. Use Retry to try again.','danger');
        if(job.status==='retrying') window.SMEFeedback.notify('Background task will retry. '+(job.error || ''),'warning');
      }
      const row=document.createElement('div'); row.className='studio-row'; row.textContent=job.kind+' · '+job.status+' · attempt '+job.attempts+(job.error ? ' · '+job.error : '')+(job.status==='queued' ? ' · waiting for worker' : '');
      if(job.execution) { const detail=document.createElement('small');detail.style.display='block';detail.textContent=job.execution.message+' · '+job.execution.elapsed_seconds+'s elapsed';row.append(detail); }
      if(job.result?.embedding_warning) {const warning=document.createElement('small');warning.textContent='Semantic indexing is not ready yet. Your document is available for review and text search.';row.append(warning);}
      if(job.status==='failed') row.append(button('Retry', async () => {await api('jobs/'+job.id+'/retry/','POST',{}); await jobs();}));
      return row;
    }));
  }
  window.smeWaitForJob = async id => {
    get('studio-message').className='alert alert-info'; get('studio-message').textContent='Task queued. Progress appears in Background tasks; start the AI worker if it remains queued.';
    for(let attempt=0;attempt<600;attempt++) {
      const job=await api('jobs/'+id+'/');
      window.SMEFeedback.progress(job);
      if(job.execution) {get('run-status').textContent=job.status==='retrying' ? 'Taking a little longer. Trying again...' : job.status==='queued' ? 'Preparing your answer...' : 'Checking details and preparing your response...';}
      if(job.status==='completed') return job;
      if(job.status==='failed') throw new Error(job.error+' Use Retry in Background tasks.');
      await new Promise(resolve => setTimeout(resolve,2000));
    }
    throw new Error('Task is still pending. Check Background tasks; it continues after this page closes.');
  };
  get('domain-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {await api('domains/','POST',{name:get('domain-name').value,color:'#17594d'});get('domain-name').value='';await domains();window.SMEFeedback.notify('Business domain added.','success');}
    catch(error) {get('studio-message').textContent=error.message;get('studio-message').className='alert alert-danger';window.SMEFeedback.notify(error.message,'danger');}
  });
  root.addEventListener('studio:refreshed', () => domains().catch(() => {}));
  setInterval(() => {if(!document.hidden) jobs().catch(() => {});},3000);
  jobs().catch(() => {});
})();
