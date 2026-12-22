/* Native panel regressions: minimal DOM model, no fake transport success. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');let Panel;
const controls={};const dialog={innerHTML:'',showModal(){},remove(){},querySelector(id){return controls[id]??=( {} );}};
vm.runInNewContext(fs.readFileSync('custom_components/hanutrition/frontend/panel.js','utf8'),{HTMLElement:class{},customElements:{define:(n,c)=>Panel=c},Intl,Date,document:{createElement:()=>dialog}});
(async()=>{let failures=0;for(const [name,fn] of [
 ['F24 cancel consumes own proposal',async()=>{const p=Object.create(Panel.prototype);p.root={append(){}};const calls=[];p.api=async(op,payload)=>{calls.push([op,payload]);return {proposal_id:'original-own-id',entry:{}};};p.guard=fn=>fn();p.load=async()=>{};p.message=()=>{};await p.removeEntry({entry_id:'entry',version:1});await controls['#cancel'].onclick();assert(calls.some(([op,payload])=>op==='diary/reject_delete'&&payload.proposal_id==='original-own-id'));}],
 ['F25 later to earlier',()=>{const p=Object.create(Panel.prototype);p.zone='Europe/Berlin';assert.equal(Date.parse(p.localInstant('2026-10-25','02:30','2026-10-25T02:30:00+01:00','earlier')),Date.parse('2026-10-25T00:30:00Z'));}],
 ['F25 earlier to later',()=>{const p=Object.create(Panel.prototype);p.zone='Europe/Berlin';assert.equal(Date.parse(p.localInstant('2026-10-25','02:30','2026-10-25T02:30:00+02:00','later')),Date.parse('2026-10-25T01:30:00Z'));}]
 ]){try{await fn();console.log(name+' PASS');}catch(e){failures++;console.error(name+' FAIL: '+e.message);}}process.exitCode=failures?1:0;})();
