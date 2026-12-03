// Unit tests of shared feedback and request handling; no live browser/provider.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const listeners = {}, notices = [];
const root = {contains: () => true, setAttribute: () => {}};
const loading = {hidden:true}, loadingTitle={}, loadingDescription={};
const nodes={'agent-studio':root,'sme-answer-loading':loading,'sme-loading-title':loadingTitle,'sme-loading-description':loadingDescription};
const context = {
  document: {getElementById: id => nodes[id] || null, addEventListener: (name, fn) => {listeners[name] = fn;}},
  window: {JBSToast: {show: (text, tone) => notices.push({text, tone})}},
  FormData, AbortController, TypeError, setTimeout, clearTimeout,
  fetch: async () => ({ok:true, status:200, json:async () => ({done:true})}),
};
vm.runInNewContext(fs.readFileSync('static/sme/ai/feedback.js', 'utf8'), context);
const feedback = context.window.SMEFeedback;
(async () => {
  assert.equal(feedback.validationText({annual_turnover:['Enter a valid number.']}), 'annual turnover: Enter a valid number.');
  assert.match(feedback.errorText(413, {}), /300 MB/);
  assert.match(feedback.errorText(401, {}), /sign in/);
  assert.match(feedback.errorText(403, {detail:'CSRF Failed'}), /refresh/);
  assert.equal(feedback.errorText(422, {id:1,question:'private question',status:'failed',error:'AI is not ready: insufficient memory.'}), 'AI is not ready: insufficient memory.');
  context.fetch = async () => ({ok:false, status:503, json:async () => {throw new SyntaxError('HTML');}});
  await assert.rejects(feedback.request('/test'), /temporarily unavailable/);
  context.fetch = async () => {throw new TypeError('Failed to fetch');};
  await assert.rejects(feedback.request('/test'), /Check your connection/);
  context.fetch = async () => {throw {name:'AbortError'};};
  await assert.rejects(feedback.request('/test'), /taking longer/);
  context.fetch = async () => ({ok:false,status:400,json:async () => ({employee_count:['Must be zero or greater.']})});
  await assert.rejects(feedback.request('/test'), /employee count: Must be zero or greater/);
  context.fetch = async () => ({ok:true,status:202,json:async () => ({job_id:7})});
  assert.equal((await feedback.request('/test')).job_id, 7);
  assert.equal(notices.at(-1).tone, 'info');
  listeners.invalid({target:{labels:[{textContent:'Company name'}],validationMessage:'Please fill out this field.'}});
  assert.equal(notices.at(-1).tone, 'warning');
  listeners.submit({target:{id:'business-profile-form'}});
  assert.match(notices.at(-1).text, /Saving your company details/);
  listeners.click({target:{closest:() => ({disabled:false,type:'button',id:'refresh-data',textContent:'Refresh',matches:() => false})}});
  assert.match(notices.at(-1).text, /Refreshing/);
  const count=notices.length;
  feedback.notify(notices.at(-1).text);
  assert.equal(notices.length,count);
  feedback.busy(true);
  assert.equal(loading.hidden,false);
  feedback.progress({status:'running',kind:'run',execution:{progress:75,message:'Ollama backend model'}});
  assert.equal(loadingTitle.textContent,'Putting it together');
  assert.doesNotMatch(loadingDescription.textContent,/Ollama|backend|model/);
  feedback.progress({status:'retrying',kind:'run'});
  assert.equal(loadingTitle.textContent,'Taking a little longer');
  feedback.progress({status:'running',kind:'run',execution:{progress:85}});
  assert.equal(loadingTitle.textContent,'Checking against your sources');
  feedback.busy(false);
  assert.equal(loading.hidden,true);
  console.log('SME feedback: request, validation, provider error and action checks passed.');
})().catch(error => {console.error(error);process.exitCode=1;});
