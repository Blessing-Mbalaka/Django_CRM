// Run with: node tests/browser/test_administration_sidebar.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

async function check(canManage) {
  const nodes = new Map();
  const makeNode = () => ({innerHTML:'', textContent:'', hidden:false,
    setAttribute(){}, removeAttribute(){}, addEventListener(){}, querySelectorAll(){return [];},
    after(node){nodes.set('#'+node.id, node);}});
  for (const id of ['academy-management-data', 'academyContent', 'academyManageDialog',
    'academyManageForm', 'academyManageFields', 'academyManageErrors', 'academyManageDialogTitle',
    'academyApp', 'pageTitle', 'navigation', 'academyManageList', 'academyManageEntityTitle', 'mentorOnboarding']) {
    nodes.set('#'+id, makeNode());
  }
  for (const attr of ['data-manage-add', 'data-mentor-invite', 'data-mentor-import', 'data-funding-import']) nodes.set('['+attr+']', makeNode());
  nodes.get('#academy-management-data').textContent = JSON.stringify({can_manage:canManage, can_manage_events:true, endpoints:{courses:'/courses/',events:'/events/'}});
  const classes = new Set();
  const document = {
    querySelector: key => nodes.get(key), querySelectorAll: () => [],
    getElementById: id => nodes.get('#'+id), createElement: makeNode,
    body: {classList:{add:key=>classes.add(key),remove:key=>classes.delete(key)}},
  };
  const window = {AcademyAdminAPI:{list:async()=>[]}};
  const context = vm.createContext({window,document,console,setTimeout,location:{hash:''}});
  vm.runInContext(fs.readFileSync('static/sme/academy/js/academy-admin-schema.js','utf8'), context);
  const entities = {...window.AcademyAdminSchema.entities};
  vm.runInContext(fs.readFileSync('static/sme/academy/js/academy-admin.js','utf8'), context);
  assert.equal(window.AcademyAdmin.canManage,canManage);
  assert.equal(window.AcademyAdmin.canManageEvents,true);
  await window.AcademyAdmin.render();
  const nav = nodes.get('#academyAdministrationNavigation').innerHTML;
  assert.ok(classes.has('academy-administration'));
  assert.ok(!nodes.get('#academyContent').innerHTML.includes('<aside'));
  for (const [key, entity] of Object.entries(entities)) {
    assert.equal(nav.includes(`data-manage-entity="${key}"`),canManage || key==='events',entity.label);
  }
  assert.ok(nav.includes('<svg'));
  assert.ok(nav.includes('Back to Academy'));
  assert.equal(nodes.get('#pageTitle').textContent,canManage?'Administration':'Company events');
}
(async()=>{await check(true);await check(false);console.log('Administration and company-events sidebar checks passed.');})().catch(error=>{console.error(error);process.exitCode=1;});
