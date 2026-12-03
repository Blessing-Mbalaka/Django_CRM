(() => {
  'use strict';
  const root=document.getElementById('agent-studio');
  if(!root) return;
  const get=id=>document.getElementById(id);
  let state=null;
  function node(tag,text,cls) {const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
  function message(text,failed=false) {window.SMEFeedback.notify(text,failed?'danger':'success');const area=get('studio-message');area.className='alert '+(failed?'alert-danger':'alert-success');area.textContent=text;}
  async function api(path,method='GET',data) {
    return window.SMEFeedback.request(root.dataset.api+path,{method,credentials:'same-origin',headers:{'Accept':'application/json','Content-Type':'application/json','X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value},body:data===undefined?undefined:JSON.stringify(data)});
  }
  async function load() {
    const [result,profile,sources]=await Promise.all([api('maturity-assessment/'),api('maturity-profile/'),api('sources/')]);
    state=result;
    const assessment=result.assessment, area=get('maturity-result');
    area.replaceChildren(node('h3',assessment.stage),node('p','Owner-proposed stage: '+assessment.proposed_stage_label),node('p',assessment.limitations,'studio-muted'));
    if(assessment.known_company_context?.business_description) area.append(node('p','Saved business activities: '+assessment.known_company_context.business_description));
    area.append(node('p',assessment.missing_details.length ? 'Not yet described: '+assessment.missing_details.join(', ')+'.' : 'Your qualitative facts are filled in. Ask the advisor to discuss which descriptions fit and which conflict.'));
    const fields=get('maturity-factor-fields');fields.replaceChildren();
    for(const [key,label] of Object.entries(result.factors)) {
      const input=node('textarea');input.id='maturity-'+key;input.maxLength=3000;input.rows=3;input.className='form-control mb-3';input.value=profile[key]||'';
      const heading=node('label',label);heading.htmlFor=input.id;fields.append(heading,input);
    }
    const stage=get('maturity-proposed-stage');stage.replaceChildren();const blank=node('option','Not sure — ask for a comparison');blank.value='';stage.append(blank);
    const stages=get('maturity-stages');stages.replaceChildren();
    for(const item of assessment.stages) {const option=node('option',item.stage);option.value=item.code;stage.append(option);stages.append(node('h3',item.stage),node('p',item.description));}
    stage.value=profile.proposed_stage||'';get('maturity-rationale').value=profile.rationale||'';
    const source=get('maturity-source');source.replaceChildren();const empty=node('option','Owner declaration — no linked procedure');empty.value='';source.append(empty);
    sources.filter(item=>item.kind==='procedure' && item.status==='verified' && item.rights_confirmed).forEach(item=>{const option=node('option',item.title);option.value=item.id;source.append(option);});source.value=profile.source_id||'';
    const refs=get('maturity-references');refs.replaceChildren();
    for(const ref of assessment.references) {const p=node('p');const link=node('a',ref.title);link.href=ref.url;link.target='_blank';link.rel='noopener noreferrer';p.append(link,node('small',' · '+ref.locator));refs.append(p);}
    const context=await api('context/');
    get('maturity-profile-form').querySelectorAll('input,textarea,select,button').forEach(control=>control.disabled=!context.is_admin);
    get('maturity-setup').disabled=!context.is_admin;
  }
  function choose(agent) {root.dispatchEvent(new CustomEvent('studio:choose-advisor',{detail:{target:'agent:'+agent.id,question:'Using only Churchill and Lewis (1983), compare our saved company facts with the authors’ stages. Explain the supporting and conflicting evidence and any missing facts. Any proposed stage fit must be tentative; do not invent numerical thresholds.'}}));}
  async function action(button,work) {button.disabled=true;try {await work();}catch(error) {message(error.message,true);}finally {button.disabled=false;}}
  get('maturity-setup').addEventListener('click',event=>action(event.currentTarget,async()=>{const agent=await api('maturity-setup/','POST',{});await load();message('Maturity Advisor and the cited author-model research note are ready.');choose(agent);}));
  get('maturity-refresh').addEventListener('click',event=>action(event.currentTarget,async()=>{await load();message('Saved maturity facts refreshed.');}));
  get('maturity-ask').addEventListener('click',event=>action(event.currentTarget,async()=>{const agents=await api('agents/');const agent=agents.find(item=>item.enabled && item.function==='maturity' && item.tools.includes('maturity'));if(!agent)throw new Error('Set up Maturity Advisor first, or ask your company administrator to enable it.');choose(agent);}));
  get('maturity-profile-form').addEventListener('submit',async event=>{
    event.preventDefault();const submit=event.currentTarget.querySelector('[type=submit],button');
    await action(submit,async()=>{const data={proposed_stage:get('maturity-proposed-stage').value,rationale:get('maturity-rationale').value,source_id:get('maturity-source').value?Number(get('maturity-source').value):null};for(const key of Object.keys(state.factors))data[key]=get('maturity-'+key).value;await api('maturity-profile/','PATCH',data);await load();message('Maturity facts saved. No numerical score or automatic stage was assigned.');});
  });
  // Fetch when this page opens; do not reset unsaved form inputs during unrelated refreshes.
  document.querySelectorAll('[data-bot-section="maturity"]').forEach(link=>link.addEventListener('click',()=>load().catch(error=>message(error.message,true))));
  window.addEventListener('popstate',()=>{if(root.dataset.section==='maturity')load().catch(error=>message(error.message,true));});
  if(root.dataset.section==='maturity')load().catch(error=>message(error.message,true));
})();
