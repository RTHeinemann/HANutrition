/* Native panel time editor contract, executed without a fabricated HA transport. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
let Panel;vm.runInNewContext(fs.readFileSync('custom_components/hanutrition/frontend/panel.js','utf8'),{HTMLElement:class{},customElements:{define:(n,c)=>Panel=c},Intl,Date});
assert.equal(typeof Panel.prototype.localInstant,'function','F18 requires a HA-zone time editor, not date-only updates');
const panel=Object.create(Panel.prototype);panel.zone='Europe/Berlin';
assert.equal(panel.localInstant('2026-03-29','01:30'),'2026-03-29T00:30:00.000Z');
assert.equal(panel.localInstant('2026-03-29','03:30'),'2026-03-29T01:30:00.000Z');
assert.throws(()=>panel.localInstant('2026-03-29','02:30'));
assert.throws(()=>panel.localInstant('2026-10-25','02:30'));
assert.equal(panel.localInstant('2026-10-25','02:30','2026-10-25T02:30:00+01:00'),'2026-10-25T02:30:00+01:00');
assert.equal(panel.localInstant('2026-12-23','00:30'),'2026-12-22T23:30:00.000Z');
console.log('P15F_TIME_ZONE_PASS');
