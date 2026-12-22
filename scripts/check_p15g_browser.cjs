/* MCP creates proposals first; real human HA browser acts on identical IDs. */
const {chromium}=require('../.ha-p15-test/node_modules/playwright');const fs=require('fs'),assert=require('assert');
(async()=>{
const auth=JSON.parse(fs.readFileSync('.ha-p15-test/test-auth.json')),proposals=JSON.parse(fs.readFileSync('.ha-p15-test/p15f-proposals.json')),base=process.env.HN_TEST_URL;
const browser=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--no-sandbox']});
async function open(name){const c=await browser.newContext({locale:'de-DE'});await c.addInitScript(({token,base})=>localStorage.setItem('hassTokens',JSON.stringify({hassUrl:base,access_token:token.access_token,refresh_token:token.refresh_token,token_type:'Bearer',expires_in:1800,expires:Date.now()+1700000,clientId:base+'/'})),{token:auth[name],base});const page=await c.newPage();await page.goto(base+'/hanutrition');const p=page.locator('hanutrition-panel');await p.getByRole('heading',{name:'Tagesübersicht'}).waitFor();return {page,p};}
const {page,p}=await open('alice'),bob=await open('bob');
async function control(operation){return bob.p.evaluate((p,operation)=>p._hass.callWS({type:'hn_test/control',operation}),operation);}
const entry=await p.evaluate(async p=>{const [f,r]=await p.api('foods/create',{name:'P15g manuelle Korrektur',nutrients:{}},true);const x=await p.api('diary/create_entry',{food_id:f,food_revision:r,quantity:100,unit:'g',meal_type:'snack',local_date:'2026-10-25',occurred_at:'2026-10-25T02:30:00+02:00'},true);return p.api('diary/get_entry',{entry_id:x.entry_id});});
// HA requester rights are checked independently of the confirming human.
for(const state of ['requester_disable','requester_readonly']){
 await control(state);
 const result=await p.evaluate((p,id)=>p._hass.callWS({type:'hanutrition/v1/diary/confirm_delete',subject:p.subject,payload:{proposal_id:id,idempotency_key:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}}),proposals.expire.proposal_id);
 assert.equal(result.error.code,'forbidden');
 const pending=await p.evaluate(p=>p.api('diary/pending_deletions'));assert.equal(pending.proposals.find(x=>x.proposal_id===proposals.expire.proposal_id).can_confirm,false);
 await control('requester_restore');
}
const removed=await control('deleted_request:'+entry.entry_id);assert(removed.data,JSON.stringify(removed));
const denied=await p.evaluate((p,id)=>p._hass.callWS({type:'hanutrition/v1/diary/confirm_delete',subject:p.subject,payload:{proposal_id:id,idempotency_key:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}}),removed.data.proposal_id);assert.equal(denied.error.code,'forbidden');
// Every closure mode discards only its own original manual proposal.
for(const mode of ['button','escape','close','reload']){
 await p.evaluate((p,e)=>p.removeEntry(e),entry);
 const own=await p.evaluate(p=>sessionStorage.getItem(p.ownProposalKey()));assert(own);
 if(mode==='button')await p.locator('dialog').getByRole('button',{name:'Abbrechen',exact:true}).click();
 if(mode==='escape')await page.keyboard.press('Escape');
 if(mode==='close')await p.locator('dialog').evaluate(d=>d.close());
 if(mode==='reload'){await page.reload();await p.getByRole('heading',{name:'Tagesübersicht'}).waitFor();}
 await p.locator('dialog').waitFor({state:'detached'});
 const pending=await p.evaluate(p=>p.api('diary/pending_deletions'));
 assert(!pending.proposals.some(x=>x.proposal_id===own));
 assert(pending.proposals.some(x=>x.proposal_id===proposals.expire.proposal_id),'foreign agent proposal must survive');
}
let saved=entry;
for(const [fold,expected] of [['later','2026-10-25T01:30:00.000Z'],['earlier','2026-10-25T00:30:00.000Z'],['','2026-10-25T00:30:00.000Z']]){
 await p.evaluate((p,e)=>p.editEntry(e),saved);await p.locator('[name=fold]').selectOption(fold);await p.getByRole('button',{name:'Korrektur speichern'}).click();await p.getByText('Korrektur gespeichert.',{exact:true}).waitFor();saved=await p.evaluate((p,id)=>p.api('diary/get_entry',{entry_id:id}),entry.entry_id);assert.equal(saved.occurred_at,expected);
}
await browser.close();console.log('REAL_HA_P15G_REQUESTER_DELETED_DISABLED_READONLY_CANCEL_ESCAPE_CLOSE_RELOAD_FOLD_BOTH_DIRECTIONS_PASS');
})().catch(e=>{console.error(e);process.exit(1)});
