/* Native HA panel; no dependencies, CDN, global entities or private localStorage. */
const DE={diary:'Tagebuch',search:'Lebensmittelauswahl',recipes:'Rezepte',unknown:'unbekannt',save:'Speichern',cancel:'Abbrechen',breakfast:'Frühstück',lunch:'Mittagessen',dinner:'Abendessen',snack:'Snacks',energy_kcal:'Energie',protein:'Protein',fat:'Fett',carbohydrate_available:'Verfügbare KH',carbohydrate_total:'Gesamt-KH',fiber:'Ballaststoffe',sugars:'Zucker',saturated_fat:'Gesättigte Fettsäuren',salt:'Salz',sodium:'Natrium',vitamin_a:'Vitamin A',vitamin_c:'Vitamin C',vitamin_d:'Vitamin D',vitamin_e:'Vitamin E',vitamin_k:'Vitamin K',vitamin_b1:'Vitamin B1',vitamin_b2:'Vitamin B2',vitamin_b3:'Vitamin B3',vitamin_b6:'Vitamin B6',vitamin_b9:'Vitamin B9',vitamin_b12:'Vitamin B12',calcium:'Kalzium',iron:'Eisen',magnesium:'Magnesium',potassium:'Kalium',zinc:'Zink',phosphorus:'Phosphor',copper:'Kupfer',manganese:'Mangan',selenium:'Selen',iodine:'Jod',chloride:'Chlorid',alcohol:'Alkohol'};
const metrics=['energy_kcal','protein','fat','carbohydrate_available'];
const MICRO=['fiber','sugars','saturated_fat','salt','sodium','alcohol','vitamin_a','vitamin_c','vitamin_d','vitamin_e','vitamin_k','vitamin_b1','vitamin_b2','vitamin_b3','vitamin_b6','vitamin_b9','vitamin_b12','calcium','iron','magnesium','potassium','zinc','phosphorus','copper','manganese','selenium','iodine','chloride'];
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=v=>v==null?DE.unknown:new Intl.NumberFormat('de-DE',{maximumFractionDigits:3}).format(v);
const fmt1=v=>v==null?'–':(v>0&&v<0.05?'<0,1':new Intl.NumberFormat('de-DE',{maximumFractionDigits:1}).format(v));
const fmt0=v=>v==null?'–':new Intl.NumberFormat('de-DE',{maximumFractionDigits:0}).format(v);
const macroVar=k=>({energy_kcal:'--kcal',protein:'--protein',fat:'--fat',carbohydrate_available:'--carb'})[k]||'--kcal';
const PATHS={apple:'M12 7c-3-2-9-1-9 5 0 4 3 10 6 10 1.4 0 1.7-.9 3-.9s1.6.9 3 .9c3 0 6-6 6-10 0-6-6-7-9-5Zm0 0c0-3 2-5 5-5 0 3-2 5-5 5Zm0 0c0-2-1.6-4-3-4',calendar:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM3 10h18M7 3v4m10-4v4',prev:'m15 6-6 6 6 6',next:'m9 6 6 6-6 6',down:'m6 9 6 6 6-6',plus:'M5 12h14M12 5v14',info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 16v-4h-1m1-4v.2',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 6v6l4 2',flame:'M12 2c1 5-5 7-3 11-2 0-3-2-3-3-4 5-1 12 6 12 6 0 9-5 7-11-1 1-1 1-2 1 .5-4-2-8-5-10ZM9 21c-1-3 2-4 3-7 2 2 4 4 3 7',breakfast:'M3 9h14v5a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6V9Zm14 1h2a3 3 0 0 1 0 6h-2M6 3v2m4-2v2m4-2v2',lunch:'M4 3v6a3 3 0 0 0 6 0V3M7 3v18M19 3c-3 2-4 6-4 10h4m0-10v18',dinner:'M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10ZM18 3v5M15.5 5.5h5',edit:'m4 15 12-12q1-1 2 0l3 3q1 1 0 2L9 20l-6 1 1-6ZM14 5l5 5',close:'M6 6l12 12M6 18 18 6',butter:'m2 14 7-5 13 3-7 6-13-4Zm3-2V8l6-4 9 2v6m-15-4 9 2 6-4m-6 4v5',bread:'M5 12C-1 7 6 3 12 3s13 4 7 9v7q0 2-2 2H7q-2 0-2-2v-7Zm4-3 2-2m2 3 2-2m-6 8 2-2',cucumber:'M16 16a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM5 11l7-7a6 6 0 1 1 8 9l-6 7M7 16h.5m4-2v.5m-1 4v.2',cheese:'M3 12 16 4q5 2 5 8H3v8h18v-2a2 2 0 0 1 0-4v-2M8 16h.1m6 1h.1M16 9h.1',ham:'M7 7c5-7 17-3 14 5-2 6-9 10-15 7-4-2-4-8 1-12Zm10 3a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM6 14q0-3 3-5'};
PATHS.recipe='M4 19.5A2.5 2.5 0 0 1 6.5 17H20V2H6.5A2.5 2.5 0 0 0 4 4.5v15Z M8 6h8 M8 10h8';PATHS.search='M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16Zm10 2-4.35-4.35';
const icon=(name,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${PATHS[name]||PATHS.apple}"/></svg>`;
const foodGlyph=name=>({'Butter':'butter','Malzmehl-Kornbrot':'bread','Gurke':'cucumber','Butterkäse 45% i. Tr.':'cheese','Saftschinken':'ham'})[name]||'apple';
function ring(shares,mini=false,animate=false){
 const radius=mini?18:90,c=2*Math.PI*radius,width=mini?4:17;
 let start=0;
 const gap=shares.filter(o=>o[0]>0).length>1?5:0;
 const arcs=shares.map(([v,color])=>{
  const len=c*Math.min(1,Math.max(0,v)),empty=Math.min(gap,len*.14),dash=Math.max(0,len-empty);
  const off=-start-empty/2;
  const part=v>0?`<circle r="${radius}" stroke="${color}" stroke-linecap="${mini?'round':'butt'}"${animate?` data-dash="${dash}" data-c="${c}" data-offset="${off}"`:''} stroke-dasharray="${animate?'0 '+c:dash+' '+c}" stroke-dashoffset="${off}"/>`:'';
  start+=len;return part;
 }).join('');
 const n=mini?21:101;
 return `<svg viewBox="-${n} -${n} ${2*n} ${2*n}" aria-hidden="true"><g fill="none" stroke-width="${width}" transform="rotate(-90)">${!arcs||mini?`<circle r="${radius}" stroke="var(--track)"/>`:''}${arcs}</g></svg>`;
}
class HANutritionPanel extends HTMLElement{
 constructor(){super();this.attachShadow({mode:'open'});this.view='diary';this.keys=new Map();}
 set hass(value){this._hass=value;if(!this.started&&this.isConnected){this.started=true;this.start();}}
 connectedCallback(){if(this._hass&&!this.started){this.started=true;this.start();}}
 disconnectedCallback(){this.subject=null;this.keys.clear();this.started=false;}
 async api(op,payload={},write=false){
  const fingerprint=op+JSON.stringify(payload);
  if(write){if(!this.keys.has(fingerprint))this.keys.set(fingerprint,(crypto.randomUUID?.()||Array.from(crypto.getRandomValues(new Uint8Array(24)),x=>x.toString(16).padStart(2,'0')).join('')));payload={...payload,idempotency_key:this.keys.get(fingerprint)};}
  const result=await this._hass.callWS({type:'hanutrition/v1/'+op,subject:this.subject,payload});
  if(result.error){const error=new Error(({forbidden:'Zugriff verweigert',conflict:'Zwischenzeitlich geändert – bitte neu laden',validation_error:'Eingaben prüfen',not_found:'Nicht verfügbar',confirmation_expired:'Bestätigung abgelaufen',unavailable:'Integration nicht verfügbar'})[result.error.code]||result.error.code);error.code=result.error.code;throw error;}
  if(write)this.keys.delete(fingerprint);return result.data;
 }
 async start(){try{const caps=await this.api('capabilities');this.subject=caps.subject;this.zone=caps.timezone;this.operations=caps.operations;this.date=new Intl.DateTimeFormat('sv-SE',{timeZone:this.zone}).format(new Date());await this.load();}catch(e){this.shell();this.root.innerHTML='<h2>Willkommen</h2><p>Eigenes persönliches Tagebuch anlegen. Legacy-Daten werden nicht übernommen.</p><button id="onboard">Eigenes Tagebuch erstellen</button>';this.root.querySelector('button').onclick=()=>this.guard(async()=>{const r=await this._hass.callWS({type:'hanutrition/v1/onboarding'});if(r.error)throw Error('Interaktive menschliche Anmeldung erforderlich');this.subject=r.data.subject;await this.start();});}}
 shell(){const today=this.zone?new Intl.DateTimeFormat('sv-SE',{timeZone:this.zone}).format(new Date()):'';const dateText=this.date?new Date(this.date+'T12:00:00Z').toLocaleDateString('de-DE',{day:'2-digit',month:'2-digit',year:'numeric',timeZone:'UTC'}):'';this.shadowRoot.innerHTML=`<style>
 :host{display:block;color:var(--primary-text-color,#202c29);background:var(--primary-background-color,#f4f7f5);height:100%;overflow:auto;font:16px system-ui}*{box-sizing:border-box}main{max-width:1000px;margin:auto;padding:16px 16px 48px}header{display:flex;align-items:center;gap:12px}header img{width:36px;height:36px;border-radius:11px}h1{font-size:21px;letter-spacing:-.55px}header #ha-menu{border:1px solid var(--divider-color,#dce6e6);border-radius:11px;width:38px;height:38px;min-height:38px;padding:0;background:transparent}nav,.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}nav{background:var(--secondary-background-color,#f1f5f5);border-radius:11px;padding:3px;gap:2px;margin:18px 0 21px;flex-wrap:nowrap}nav button{flex:1 0 auto;padding:0 6px;border:0;border-radius:8px;color:var(--secondary-text-color,#586e74);height:34px;min-height:34px;white-space:nowrap;font-size:13px;font-weight:550;background:transparent}nav button:hover{background:var(--divider-color,#dce6e6)}nav .small{display:none}button,input,select,textarea{font:inherit;min-height:44px;border:1px solid #879c92;border-radius:10px;padding:8px 12px;color:inherit;background:var(--card-background-color,#fff)}button{cursor:pointer}button.primary,nav button[aria-current=true]{background:#087957;color:white;border-color:#087957;box-shadow:0 1px 3px #00332526}button:disabled{opacity:.5}label{display:flex;flex-direction:column;gap:6px;margin:12px 0}input,select,textarea{max-width:100%;width:100%}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}article,.card{background:var(--card-background-color,#fff);padding:16px;border:1px solid #c9d6ce;border-radius:14px;margin:12px 0}article p{margin:8px 0}.muted{color:var(--secondary-text-color,#52665b)}#status{white-space:pre-wrap}#status:not(:empty){padding:12px;background:#fff0c7;color:#453700;border-radius:8px}.danger{color:#aa2020}.thumb{width:56px;height:56px;object-fit:cover;border-radius:8px;vertical-align:middle}.hero{max-width:240px;max-height:240px;object-fit:cover;border-radius:12px;margin:8px 0}dialog{border:1px solid #879c92;border-radius:16px;max-width:92vw;color:inherit;background:var(--card-background-color,#fff)}@media(max-width:500px){main{padding:10px}h1{font-size:18px}nav button{flex:1;padding:0 4px;font-size:12px}nav .wide{display:none}nav .small{display:inline}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
 .field{position:relative}.field .unit{position:absolute;right:12px;bottom:12px;color:var(--secondary-text-color,#52665b);font-size:14px}.field input{padding-right:56px}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-left:6px}.dot.known{background:#2e9e5b}.dot.estimated{background:#e0a32e}.dot.missing{background:#c4cfc8}.product{display:flex;gap:18px;align-items:center;flex-wrap:wrap}.chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}.chip{background:#eef3f0;border:1px solid #c9d6ce;border-radius:999px;padding:4px 12px;font-size:14px}.portion{display:flex;gap:12px;flex-wrap:wrap;align-items:end}.portion label{flex:1;min-width:160px}details.micros{border:1px dashed #c9d6ce;border-radius:12px;padding:14px 16px}details.micros summary{cursor:pointer;font-weight:700}footer.bar{position:sticky;bottom:0;background:var(--card-background-color,#fff);border-top:1px solid #c9d6ce;padding:12px 16px calc(12px + env(safe-area-inset-bottom, 0px));display:flex;gap:12px;flex-wrap:wrap;justify-content:flex-end;z-index:5}footer.bar .status{margin-right:auto;color:var(--secondary-text-color,#52665b)}@media (max-width:560px){footer.bar .status{display:none}}</style><style>
.diary-card{--protein:light-dark(#007351,#97edac);--fat:light-dark(#6dce9b,#389b72);--carb:light-dark(#21a974,#56c991);--kcal:light-dark(#355b63,#a5c9d1);--track:light-dark(#dfe9e7,#38494c);--green:light-dark(#076e51,#80e1b4);--mint:light-dark(#e4f6ed,#21443c);--panel:light-dark(#f4f8f7,#202e32);--soft:light-dark(#f1f5f5,#263337);--line:var(--divider-color,#dce6e6);--outline:light-dark(#068aaf,#5bdaf7);--danger:light-dark(#a42d36,#ffa3a7);--fg:var(--primary-text-color,#182f32);--muted:var(--secondary-text-color,#586e74);max-width:624px;margin:0 auto;padding:22px;border-radius:22px;box-shadow:0 8px 36px #1332390d,0 0 0 1px #172a3010;font-size:14px;line-height:1.4;font-variant-numeric:tabular-nums;color:var(--fg)}
.diary-card .diary-top{display:flex;align-items:center;gap:11px}
.diary-card .symbol{width:34px;height:34px;border-radius:11px;display:flex;align-items:center;justify-content:center;background:var(--mint);color:var(--green);flex:none}.diary-card .brand{width:34px;height:34px;border-radius:11px;object-fit:cover;flex:none}
.diary-card .brand-btn{border:0;background:transparent;padding:0;cursor:pointer;line-height:0;flex:none;border-radius:11px}
.diary-card h1{font-size:21px;letter-spacing:-.55px;line-height:1.25;margin:0}
.diary-card h2{font-size:17px;letter-spacing:-.35px;line-height:1.3;margin:0}
.diary-card .date{border:1px solid var(--line);border-radius:11px;margin-left:auto;position:relative;font-size:13px;display:flex;align-items:center;height:36px}
.diary-card .date button{min-width:33px;min-height:36px;padding:0;display:inline-flex;align-items:center;justify-content:center;gap:6px;font-weight:600;border:0;border-radius:10px;background:transparent;color:inherit;touch-action:manipulation}.diary-card .date button:hover{background:var(--soft)}
.diary-card .date label{position:relative;display:flex;align-items:center;gap:7px;padding:0 5px;height:36px;font-weight:600;cursor:pointer;flex-direction:row;margin:0}
.diary-card .date input{position:absolute;inset:0;opacity:0;width:100%;height:100%;padding:0;cursor:pointer;min-height:0;border:0}.diary-card .date input::-webkit-calendar-picker-indicator{position:absolute;inset:0;width:100%;height:100%;margin:0;padding:0;cursor:pointer}
.diary-card .date label:focus-within{outline:2px solid var(--outline);border-radius:6px}
.diary-card #today{font-size:13px;color:var(--green);padding:0 6px;min-height:36px}
.diary-card .row{display:flex;align-items:center;gap:8px}
.diary-card .diary-title{justify-content:space-between;margin-top:18px}
.diary-card .caption,.diary-card .note,.diary-card .muted,.diary-card footer{font-size:12px;color:var(--muted)}
.diary-card .caption{display:flex;align-items:center;gap:6px}
.diary-card .caption svg{color:var(--green)}
.diary-card .overview{display:grid;grid-template-columns:42% 1fr;gap:5%;align-items:center;margin:15px 0 13px}
.diary-card .chart{width:min(100%,202px);position:relative;margin:0 auto;aspect-ratio:1}
.diary-card .chart>svg{width:100%;height:auto;overflow:visible}
.diary-card .center{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;color:var(--muted);font-size:14px;gap:3px;pointer-events:none}
.diary-card .center strong{font-size:31px;letter-spacing:-1.1px;line-height:1.18;color:var(--fg);font-weight:690}
.diary-card .center svg{color:var(--green)}
.diary-card #distribution{padding-right:7px}
.diary-card .nutrient+.nutrient{margin-top:19px}
.diary-card .nutrient .row{gap:8px;font-size:13px;font-weight:550}
.diary-card .nutrient strong{margin-left:auto;font-size:15px;font-weight:650;letter-spacing:-.3px}
.diary-card .nutrient .percent{color:var(--muted);min-width:40px;text-align:right;font-size:13px}
.diary-card .track{background:var(--soft);height:7px;border-radius:4px;overflow:hidden;margin-top:6px;position:relative}
.diary-card .segmented{display:flex;gap:2px;background:var(--soft);border-radius:11px;padding:3px;margin:10px 0 2px}
.diary-card .segmented button{flex:1;border:0;background:transparent;color:var(--muted);border-radius:8px;min-height:34px;font-size:13px;font-weight:550;padding:0 6px}
.diary-card .segmented button[aria-pressed="true"]{background:var(--green);color:#fff;box-shadow:0 1px 3px #00332526}
.diary-card .extra-note{margin:6px 2px 0}
.diary-card .track i{display:block;background:var(--color);height:100%;border-radius:4px;transition:width .8s cubic-bezier(.2,.7,.2,1)}
.diary-card .note{display:flex;align-items:center;gap:6px;justify-content:center;margin:auto;min-height:28px;padding:2px 6px;font-weight:450;border:0;background:none}
.diary-card .small{display:none}
.diary-card .section{border-top:1px solid var(--line);margin-top:17px;padding-top:17px}
.diary-card .head{display:flex;align-items:center;justify-content:space-between;margin-bottom:13px}
.diary-card .primary{border:0;border-radius:10px;min-width:0;min-height:36px;padding:0 13px;font-size:13px;font-weight:650;gap:6px;touch-action:manipulation;display:inline-flex;align-items:center;justify-content:center;background:#087957;color:#fff;box-shadow:0 1px 3px #00332526}.diary-card .primary:hover{background:#056749}
.diary-card .primary:hover{background:#056749}
.diary-card .meal{background:var(--panel);padding:3px 16px;border-radius:16px;margin-top:10px}
.diary-card .mealToggle{display:flex;justify-content:space-between;width:100%;gap:8px;min-height:52px;text-align:left;padding:0;border:0;background:none;align-items:center}
.diary-card .mealToggle>svg:first-child{color:var(--green);margin-right:2px}
.diary-card .mealToggle>svg:last-child{color:var(--muted)}
.diary-card .mealToggle[aria-expanded=true]>svg:last-child{transform:rotate(180deg)}
.diary-card .mealTitle{font-size:16px;font-weight:700;letter-spacing:-.3px}
.diary-card .mealCount{margin-left:auto;font-size:12px;color:var(--muted);font-weight:450}
.diary-card .mealKcal{font-size:14px;font-weight:650;color:var(--fg);margin:0 4px 0 6px}
.diary-card .stats{display:grid;grid-template-columns:1.2fr 1fr 1fr 1fr;margin:3px 0 15px}
.diary-card .metric{display:flex;align-items:center;gap:7px;justify-content:center;font-size:12px;color:var(--muted)}
.diary-card .metric+.metric{border-left:1px solid var(--line)}
.diary-card .metric strong,.diary-card .metric span{display:block;overflow-wrap:anywhere}
.diary-card .metric strong{color:var(--fg);font-size:14px;letter-spacing:-.2px;font-weight:650}
.diary-card .metric:first-child{justify-content:flex-start}
.diary-card .mini{width:41px;height:41px;position:relative;flex:none}
.diary-card .mini span{position:absolute;inset:0;display:grid;place-items:center;font-size:10px;color:var(--fg);font-weight:650}
.diary-card .mini svg{width:100%}
.diary-card .food{display:flex;align-items:center;padding:10px 0;border-top:1px solid var(--line);gap:10px}
.diary-card .food .foodText{flex:1;min-width:0;overflow-wrap:anywhere}
.diary-card .food strong{font-size:14px;font-weight:650}
.diary-card .food .qty{font-size:13px;font-weight:450;color:var(--muted);margin-left:4px;white-space:nowrap}
.diary-card .food .muted{margin-top:3px}
.diary-card .itemIcon{width:36px;height:36px;flex-shrink:0;display:grid;place-items:center;border-radius:11px;background:var(--surface,#fff);color:var(--green)}
.diary-card .food .energy{font-size:13px;font-weight:600;white-space:nowrap}
.diary-card .iconBtn{width:34px;color:var(--muted);flex-shrink:0;padding:0;border:0;background:none;min-height:34px;display:inline-flex;align-items:center;justify-content:center}
.diary-card .link{color:var(--green);font-size:13px;padding:0 5px;border:0;background:none;display:inline-flex;align-items:center;justify-content:center;gap:6px}
.diary-card .meal .link{border-top:1px solid var(--line);width:100%;border-radius:0 0 10px 10px;min-height:42px}
.diary-card .hint{margin-top:14px;text-align:center;line-height:1.6}
.diary-card dialog{border:none;background:var(--card-background-color,#fff);color:var(--fg);width:min(440px,94vw);border-radius:20px;box-shadow:0 12px 70px #001c2440;padding:21px}
.diary-card dialog::backdrop{background:#0d272c66}
.diary-card dialog h2{overflow-wrap:anywhere;min-width:0}
.diary-card dialog p{margin:12px 0;line-height:1.55}
.diary-card dialog .row{justify-content:space-between}
@media(max-width:564px){
 .diary-card{padding:15px}.diary-card h1{font-size:18px}.diary-card h2{font-size:16px}
 .diary-card .overview{grid-template-columns:42% 1fr;gap:4%;margin:15px 0 10px}
 .diary-card .center strong{font-size:clamp(20px,5.6vw,27px)}.diary-card .center{font-size:12px;gap:1px}.diary-card .center svg{width:20px;height:20px}
 .diary-card #distribution{padding:0}.diary-card .nutrient+.nutrient{margin-top:13px}.diary-card .nutrient .row{font-size:12px;gap:4px}.diary-card .nutrient strong{font-size:13px}.diary-card .nutrient .percent{font-size:11px;min-width:32px}
 .diary-card .track{height:6px;margin-top:4px}
 .diary-card .meal{padding:2px 11px}.diary-card .mealTitle{font-size:15px}.diary-card .mealToggle{gap:5px;min-height:47px}
 .diary-card .stats{grid-template-columns:repeat(4,1fr);margin:3px -4px 12px}
 .diary-card .metric{flex-direction:column;gap:4px;text-align:center;font-size:11px}.diary-card .metric strong{font-size:13px}
 .diary-card .mini{width:38px;height:38px}
 .diary-card .note,.diary-card .caption,.diary-card .muted{font-size:11px}
 .diary-card .food{gap:6px;flex-wrap:wrap}.diary-card .food strong{font-size:13px}.diary-card .food .energy,.diary-card .food .qty{font-size:12px}
 .diary-card .food .foodText{flex-basis:40%}.diary-card .food .iconBtn{width:28px}.diary-card .food .muted{margin-top:2px}
 .diary-card .meal .food .itemIcon{display:none}
 .diary-card .date button{min-width:28px}.diary-card .date label{padding:0 2px;font-size:12px}
 .diary-card .primary{padding:0 10px;font-size:12px}
 .diary-card .section{margin-top:13px;padding-top:13px}
 .diary-card .head{margin-bottom:10px}
 .diary-card .wide{display:none}.diary-card .small{display:inline}
}
@media(max-width:420px){
 .diary-card .date label svg{display:none}.diary-card .date button{min-width:26px}.diary-card .date{font-size:12px}
 .diary-card .mealKcal{font-size:13px;margin:0 2px}.diary-card .mealCount{font-size:11px}
 .diary-card .food .qty{display:block;margin-left:0}.diary-card .food .energy{align-self:flex-start;margin-top:2px}
 .diary-card .meal .food .foodText{flex-basis:55%}
}
@media(max-width:365px){
 .diary-card{padding:11px}.diary-card h1{font-size:17px}.diary-card .symbol{width:30px;height:30px}
 .diary-card .date button{min-width:23px}.diary-card .date label{font-size:11px}
 .diary-card .center strong{font-size:18px}.diary-card .metric strong{font-size:12px}
 .diary-card .meal{padding:1px 8px}
 .diary-card .primary{padding:0 7px;font-size:11px;gap:4px}
 .diary-card #add{font-size:12px}
 .diary-card .date label{padding:0 1px}
 .diary-card #today{padding:0 3px}
 .diary-card .food .energy{font-size:11px}
 .diary-card .meal .food .foodText{flex-basis:50%}
 .diary-card .caption{font-size:10px}.diary-card .note{font-size:10.5px}
 .diary-card .nutrient .row,.diary-card .nutrient strong{font-size:11px}.diary-card .nutrient .percent{font-size:10px;min-width:26px}
}

.diary-card .catalog h2{font-size:17px;letter-spacing:-.35px;line-height:1.3;margin:0}
.diary-card .catalog .catalog-head{display:flex;align-items:center;justify-content:space-between}
.diary-card .catalog .primary{border:0;border-radius:10px;min-width:0;min-height:36px;padding:0 13px;font-size:13px;font-weight:650;gap:6px;touch-action:manipulation;display:inline-flex;align-items:center;justify-content:center;background:#087957;color:#fff;box-shadow:0 1px 3px #00332526}.diary-card .catalog .primary:hover{background:#056749}
.diary-card .catalog .primary:hover{background:#056749}
.diary-card .catalog .search{display:flex;flex-direction:row;align-items:center;gap:8px;background:var(--panel);border-radius:11px;padding:0 12px;margin:14px 0;color:var(--muted)}
.diary-card .catalog .search input{background:none;border:none;color:var(--fg);padding-left:0;min-height:40px}
.diary-card .catalog .catalog-filter{display:flex;align-items:center;gap:12px;margin:0 0 10px}
.diary-card .catalog .filter{display:flex;flex-direction:row;align-items:center;gap:8px;margin:0;font-size:13px;font-weight:550}
.diary-card .catalog .filter select{width:auto;min-height:36px;padding:0 10px}
.diary-card .catalog .filter input[type=checkbox]{width:18px;height:18px;flex:0 0 auto;margin:0;accent-color:var(--green);cursor:pointer}
.diary-card .catalog .filter:has(input[type=checkbox]){white-space:nowrap}
.diary-card .catalog .food{display:flex;align-items:center;padding:10px 0;border-top:1px solid var(--line);gap:10px}
.diary-card .catalog .food:first-child{border-top:0}
.diary-card .catalog .food .foodText{flex:1;min-width:0;overflow-wrap:anywhere}
.diary-card .catalog .food strong{font-size:14px;font-weight:650}
.diary-card .catalog .food .muted{margin-top:3px;font-size:12px;color:var(--muted)}
.diary-card .catalog .itemIcon{width:36px;height:36px;flex-shrink:0;display:grid;place-items:center;border-radius:11px;background:var(--mint);color:var(--green)}
.diary-card .catalog .thumb{width:36px;height:36px;object-fit:cover;border-radius:11px;flex-shrink:0}
.diary-card .catalog .iconBtn{width:34px;color:var(--muted);flex-shrink:0;padding:0;border:0;background:none;min-height:34px;display:inline-flex;align-items:center;justify-content:center}
.diary-card .catalog .iconBtn[data-item]{color:var(--green)}
.diary-card .catalog .blank{padding:18px;text-align:center;color:var(--muted)}
@media(max-width:564px){.diary-card .catalog h2{font-size:16px}.diary-card .catalog .food{gap:6px}.diary-card .catalog .food strong{font-size:13px}.diary-card .catalog .food .muted{font-size:11px}.diary-card .catalog .iconBtn{width:28px}}
.diary-card .badge{display:inline-flex;align-items:center;gap:4px;margin-top:4px;background:var(--mint);color:var(--green);border-radius:999px;padding:2px 8px;font-size:12px;font-weight:600}
.diary-card .comp{display:flex;align-items:center;gap:10px;padding:8px 0;border-top:1px solid var(--line);flex-wrap:wrap}
.diary-card .comp label{display:flex;flex-direction:row;align-items:center;gap:6px;margin:0}
.diary-card .comp strong{flex:1;min-width:120px}
.diary-card .comp .unit{margin:0}
.diary-card .comp input{width:90px;min-height:36px}
.diary-card .totalRow{display:flex;gap:12px;align-items:center;flex-wrap:wrap;background:var(--panel);border-radius:11px;padding:10px 12px;margin-top:10px}
.diary-card .componentPicker{margin-top:12px}
.diary-card .pickerRow{display:flex;align-items:center;gap:10px;padding:8px 0;border-top:1px solid var(--line)}
.diary-card .recipeImage{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:12px 0}
.diary-card .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:12px 0}
.diary-card .overview.extra{grid-template-columns:1fr 1fr;align-items:start}
.diary-card .overview.extra .nutrient .wide{display:inline}
.diary-card .extraCol{min-width:0}
.diary-card .goalBand{position:absolute;top:0;bottom:0;background:rgba(7,110,81,.20);z-index:0}
.diary-card .goalLine.light{background:#fff}
.diary-card .goalLine{position:absolute;top:0;bottom:0;width:2px;background:var(--green,#076e51);transform:translateX(-1px);z-index:2}
.diary-card .nutrient[data-tip]{cursor:pointer}
.diary-card .nutrient[data-tip]:focus-visible{outline:2px solid var(--outline);outline-offset:2px;border-radius:8px}
.diary-card .goalTip{margin-top:6px;font-size:12px;color:var(--secondary-text-color,#586e74);background:var(--panel,#f4f8f7);border:1px solid var(--line,#dce6e6);border-radius:8px;padding:5px 9px;display:inline-block}
.diary-card .goalTip[hidden]{display:none}
.diary-card .track i{z-index:1}
.diary-card .nutrient .small{display:none}
@media(max-width:500px){.diary-card .nutrient .small{display:inline}}
</style><main><article class="card diary-card"><div class="diary-top"><button type="button" class="brand-btn" id="ha-sidebar" aria-label="Home-Assistant-Menü öffnen"><img class="brand" src="/hanutrition-brand/icon.png" alt=""></button><h1>Ernährung</h1><div class="date"><button id="prev" aria-label="Vortag">${icon('prev',16)}</button><label><span id="calendar">${icon('calendar',16)}</span><span id="day">${this.date&&this.date===today?'Heute, ':''}${dateText}</span><input type="date" id="date" value="${esc(this.date||'')}" min="0001-01-01" max="9999-12-31" aria-label="Datum auswählen"></label><button id="next" aria-label="Folgetag">${icon('next',16)}</button></div><button id="today" ${this.date!==today?'':'hidden'}>Heute</button></div><nav>${['diary','search','recipes'].map(v=>`<button data-view="${v}" aria-current="${this.view===v}">${v==='diary'?DE[v]:`<span class="wide">${DE[v]}</span><span class="small">${v==='search'?'Lebensmittel':'Rezepte'}</span>`}</button>`).join('')}</nav><p id="status" role="status" aria-live="polite"></p><section id="content"></section></article></main>`;
  this.root=this.shadowRoot.querySelector('#content');this.shadowRoot.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{const next=b.dataset.view;if(next==='diary'&&this.view!=='diary')this._animateNext=true;this.view=next;this.guard(()=>this.load());});
  for(const [id,n] of [['prev',-1],['next',1]]){const b=this.shadowRoot.querySelector('#'+id);if(b)b.onclick=()=>{this.date=this.nextDate(this.date,n);this.guard(()=>this.load());};}
  const tb=this.shadowRoot.querySelector('#today');if(tb)tb.onclick=()=>{this.date=today;this.guard(()=>this.load());};
  const di=this.shadowRoot.querySelector('#date');if(di)di.onchange=e=>{this.date=e.target.value;this.guard(()=>this.load());};
  const sb=this.shadowRoot.querySelector('#ha-sidebar');if(sb)sb.onclick=()=>this.toggleSidebar();
 }
 toggleSidebar(){
  try{
   const walk=(root,sel)=>{let el=null;const visit=(r)=>{if(!r)return false;const f=r.querySelector(sel);if(f){el=f;return true;}for(const n of r.querySelectorAll('*')){if(n.shadowRoot&&visit(n.shadowRoot))return true;}return false;};visit(root);return el;};
   const ha=document.querySelector('home-assistant');if(!ha)return;
   const drawer=walk(ha.shadowRoot,'app-drawer')||walk(ha.shadowRoot,'ha-drawer')||walk(ha.shadowRoot,'paper-drawer-panel');
   if(!drawer)return;
   if(typeof drawer.toggle==='function')drawer.toggle();
   else if('opened' in drawer)drawer.opened=!drawer.opened;
   else if('open' in drawer)drawer.open=!drawer.open;
  }catch(e){/* Menü bleibt über die Standard-UI erreichbar */}
 }
 async guard(fn){this.shadowRoot.querySelectorAll('button').forEach(b=>b.disabled=true);try{await fn();}catch(e){this.shadowRoot.querySelector('#status').textContent=e.message;}finally{this.shadowRoot.querySelectorAll('button').forEach(b=>b.disabled=b.dataset.unavailable==='true');}}
 message(text){this.shadowRoot.querySelector('#status').textContent=text;}
 async load(){this.shell();await this.discardOwnProposal();if(!this.subject)throw Error('Kein persönliches Tagebuch zugeordnet');if(this.view==='diary')await this.diary();else if(this.view==='recipes')await this.recipes();else await this.search();}
 nextDate(date,n){const d=new Date(date+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);}
 nutrients(values){return metrics.map(k=>`${DE[k]}: ${fmt(values[k]?.value)} ${k==='energy_kcal'?'kcal':'g'}${values[k]?.status==='estimated'?' (geschätzt)':values[k]?.status==='legacy_unverified'?' (ungeprüft)':''}`).join(' · ');}
 micros(values){const parts=[];for(const k of MICRO){const n=values[k];if(n&&n.value!=null)parts.push(`${DE[k]}: ${fmt(n.value)} ${n.unit}${k==='alcohol'&&n.unit==='g'?` (≈ ${fmt1(n.value/0.789)} % vol)`:''}${n.status==='estimated'?' (geschätzt)':n.status==='legacy_unverified'?' (ungeprüft)':''}`);}return parts.join(' · ');}
 mealSelect(selected='breakfast'){return `<label>Mahlzeit<select name="meal_type">${['breakfast','lunch','dinner','snack'].map(m=>`<option value="${m}" ${m===selected?'selected':''}>${DE[m]}</option>`).join('')}</select></label>`;}
 timeParts(instant){const parts=new Intl.DateTimeFormat('sv-SE',{timeZone:this.zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(new Date(instant));const p=Object.fromEntries(parts.map(x=>[x.type,x.value]));return {date:`${p.year}-${p.month}-${p.day}`,time:`${p.hour}:${p.minute}:${p.second}`};}
 localInstant(date,time,original=null,fold=''){
  const normalized=time.length===5?time+':00':time;
  if(original&&!fold){const p=this.timeParts(original);if(p.date===date&&p.time===normalized)return original;}
  const guess=Date.parse(date+'T'+normalized+'Z');const candidates=[];
  for(let minutes=-840;minutes<=840;minutes+=15){const instant=new Date(guess+minutes*60000).toISOString();const p=this.timeParts(instant);if(p.date===date&&p.time===normalized)candidates.push(instant);}
  if(candidates.length===1)return candidates[0];
  if(candidates.length>1&&fold)return fold==='earlier'?candidates[0]:candidates[candidates.length-1];
  throw Error(candidates.length?'Doppelte Uhrzeit: erstes oder zweites Auftreten wählen.':'Diese Uhrzeit existiert in der HA-Zeitzone nicht.');
 }
 async diary(){
  const [summary,list]=await Promise.all([this.api('diary/day_summary',{local_date:this.date}),this.api('diary/list',{start_date:this.date,end_date_exclusive:this.nextDate(this.date,1),limit:200})]);
  let goals=null;try{goals=(await this.api('goals/get',{local_date:this.date}))?.goal||null}catch(e){goals=null}
  this._diary={summary,list,goals};
  if(!this.expanded||this.expanded.date!==this.date){this.expanded={date:this.date,set:new Set()};}
  this.renderDiary();
  if(list.has_more){const p=document.createElement('p');p.className='hint';p.textContent='Mehr als 200 Einträge: weitere Einträge über die paginierte API verfügbar.';this.root.append(p);}
 }
 renderDiary(){
  const {summary,list,goals}=this._diary;
  const dayTotals={};for(const k of metrics)dayTotals[k]=summary.metrics[k]?.known_sum??null;
  const macroEnergy={protein:(dayTotals.protein||0)*4,fat:(dayTotals.fat||0)*9,carbohydrate_available:(dayTotals.carbohydrate_available||0)*4};
  const macroTotal=macroEnergy.protein+macroEnergy.fat+macroEnergy.carbohydrate_available;
  const ratio=k=>macroTotal?macroEnergy[k]/macroTotal:0;
  const statusText=list.entries.length?'Erfasster Tag – Vollständigkeit nicht bestätigt':'Keine Einträge: Aufnahme unbekannt';
  const diaryView=this._diaryView||(this._diaryView=(()=>{try{return globalThis.localStorage?.getItem('hanutrition.diaryView')||'macros'}catch(e){return 'macros'}})());
  // Animate only on day/view change; meal expand/collapse re-renders statically.
  const animKey=(this.date||'')+'|'+diaryView;
  const shouldAnimate=this._animKey!==animKey||this._animateNext;
  this._animateNext=false;
  this._animKey=animKey;
  const barW=pct=>shouldAnimate?`data-w="${pct}" style="width:0%"`:`style="width:${pct}%"`;
  const goalOf=k=>goals?.values?.[k]||null;
  const goalNum=v=>v==null?'–':(Number.isInteger(v)?fmt0(v):fmt1(v));
  const goalText=g=>{if(!g)return '';if(g.mode==='range')return `Ziel ${goalNum(g.minimum)}–${goalNum(g.maximum)} ${g.unit}`;if(g.mode==='minimum')return `Ziel mind. ${goalNum(g.minimum)} ${g.unit}`;if(g.mode==='maximum')return `Ziel max. ${goalNum(g.maximum)} ${g.unit}`;return `Ziel ${goalNum(g.minimum)} ${g.unit}`;};
  const goalMarkers=(actual,g)=>{if(!g)return{max:Math.max(actual||0,1)*1.15,html:''};let max=g.maximum??g.minimum;if(g.mode==='minimum'&&actual>g.minimum)max=actual;max*=1.18;if(actual>max)max=actual*1.08;const pct=v=>Math.min(100,Math.max(0,v/max*100));const line=v=>`<span class="goalLine${actual>=v?' light':''}" style="left:${pct(v)}%"></span>`;let html='';if(g.mode==='range')html=`<span class="goalBand" style="left:${pct(g.minimum)}%;width:${pct(g.maximum)-pct(g.minimum)}%"></span>${line(g.minimum)}${line(g.maximum)}`;else html=line(g.maximum??g.minimum);return{max,html};};
  const macroRow=(k,short)=>{const actual=dayTotals[k];const barVal=actual??0;const g=goalOf(k);const {max,html}=goalMarkers(barVal,g);const ref=g?(g.maximum??g.minimum):null;return `<div class="nutrient${g?' data-tip':''}" ${g?`data-tip="${goalText(g)} / Tag" tabindex="0" role="button" aria-expanded="false"`:''} style="--color:var(${macroVar(k)})"><div class="row"><span class="wide">${short}</span><span class="small">${k==='carbohydrate_available'?'KH':DE[k]}</span><strong>${fmt1(actual)} ${esc(summary.metrics[k]?.unit||(k==='energy_kcal'?'kcal':'g'))}</strong><span class="percent">${ref&&actual!=null?fmt0(actual/ref*100)+' %':'–'}</span></div><div class="track"><i ${barW(max?Math.min(100,barVal/max*100):0)}></i>${html}</div>${g?`<div class="goalTip" hidden>${goalText(g)} / Tag</div>`:''}</div>`;};
  const distribution=['energy_kcal','protein','fat','carbohydrate_available'].map(k=>macroRow(k,k==='carbohydrate_available'?'Kohlenhydrate':DE[k])).join('');
  const extras=['fiber','sugars','saturated_fat','salt','sodium','alcohol'];
  const extraSums={};for(const k of extras){const withValue=list.entries.filter(e=>e.nutrients[k]&&e.nutrients[k].value!=null);extraSums[k]={sum:withValue.reduce((a,e)=>a+e.nutrients[k].value,0),count:withValue.length,unit:withValue.length?withValue[0].nutrients[k].unit:(k==='sodium'?'mg':'g')} }
  const EXTRA_REF={fiber:30,sugars:50,saturated_fat:20,salt:6,sodium:2400,alcohol:20};
  const EXTRA_SHORT={fiber:'BS',sugars:'Zucker',saturated_fat:'ges. Fett',salt:'Salz',sodium:'Natrium',alcohol:'Alkohol'};
  const EXTRA_COLOR={fiber:'--carb',sugars:'--fat',saturated_fat:'--fat',salt:'--kcal',sodium:'--kcal',alcohol:'--danger'};
  const extraRow=k=>{const s=extraSums[k];const actual=s.count?s.sum:0;const g=goalOf(k);const ref=g||{mode:'maximum',maximum:EXTRA_REF[k],unit:s.unit};const {max,html}=goalMarkers(actual,ref);const label=g?goalText(g):`Orientierung ${goalNum(EXTRA_REF[k])} ${esc(s.unit)}`;const tip=g?`${goalText(g)} / Tag`:`Orientierung ${goalNum(EXTRA_REF[k])} ${esc(s.unit)} / Tag (DGE/WHO)`;return `<div class="nutrient data-tip" data-tip="${tip}" tabindex="0" role="button" aria-expanded="false" style="--color:var(${EXTRA_COLOR[k]})"><div class="row"><span class="wide">${k==='saturated_fat'?'ges. Fettsäuren':DE[k]}</span><strong>${s.count?fmt1(s.sum)+' '+esc(s.unit):'–'}</strong></div><div class="track"><i ${barW(s.count&&max?Math.min(100,s.sum/max*100):0)}></i>${html}</div><div class="goalTip" hidden>${tip}</div></div>`;};
  const extraDistribution=[extras.slice(0,3),extras.slice(3)].map(col=>`<div class="extraCol">${col.map(extraRow).join('')}</div>`).join('');
  const meals=['breakfast','lunch','dinner','snack'].map(meal=>{
   const items=list.entries.filter(x=>x.meal_type===meal);
   const open=this.expanded.set.has(meal);
   const mealSums={};for(const k of metrics)mealSums[k]=items.reduce((a,e)=>a+((e.nutrients[k]&&e.nutrients[k].value!=null)?e.nutrients[k].value:0),0);
   const stats=items.length?`<div class="stats">${metrics.map(k=>{const pct=dayTotals[k]?mealSums[k]/dayTotals[k]:0;return `<div class="metric" title="${DE[k]} · Anteil am Tag"><div class="mini">${ring([[Math.min(1,Math.max(0,pct)),`var(${macroVar(k)})`]],true)}<span>${dayTotals[k]?fmt0(pct*100)+'%':'–'}</span></div><div><span>${k==='carbohydrate_available'?'KH':DE[k]}</span><strong>${fmt1(mealSums[k])} ${esc(summary.metrics[k]?.unit||(k==='energy_kcal'?'kcal':'g'))}</strong></div></div>`;}).join('')}</div>`:'';
   const rows=items.map(entry=>{
    const parts=[];for(const [key,label] of [['protein','P'],['fat','F'],['carbohydrate_available','KH']]){const v=entry.nutrients[key]?.value;if(v!=null)parts.push(`${label} ${fmt1(v)} g`);}
    const kcal=entry.nutrients.energy_kcal?.value;
    const micros=this.micros(entry.nutrients);
    const legacy=Object.entries(entry.nutrients).filter(([k,v])=>v.legacy_exact!=null).map(([k,v])=>`Legacy-Original ${k}: ${esc(v.legacy_exact)} ${esc(v.unit)} (ungeprüft; keine vertrauenswürdige Teilsumme)`).join(' ');
    return `<div class="food">
     <span class="itemIcon">${icon(foodGlyph(entry.name),22)}</span>
     <div class="foodText"><strong>${esc(entry.name)}</strong><span class="qty">${fmt(entry.quantity)} ${esc(entry.unit)}</span>${entry.recipe?`<span class="badge">${icon('info',12)}Rezept: ${esc(entry.recipe.name)}</span>`:''}
      <div class="muted">${esc(parts.length?parts.join(' · '):'Werte unvollständig')}</div>${entry.note?`<div class="muted">${esc(entry.note)}</div>`:''}${micros?`<details><summary>Mikronährstoffe</summary><div class="muted">${esc(micros)}</div></details>`:''}${legacy?`<div class="muted">${legacy}</div>`:''}</div>
     <div class="energy">${kcal!=null?fmt1(kcal)+' kcal':'–'}</div>
     <button class="iconBtn" aria-label="${esc(entry.name)} bearbeiten" data-edit="${esc(entry.entry_id)}">${icon('edit',17)}</button>
    </div>`;
   }).join('');
   return `<section class="meal"><h3><button class="mealToggle" aria-expanded="${open}" aria-controls="meal-${meal}" data-key="${meal}">
     ${icon(meal,20)}<span class="mealTitle">${DE[meal]}</span>
     <span class="mealCount">${items.length?items.length+(items.length===1?' Eintrag':' Einträge'):'Keine Einträge'}</span>
     ${items.length&&!open?`<span class="mealKcal">${fmt1(mealSums.energy_kcal)} kcal</span>`:''}${icon('down',17)}</button></h3>
     <div id="meal-${meal}" ${open?'':'hidden'}>${stats}${rows}
     <button class="link" data-add="${meal}">${icon('plus',16)}Zum ${meal==='snack'?'Snack':DE[meal]} hinzufügen</button></div></section>`;
  }).join('');
  this.root.innerHTML=`<div class="row diary-title"><h2>Tagesübersicht</h2><span class="caption" title="Die Vollständigkeit des Tages ist noch nicht bestätigt.">${icon('clock',15)}${esc(statusText)}</span></div>
   <div class="overview${diaryView==='extra'?' extra':''}">
    ${diaryView==='extra'?extraDistribution:`<div class="chart">${ring(['protein','fat','carbohydrate_available'].map(k=>[ratio(k),`var(${macroVar(k)})`]),false,shouldAnimate)}<div class="center">${icon('flame',26)}<strong>${fmt1(dayTotals.energy_kcal)}</strong>kcal</div></div>
    <div id="distribution">${distribution}</div>`}
   </div>
   <div class="segmented" role="group" aria-label="Tageswerte anzeigen">
    <button type="button" data-diary-view="macros" aria-pressed="${diaryView==='macros'}">Makros</button>
    <button type="button" data-diary-view="extra" aria-pressed="${diaryView==='extra'}">Zusatzwerte</button>
   </div>
   ${diaryView==='extra'?'<p class="muted small extra-note">Balken absolut · Linie = persönliches Ziel, Band = Zielbereich · ohne Ziel: Orientierungswert (DGE/WHO)</p>':`<button class="note" id="info">${icon('info',15)}Ring: Energieanteile der Makros · Balken absolut · Linie = Zielwert, Band = Zielbereich</button>`}
   <section class="section">
    <div class="head"><h2>Mahlzeiten</h2><button class="primary" id="add" aria-label="Lebensmittel hinzufügen">${icon('plus',16)}<span>Lebensmittel</span> hinzufügen</button></div>
    <div id="meals">${meals}</div>
    <p class="muted hint">Die Ringe zeigen den Anteil der Mahlzeit an den Tageswerten.<br>KH = verfügbare Kohlenhydrate</p>
   </section>
  `;
  this._diaryEntries=new Map(list.entries.map(e=>[e.entry_id,e]));
  this.root.querySelector('#add').onclick=()=>{this.targetMeal=null;this.view='search';this.guard(()=>this.load());};
  const infoBtn=this.root.querySelector('#info');if(infoBtn)infoBtn.onclick=()=>this.explainDay(dayTotals,macroEnergy,macroTotal);
  this.root.querySelectorAll('[data-diary-view]').forEach(b=>b.onclick=()=>{this._diaryView=b.dataset.diaryView;try{globalThis.localStorage?.setItem('hanutrition.diaryView',this._diaryView)}catch(e){}this.renderDiary();});
  this.root.querySelectorAll('.mealToggle').forEach(btn=>btn.onclick=()=>{const key=btn.dataset.key;if(this.expanded.set.has(key))this.expanded.set.delete(key);else this.expanded.set.add(key);this.renderDiary();this.root.querySelector('[data-key="'+key+'"]')?.focus({preventScroll:true});});
  this.root.querySelectorAll('[data-add]').forEach(btn=>btn.onclick=()=>{this.targetMeal=btn.dataset.add;this.view='search';this.guard(()=>this.load());});
  this.root.querySelectorAll('[data-edit]').forEach(btn=>btn.onclick=()=>{const entry=this._diaryEntries.get(btn.dataset.edit);if(entry)this.guard(()=>this.editEntry(entry));});
  const closeTips=()=>this.root.querySelectorAll('.goalTip').forEach(t=>t.hidden=true);
  this.root.querySelectorAll('.nutrient[data-tip]').forEach(el=>{
   const tip=el.querySelector('.goalTip');
   const toggle=()=>{const wasHidden=tip.hidden;closeTips();tip.hidden=!wasHidden;el.setAttribute('aria-expanded',String(wasHidden));};
   el.addEventListener('click',e=>{e.stopPropagation();toggle();});
   el.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle();}});
  });
  this.root.onclick=e=>{if(!e.target.closest('.nutrient[data-tip]'))closeTips();};
  if(shouldAnimate)this.animateOverview();
 }
 animateOverview(){
  const reduce=globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const bars=[...this.root.querySelectorAll('.overview .track i')];
  const arcs=[...this.root.querySelectorAll('.chart circle[data-dash]')];
  const apply=()=>{bars.forEach(el=>el.style.width=el.dataset.w+'%');arcs.forEach((el,i)=>{const target=parseFloat(el.dataset.dash),c=parseFloat(el.dataset.c);if(reduce){el.setAttribute('stroke-dasharray',`${target} ${c}`);return}const t0=performance.now()+i*120,dur=750;const step=(now)=>{const pr=Math.min(1,Math.max(0,(now-t0)/dur));el.setAttribute('stroke-dasharray',`${target*(1-Math.pow(1-pr,3))} ${c}`);if(pr<1)requestAnimationFrame(step)};requestAnimationFrame(step)});};
  if(reduce){apply();return}
  requestAnimationFrame(()=>requestAnimationFrame(apply));
 }
 explainDay(dayTotals,macroEnergy,macroTotal){
  const dialog=document.createElement('dialog');
  dialog.innerHTML=`<div class="row" style="justify-content:space-between"><h2 id="modalTitle">Energie &amp; Makros</h2><button class="iconBtn" type="button" aria-label="Schließen" id="close">${icon('close')}</button></div>
   <p>In der Mitte steht die Summe der erfassten Lebensmittel mit <b>${fmt1(dayTotals.energy_kcal)} kcal</b>. Der Ring zeigt die Verteilung der rechnerischen Makro-Energie.</p>
   ${['protein','fat','carbohydrate_available'].map(k=>`<p class="row"><span>${DE[k]} · ${k==='fat'?9:4} kcal/g</span><strong>${fmt1(macroEnergy[k])} kcal</strong></p>`).join('')}
   <p class="row section"><b>Makro-Energie</b><strong>${fmt1(macroTotal)} kcal</strong></p>
   <p class="muted">Die Summe kann etwa durch Rundung oder weitere Energieträger von den erfassten Kalorien abweichen. Die Anteile beziehen sich auf die Makro-Energie. Der Tag ist noch nicht als vollständig bestätigt.</p>`;
  const card=this.root.querySelector('.diary-card');if(card)card.append(dialog);dialog.querySelector('#close').onclick=()=>dialog.close();dialog.showModal();
 }
 ownProposalKey(){return 'hanutrition.manual-proposal.'+this.subject;}
 async discardOwnProposal(){
  const id=globalThis.sessionStorage?.getItem(this.ownProposalKey());if(!id)return;
  try{await this.api('diary/reject_delete',{proposal_id:id},true);}
  catch(e){if(!['conflict','confirmation_expired','not_found'].includes(e.code))throw e;this.message('Eigener Vorschlag bereits entschieden, geändert oder abgelaufen.');}
  globalThis.sessionStorage?.removeItem(this.ownProposalKey());
 }
 async removeEntry(entry){
  await this.discardOwnProposal();
  const proposal=await this.api('diary/delete_proposal',{entry_id:entry.entry_id,expected_version:entry.version},true);
  globalThis.sessionStorage?.setItem(this.ownProposalKey(),proposal.proposal_id);
  const dialog=document.createElement('dialog');dialog.innerHTML=`<h2>Eintrag entfernen?</h2><p>${esc(proposal.entry.name)} · ${fmt(proposal.entry.quantity)} ${esc(proposal.entry.unit)} · ${esc(proposal.entry.local_date)}</p><p>Die Historie bleibt erhalten.</p><div class="row"><button id="confirm" class="danger">Verbindlich entfernen</button><button id="cancel">Abbrechen</button></div>`;this.root.append(dialog);dialog.showModal();let settled=false,busy=false;
  const cancel=async()=>{if(settled||busy)return;busy=true;let notice='Löschvorschlag verworfen.';try{await this.api('diary/reject_delete',{proposal_id:proposal.proposal_id},true);}
   catch(e){if(!['conflict','confirmation_expired','not_found'].includes(e.code))throw e;notice='Vorschlag bereits entschieden, geändert oder abgelaufen.';}
   finally{busy=false;}
   settled=true;globalThis.sessionStorage?.removeItem(this.ownProposalKey());dialog.remove();await this.load();this.message(notice);
  };
  dialog.querySelector('#cancel').onclick=()=>this.guard(cancel);
  dialog.oncancel=e=>{e.preventDefault();this.guard(cancel);};
  dialog.onclose=()=>{if(!settled)this.guard(cancel);};
  dialog.querySelector('#confirm').onclick=()=>this.guard(async()=>{if(busy)return;busy=true;try{await this.api('diary/confirm_delete',{proposal_id:proposal.proposal_id},true);settled=true;globalThis.sessionStorage?.removeItem(this.ownProposalKey());dialog.remove();await this.load();this.message('Eintrag entfernt.');}finally{busy=false;}});
 }
 async editEntry(entry){const originalTime=entry.occurred_at?this.timeParts(entry.occurred_at).time:'';this.root.innerHTML=`<h2>Eintrag bearbeiten</h2><p>${esc(entry.name)} – gespeicherte Basiswerte bleiben erhalten</p><form><label>Menge (${esc(entry.unit)})<input name="quantity" type="number" min="0.001" step="0.001" required value="${entry.quantity}"></label>${this.mealSelect(entry.meal_type)}<label>Datum<input name="local_date" type="date" value="${esc(entry.local_date)}" required></label><label>Uhrzeit (${esc(this.zone)}; leer = ausdrücklich entfernen)<input name="time" type="time" step="1" value="${esc(originalTime)}"></label><label>Bei doppelter Winterzeit<select name="fold"><option value="">Unverändert / eindeutig</option><option value="earlier">Erstes Auftreten</option><option value="later">Zweites Auftreten</option></select></label><label>Notiz<textarea name="note" maxlength="4000">${esc(entry.note)}</textarea></label><p id="preview"></p><button class="primary">Korrektur speichern</button><button type="button" id="remove" class="danger">Entfernen</button><button type="button" id="cancel">Abbrechen</button></form>`;const form=this.root.querySelector('form');const preview=()=>{const amount=Number(form.elements.quantity.value);this.root.querySelector('#preview').textContent=this.nutrients(Object.fromEntries(metrics.map(k=>[k,{...entry.nutrients[k],value:entry.nutrients[k].basis_value==null?null:entry.nutrients[k].basis_value*amount/entry.basis}])));};form.oninput=preview;preview();form.onsubmit=e=>{e.preventDefault();this.guard(async()=>{const data=Object.fromEntries(new FormData(form));data.quantity=Number(data.quantity);data.occurred_at=data.time?this.localInstant(data.local_date,data.time,entry.occurred_at,data.fold):null;delete data.time;delete data.fold;await this.api('diary/update_entry',{entry_id:entry.entry_id,expected_version:entry.version,changes:data},true);this.date=data.local_date;await this.load();this.message('Korrektur gespeichert.');});};this.root.querySelector('#cancel').onclick=()=>this.guard(()=>this.load());this.root.querySelector('#remove').onclick=()=>this.guard(()=>this.removeEntry(entry));}
 macroParts(t){const parts=[];for(const [key,label] of [['protein','P'],['fat','F'],['carbohydrate_available','KH']]){if(t?.[key]!=null)parts.push(`${label} ${fmt1(t[key])} g`);}return parts.join(' · ')||'Werte unvollständig';}
 async recipes(){
  let archivedOnly=false;
  const data=await this.api('recipes/list',archivedOnly?{archived:true}:{});const all=data.recipes||[];
  this.root.innerHTML=`<div class="catalog">
   <div class="row catalog-head"><h2>Rezepte</h2><button id="newRecipe" class="primary">${icon('plus',16)}Neues Rezept</button></div>
   <label class="filter"><input type="checkbox" id="recipeArchivedOnly">Archivierte anzeigen</label>
   <label class="search">${icon('search',18)}<input id="recipeQuery" type="search" aria-label="Rezepte suchen" placeholder="Rezepte suchen"></label>
   <p id="recipeCount" class="muted"></p>
   <div id="recipeResults"></div>
  </div>`;
  const render=()=>{
   const q=(this.root.querySelector('#recipeQuery')?.value||'').trim().toLowerCase();
   const items=all.filter(r=>!q||r.name.toLowerCase().includes(q));
   this.root.querySelector('#recipeCount').textContent=`${items.length} ${items.length===1?'Rezept':'Rezepte'}. Bitte eindeutig auswählen.`;
   const box=this.root.querySelector('#recipeResults');box.replaceChildren();
   if(!items.length){const p=document.createElement('p');p.className='blank';p.textContent=q?'Kein passendes Rezept gefunden.':'Noch keine Rezepte. Lege dein erstes Rezept an und buche es mit einem Klick ins Tagebuch.';box.append(p);return;}
   items.forEach(r=>{
    const row=document.createElement('div');row.className='food';
    const first=r.components[0];
    row.innerHTML=`${r.image_url||first?.image_url?`<img class="thumb" src="${esc(r.image_url||first.image_url)}" alt="" loading="lazy">`:`<span class="itemIcon">${icon('recipe',22)}</span>`}
     <div class="foodText"><strong>${esc(r.name)}</strong><span class="qty">${r.servings} ${r.servings===1?'Portion':'Portionen'} · ${r.components.length} ${r.components.length===1?'Komponente':'Komponenten'}</span>
      <div class="muted">${esc(this.macroParts(r.totals_per_serving))} · pro Portion</div></div>
     <div class="energy">${r.totals_per_serving.energy_kcal!=null?fmt1(r.totals_per_serving.energy_kcal)+' kcal':'–'}</div>
     ${r.archived?'':`<button class="iconBtn" data-book aria-label="${esc(r.name)} buchen">${icon('plus',20)}</button>`}
     <button class="iconBtn" data-edit aria-label="${esc(r.name)} bearbeiten">${icon('edit',17)}</button>
     ${r.archived?'<span class="chip">Archiviert</span>':''}`;
    box.append(row);
    const bookBtn=row.querySelector('[data-book]');if(bookBtn)bookBtn.onclick=()=>this.guard(async()=>this.bookRecipe(await this.api('recipes/get',{recipe_id:r.recipe_id})));
    row.querySelector('[data-edit]').onclick=()=>this.guard(async()=>this.recipeEditor(await this.api('recipes/get',{recipe_id:r.recipe_id,archived:r.archived})));
   });
  };
  this.root.querySelector('#newRecipe').onclick=()=>this.guard(()=>this.recipeEditor(null));
  this.root.querySelector('#recipeQuery').oninput=render;
  this.root.querySelector('#recipeArchivedOnly').onchange=async e=>{archivedOnly=e.target.checked;const fresh=await this.api('recipes/list',archivedOnly?{archived:true}:{});all.splice(0,all.length,...(fresh.recipes||[]));render();};
  render();
 }
 async recipeEditor(recipe){
  const draft=(recipe?.components||[]).map(c=>({food_id:c.food_id,name:c.name,quantity:String(c.quantity),unit:c.unit,image_url:c.image_url}));
  const details={};
  for(const c of draft){try{details[c.food_id]=await this.api('foods/get',{food_id:c.food_id});}catch(e){}}
  const compTotals=()=>{const t={energy_kcal:null,protein:null,fat:null,carbohydrate_available:null};for(const c of draft){const f=details[c.food_id];const q=Number(c.quantity);if(!f||!q)continue;for(const k of metrics){const v=f.nutrients[k]?.value;if(v==null)continue;t[k]=(t[k]||0)+v*q/f.basis.quantity;}}return t;};
  const syncDraft=()=>{this.root.querySelectorAll('input[name^="q"]').forEach(inp=>{const c=draft[Number(inp.name.slice(1))];if(c)c.quantity=inp.value;});};
  const render=()=>{
   const totals=compTotals();
   this.root.innerHTML=`<h2>${recipe?'Rezept bearbeiten':'Neues Rezept'}</h2>
   <form id="recipeForm">
    <div class="grid"><label>Name<input name="name" required value="${esc(recipe?.name||'')}"></label><label>Portionen<input name="servings" type="number" min="1" max="20" step="1" value="${recipe?.servings||1}" required></label></div>
    <div class="recipeImage">${recipe?.image_url?`<img class="thumb" style="width:64px;height:64px" src="${esc(recipe.image_url)}" alt="">`:''}<label>Bild hochladen<input id="recipeImageFile" type="file" accept="image/jpeg,image/png,image/webp"></label><span class="muted">JPG, PNG oder WebP, max. 2 MB. Ohne eigenes Bild wird das Bild der ersten Komponente gezeigt.</span></div>
    <h2>Komponenten</h2>
    <div id="components">${draft.map((c,i)=>`<div class="comp" data-i="${i}">${c.image_url?`<img class="thumb" src="${esc(c.image_url)}" alt="">`:`<span class="itemIcon">${icon('recipe',18)}</span>`}<strong>${esc(c.name)}</strong><label>Menge<input name="q${i}" type="number" min="0.001" step="0.001" value="${esc(c.quantity)}"></label><span class="unit">${esc(c.unit)}</span><button type="button" class="iconBtn" data-del aria-label="Komponente entfernen">${icon('close',16)}</button></div>`).join('')||'<p class="blank">Noch keine Komponenten. Füge ein Lebensmittel hinzu.</p>'}</div>
    <div id="totalRow">${draft.length?`<div class="totalRow"><span>Gesamt</span><strong>${totals.energy_kcal!=null?fmt1(totals.energy_kcal)+' kcal':'–'}</strong><span class="muted">${esc(this.macroParts(totals))}</span></div>`:'<p class="muted">Gesamtwerte erscheinen, sobald Komponenten gewählt sind.</p>'}</div>
    <div class="componentPicker"><button type="button" class="primary" id="addComp">${icon('plus',16)}Komponente hinzufügen</button></div>
    <div id="picker" hidden></div>
    <footer class="bar"><span class="status"></span><button type="button" id="back">Abbrechen</button>${recipe?`<button type="button" id="del" class="${recipe.archived?'primary':'danger'}">${recipe.archived?'Wiederherstellen':recipe.used?'Archivieren':'Rezept löschen'}</button>`:''}<button class="primary" type="submit">Rezept speichern</button></footer>
   </form>`;
   this.root.querySelectorAll('[data-del]').forEach(b=>b.onclick=()=>{syncDraft();draft.splice(Number(b.closest('.comp').dataset.i),1);render();});
   this.root.querySelectorAll('input[name^="q"]').forEach(inp=>inp.oninput=()=>{syncDraft();const t=compTotals();const tr=this.root.querySelector('#totalRow');if(tr)tr.innerHTML=`<div class="totalRow"><span>Gesamt</span><strong>${t.energy_kcal!=null?fmt1(t.energy_kcal)+' kcal':'–'}</strong><span class="muted">${esc(this.macroParts(t))}</span></div>`;});
   this.root.querySelector('#addComp').onclick=()=>this.openPicker();
   this.root.querySelector('#back').onclick=()=>this.guard(()=>this.load());
   const del=this.root.querySelector('#del');if(del)del.onclick=()=>this.guard(async()=>{
     if(recipe.archived){await this.api('recipes/archive',{recipe_id:recipe.recipe_id,archived:false},true);this.message('Rezept wiederhergestellt.');}
     else if(recipe.used){if(!globalThis.confirm(`Rezept „${recipe.name}“ archivieren? Es wurde schon gebucht – die Tagebuch-Historie bleibt erhalten.`))return;await this.api('recipes/archive',{recipe_id:recipe.recipe_id,archived:true},true);this.message('Rezept archiviert.');}
     else{if(!globalThis.confirm(`Rezept „${recipe.name}“ löschen?`))return;await this.api('recipes/delete',{recipe_id:recipe.recipe_id},true);this.message('Rezept gelöscht.');}
     this.view='recipes';await this.load();});
   if(recipe?.archived){this.root.querySelectorAll('#recipeForm input,#recipeForm select,#recipeForm textarea').forEach(el=>el.disabled=true);this.root.querySelector('#recipeForm button[type=submit]').disabled=true;}
   this.root.querySelector('form').onsubmit=e=>{e.preventDefault();this.guard(async()=>{syncDraft();const data=Object.fromEntries(new FormData(this.root.querySelector('form')));if(!draft.length)throw Error('Mindestens eine Komponente ist nötig.');const p={name:data.name,servings:Number(data.servings),components:draft.map(c=>({food_id:c.food_id,quantity:Number(c.quantity),unit:c.unit}))};let saved=recipe;if(saved)await this.api('recipes/update',{...p,recipe_id:saved.recipe_id},true);else saved=await this.api('recipes/create',p,true);const file=this.root.querySelector('#recipeImageFile')?.files?.[0];if(file){const reader=new FileReader();const uploaded=await new Promise((res,rej)=>{reader.onload=()=>res(reader.result);reader.onerror=rej;reader.readAsDataURL(file);});const comma=String(uploaded).indexOf(',');await this.api('recipes/set_image',{recipe_id:saved.recipe_id,data_base64:String(uploaded).slice(comma+1),mime_type:file.type},true);}this.view='recipes';await this.load();this.message('Rezept gespeichert.');});};
  };
  const openPicker=()=>{const picker=this.root.querySelector('#picker');picker.hidden=false;picker.innerHTML=`<label class="search">${icon('search',18)}<input id="pickerQuery" type="search" placeholder="Lebensmittel suchen"></label><div id="pickerResults"></div>`;const run=async()=>{const data=await this.api('foods/search',{query:this.root.querySelector('#pickerQuery').value,limit:50});const box=this.root.querySelector('#pickerResults');box.replaceChildren();data.candidates.slice(0,20).forEach(item=>{const row=document.createElement('div');row.className='pickerRow';row.innerHTML=`${item.image_url?`<img class="thumb" src="${esc(item.image_url)}" alt="" loading="lazy">`:`<span class="itemIcon">${icon(foodGlyph(item.name),18)}</span>`}<div class="foodText"><strong>${esc(item.name)}</strong></div><button class="iconBtn" aria-label="${esc(item.name)} hinzufügen">${icon('plus',18)}</button>`;row.querySelector('button').onclick=()=>this.guard(async()=>{const food=await this.api('foods/get',{food_id:item.food_id});details[item.food_id]=food;draft.push({food_id:item.food_id,name:item.name,quantity:'100',unit:item.preview?.unit||food.basis.unit,image_url:item.image_url});render();});box.append(row);});};this.root.querySelector('#pickerQuery').oninput=()=>this.guard(run);this.guard(run);};
  this.openPicker=openPicker;
  render();
 }
 bookRecipe(recipe){
  const dialog=document.createElement('dialog');
  dialog.innerHTML=`<div class="row" style="justify-content:space-between"><h2>${esc(recipe.name)} buchen</h2><button class="iconBtn" type="button" aria-label="Schließen" id="close">${icon('close')}</button></div>
   <p class="muted">${recipe.components.length} ${recipe.components.length===1?'Komponente':'Komponenten'} · ${recipe.servings} ${recipe.servings===1?'Portion':'Portionen'} · pro Portion ${recipe.totals_per_serving.energy_kcal!=null?fmt1(recipe.totals_per_serving.energy_kcal)+' kcal':'–'}, ${esc(this.macroParts(recipe.totals_per_serving))}</p>
   <form id="bookForm"><div class="grid"><label>Multiplikator<input name="multiplier" type="number" min="0.001" step="0.001" value="1" required></label>${this.mealSelect(this.targetMeal||'breakfast')}<label>Datum<input name="local_date" type="date" value="${esc(this.date)}" required></label></div><label>Notiz<textarea name="note" maxlength="4000"></textarea></label><div class="row"><button class="primary" type="submit">Ins Tagebuch buchen</button><button type="button" id="cancel">Abbrechen</button></div></form>`;
  this.root.append(dialog);dialog.showModal();
  dialog.querySelector('#close').onclick=()=>dialog.close();
  dialog.querySelector('#cancel').onclick=()=>dialog.close();
  dialog.querySelector('#bookForm').onsubmit=e=>{e.preventDefault();this.guard(async()=>{const data=Object.fromEntries(new FormData(dialog.querySelector('#bookForm')));const p={recipe_id:recipe.recipe_id,local_date:data.local_date,meal_type:data.meal_type,multiplier:Number(data.multiplier)};if(data.note)p.note=data.note;await this.api('recipes/book',p,true);dialog.close();this.date=p.local_date;this.view='diary';await this.load();this.message('Rezept gebucht.');});};
 }
 async search(){
  this.root.innerHTML=`<div class="catalog">
   <div class="row catalog-head"><h2>${DE[this.view]}</h2><button id="new" class="primary">${icon('plus',16)}Neu anlegen</button></div>
   <label class="search">${icon('search',18)}<input id="query" type="search" aria-label="Lebensmittel suchen" placeholder="Lebensmittel suchen"></label>
   <div class="row catalog-filter"><label class="filter"><input type="checkbox" id="archivedOnly">Archivierte anzeigen</label><label class="filter">Ansicht<select id="filter"><option value="all">Alle verfügbaren</option><option value="favorites">Favoriten</option><option value="own">Eigene</option><option value="shared">Freigegebene</option></select></label><p id="count" class="muted"></p></div>
   <div id="results"></div>
  </div>`;
  const run=async()=>{
   const filter=this.root.querySelector('#filter').value;
   const data=await this.api('foods/search',{query:this.root.querySelector('#query').value,favorites:filter==='favorites',limit:200,archived:this.root.querySelector('#archivedOnly')?.checked||false});
   const items=data.candidates.filter(x=>filter==='own'?x.owner?.is_self:filter==='shared'?x.visibility==='shared'&&!x.owner?.is_self:true);
   this.root.querySelector('#count').textContent=`${items.length} Kandidaten${data.has_more?' – Suche weiter eingrenzen':''}. Bitte eindeutig auswählen.`;
   const results=this.root.querySelector('#results');results.replaceChildren();
   if(!items.length){const p=document.createElement('p');p.className='blank';p.textContent=this.root.querySelector('#query').value.trim()?'Kein passendes Lebensmittel gefunden.':'Keine Lebensmittel verfügbar.';results.append(p);return;}
   items.forEach((item,idx)=>{
    const row=document.createElement('div');row.className='food';
    const pv=item.preview||{};
    const parts=[];for(const [key,label] of [['protein','P'],['fat','F'],['carbohydrate_available','KH']]){if(pv[key]!=null)parts.push(`${label} ${fmt1(pv[key])} g`);}
    const macroLine=parts.length?parts.join(' · '):[item.brand,item.barcode].filter(Boolean).join(' · ');
    row.innerHTML=`${item.image_url?`<img class="thumb" src="${esc(item.image_url)}" alt="" loading="lazy">`:`<span class="itemIcon">${icon(foodGlyph(item.name),22)}</span>`}
     <div class="foodText"><strong>${esc(item.name)}</strong><span class="qty">100 ${esc(pv.unit||'g')}</span>
      <div class="muted">${esc(macroLine||'Werte unvollständig')}</div></div>
     <div class="energy">${pv.energy_kcal!=null?fmt1(pv.energy_kcal)+' kcal':'–'}</div>
     ${item.archived?'':`<button class="iconBtn" data-item="${idx}" data-meal="${esc(this.targetMeal||'')}" aria-label="${esc(item.name)} hinzufügen">${icon('plus',20)}</button>`}
     ${item.owner?.is_self?`<button class="iconBtn" data-edit aria-label="${esc(item.name)} bearbeiten">${icon('edit',17)}</button>`:''}
     ${item.archived?'<span class="chip">Archiviert</span>':''}`;
    results.append(row);
    const plusBtn=row.querySelector('[data-item]');if(plusBtn)plusBtn.onclick=()=>this.guard(async()=>this.selectFood(await this.api('foods/get',{food_id:item.food_id})));
    if(item.owner?.is_self)row.querySelector('[data-edit]').onclick=()=>this.guard(async()=>this.foodForm(await this.api('foods/get',{food_id:item.food_id,archived:item.archived})));
   });
  };
  this.root.querySelector('#query').oninput=()=>this.guard(run);this.root.querySelector('#archivedOnly').onchange=()=>this.guard(run);
  this.root.querySelector('#filter').onchange=()=>this.guard(run);
  this.root.querySelector('#new').onclick=()=>this.foodForm();
  await run();
 }
 async selectFood(food){this.root.innerHTML=`<h2>${esc(food.name)}</h2>${food.image_url?`<img class="hero" src="${esc(food.image_url)}" alt="" loading="lazy">`:''}<p>${esc(food.brand)} · Bezugsbasis ${fmt(food.basis.quantity)} ${esc(food.basis.unit)}</p><form><label>Portion<select name="portion"><option value="">Freie Menge</option>${[...food.portions,...food.personal.portions.filter(p=>p.selectable)].map(p=>`<option value="${esc(p.id)}">${esc(p.label)} (${fmt(p.quantity)} ${esc(p.unit)})</option>`).join('')}</select></label><label>Portionsmultiplikator<input name="multiplier" type="number" value="1" min="0.001" step="0.001"></label><label>Menge (${esc(food.basis.unit)})<input name="quantity" type="number" value="100" min="0.001" step="0.001" required></label>${this.mealSelect(this.targetMeal||'breakfast')}<label>Datum<input name="local_date" type="date" value="${this.date}" required></label><label>Notiz<textarea name="note" maxlength="4000"></textarea></label><article id="preview"></article><button class="primary">Ins Tagebuch buchen</button><button type="button" id="favorite">${food.personal.favorite?'Favorit entfernen':'Als Favorit'}</button><button type="button" id="back">Zurück</button></form>`;const form=this.root.querySelector('form');const amount=()=>{const p=[...food.portions,...food.personal.portions].find(x=>x.id===form.elements.portion.value);return p?Number(p.quantity)*Number(form.elements.multiplier.value):Number(form.elements.quantity.value);};const preview=()=>{const q=amount();form.elements.quantity.disabled=!!form.elements.portion.value;const core=this.nutrients(Object.fromEntries(metrics.map(k=>[k,{...food.nutrients[k],value:food.nutrients[k].status==='legacy_unverified'||food.nutrients[k].value==null?null:food.nutrients[k].value*q/food.basis.quantity}])));const extra=this.micros(Object.fromEntries(MICRO.filter(k=>food.nutrients[k]).map(k=>[k,{...food.nutrients[k],value:food.nutrients[k].status==='legacy_unverified'||food.nutrients[k].value==null?null:food.nutrients[k].value*q/food.basis.quantity}])));this.root.querySelector('#preview').innerHTML=`<p>${fmt(q)} ${food.basis.unit} · ${esc(core)}</p>${extra?`<p class="muted">${esc(extra)}</p>`:''}`;};;form.oninput=preview;preview();form.onsubmit=e=>{e.preventDefault();this.guard(async()=>{const p={food_id:food.food_id,food_revision:food.revision_id,quantity:amount(),unit:food.basis.unit,meal_type:form.elements.meal_type.value,local_date:form.elements.local_date.value,note:form.elements.note.value};if(form.elements.portion.value)Object.assign(p,{portion_id:form.elements.portion.value,multiplier:Number(form.elements.multiplier.value)});await this.api('diary/create_entry',p,true);this.date=p.local_date;this.view='diary';await this.load();this.message('Eintrag gespeichert.');});};this.root.querySelector('#back').onclick=()=>this.guard(()=>this.load());this.root.querySelector('#favorite').onclick=()=>this.guard(async()=>{await this.api('foods/preferences',{food_id:food.food_id,favorite:!food.personal.favorite},true);food.personal.favorite=!food.personal.favorite;this.message('Favorit gespeichert.');});}
 foodForm(food=null){let saved=food;const KERN=[...metrics,'carbohydrate_total'];const EXTRA=['fiber','sugars','saturated_fat','salt','sodium','alcohol'];const VITA=MICRO.slice(6);const ALL=[...KERN,...MICRO];const UNITS={energy_kcal:'kcal',protein:'g',fat:'g',carbohydrate_available:'g',carbohydrate_total:'g',fiber:'g',sugars:'g',saturated_fat:'g',salt:'g',sodium:'mg',alcohol:'g',vitamin_a:'µg',vitamin_c:'mg',vitamin_d:'µg',vitamin_e:'mg',vitamin_k:'µg',vitamin_b1:'mg',vitamin_b2:'mg',vitamin_b3:'mg',vitamin_b6:'mg',vitamin_b9:'µg',vitamin_b12:'µg',calcium:'mg',iron:'mg',magnesium:'mg',potassium:'mg',zinc:'mg',phosphorus:'mg',copper:'mg',manganese:'mg',selenium:'µg',iodine:'µg',chloride:'mg'};const nutrientInput=(k)=>`<label class="field">${DE[k]}<i class="dot ${food?.nutrients[k]?.status||'missing'}" title="${({known:'bekannt',estimated:'geschätzt',missing:'unbekannt',legacy_unverified:'ungeprüft'})[food?.nutrients[k]?.status]||'unbekannt'}"></i><input name="${k}" type="number" min="0" step="0.001" value="${esc(food?.nutrients[k]?.value)}" placeholder="unbekannt"><span class="unit">${UNITS[k]}</span></label>`;const portion=food?.portions[0];const header=food?`<article class="product">${food.image_url?`<img class="hero" src="${esc(food.image_url)}" alt="" loading="lazy">`:''}<div style="flex:1;min-width:220px"><div style="font-size:22px;font-weight:700">${esc(food.name)}</div><div class="muted">${esc(food.brand)}</div><div class="chips">${food.barcode?`<span class="chip">Barcode ${esc(food.barcode)}</span>`:''}<span class="chip">Bezugsbasis ${fmt(food.basis.quantity)} ${esc(food.basis.unit)}</span>${food.owner?.is_self?'<span class="chip">Eigenes Lebensmittel</span>':''}<span class="chip">Version ${saved.version}</span></div></div></article>`:'';this.root.innerHTML=`<h2>${food?'Lebensmittel bearbeiten':'Neues Lebensmittel'}</h2><form id="edit-form">${header}<article><h2>Stammdaten</h2><div class="grid"><label>Name<input name="name" required value="${esc(food?.name)}"></label>${['brand','category','barcode'].map(k=>`<label>${({brand:'Marke',category:'Kategorie',barcode:'Barcode'})[k]}<input name="${k}" value="${esc(food?.[k])}"></label>`).join('')}<label>Bezugsmenge<input name="basis" type="number" min="0.001" step="0.001" required value="${food?.basis.quantity||100}"></label><label>Einheit<select name="unit"><option ${food?.basis.unit==='g'?'selected':''}>g</option><option ${food?.basis.unit==='ml'?'selected':''}>ml</option></select></label></div></article><article><h2>Bild</h2><div class="recipeImage">${food?.image_url?`<img class="thumb" style="width:64px;height:64px" src="${esc(food.image_url)}" alt="">`:'' }<label>Bild hochladen<input id="foodImageFile" type="file" accept="image/jpeg,image/png,image/webp"></label><span class="muted">JPG, PNG oder WebP, max. 2 MB. Ohne neues Bild bleibt das vorhandene Bild erhalten.</span></div></article><article><h2>Kernwerte</h2><p class="muted">Pro ${fmt(food?.basis.quantity||100)} ${esc(food?.basis.unit||'g')} · leer = unbekannt, 0 = deklarierte Null.</p><div class="grid">${KERN.map(nutrientInput).join('')}</div></article><article><h2>Zusatzwerte</h2><p class="muted">Pro ${fmt(food?.basis.quantity||100)} ${esc(food?.basis.unit||'g')} · von OFF übernommen, Status „geschätzt“.</p><div class="grid">${EXTRA.map(nutrientInput).join('')}</div></article><article><h2>Vitamine &amp; Mineralien</h2><p class="muted">Pro ${fmt(food?.basis.quantity||100)} ${esc(food?.basis.unit||'g')} · nur anzeigen, was die Quelle liefert.</p><details class="micros"><summary>${VITA.length} Werte anzeigen</summary><div class="grid" style="margin-top:14px">${VITA.map(nutrientInput).join('')}</div></details></article><article><h2>Portionen</h2><p class="muted">Produktportionen kommen von OFF; persönliche Portionen legst du selbst an.</p><div class="portion"><label>Bezeichnung<input name="portion_label" value="${esc(portion?.label)}" placeholder="Becher"></label><label>Menge<input name="portion_quantity" type="number" step="0.001" min="0.001" value="${esc(portion?.quantity)}"></label><label>Einheit<select name="portion_unit"><option ${!portion||portion.unit==='g'?'selected':''}>g</option><option ${portion?.unit==='ml'?'selected':''}>ml</option></select></label></div><div class="portion" style="margin-top:14px"><label>Persönliche Bezeichnung<input name="personal_label"></label><label>Menge<input name="personal_quantity" type="number" step="0.001" min="0.001"></label><label>Persönliche Aliase (durch Komma getrennt)<input name="aliases" value="${esc(food?.personal.aliases.join(', '))}"></label></div></article><article><p>Leeres Nährwertfeld = unbekannt, 0 = deklarierte Null. Bei Basiswechsel Werte ausdrücklich neu prüfen. Beim Bearbeiten bleiben Zusatzwerte und Mikros erhalten.</p></article>${food&&food.owner?.is_self?`<article><h2>${food.archived?'Archiviert':'Archivieren'}</h2><p class="muted">${food.archived?'Dieses Lebensmittel ist archiviert und erscheint nicht mehr in der Auswahl. Die Historie bleibt erhalten.':food.used?'Dieses Lebensmittel wurde bereits im Tagebuch oder in einem Rezept verwendet. Archivieren entfernt es aus der Auswahl – die Historie bleibt erhalten.':'Dieses Lebensmittel wird aus der Auswahl entfernt. Die Historie bleibt erhalten; archivierte Lebensmittel lassen sich wiederherstellen.'}</p><div class="row">${food.archived?`<button type="button" id="restoreFood" class="primary">Wiederherstellen</button>`:`<button type="button" id="archiveFood" class="danger">Archivieren</button>`}</div></article>`:''}<footer class="bar"><span class="status">Änderungen werden erst nach Speichern übernommen.</span><button id="back" type="button">Abbrechen</button><button class="primary" type="submit">Lebensmittel speichern</button></footer></form>`;this.root.querySelector('#back').onclick=()=>this.guard(()=>this.load());
   const restoreBtn=this.root.querySelector('#restoreFood');if(restoreBtn)restoreBtn.onclick=()=>this.guard(async()=>{await this.api('foods/archive',{food_id:saved.food_id,expected_version:saved.version,archived:false},true);this.view='search';await this.load();this.message('Lebensmittel wiederhergestellt.');});
   const archiveBtn=this.root.querySelector('#archiveFood');if(archiveBtn)archiveBtn.onclick=()=>this.guard(async()=>{if(!globalThis.confirm(`Lebensmittel „${food.name}“ archivieren?`))return;await this.api('foods/archive',{food_id:saved.food_id,expected_version:saved.version,archived:true},true);this.view='search';await this.load();this.message('Lebensmittel archiviert.');});
   const form=this.root.querySelector('form');form.onsubmit=e=>{e.preventDefault();this.guard(async()=>{const data=Object.fromEntries(new FormData(form));const nutrients=Object.fromEntries(ALL.map(k=>{const value=data[k]===''?null:Number(data[k]);const original=food?.nutrients[k];return [k,original&&original.value===value?{...original}:{value,status:value===null?'missing':'known',definition:k,unit:UNITS[k]}];}));if(food)for(const [k,v] of Object.entries(food.nutrients))if(!ALL.includes(k))nutrients[k]=v;const p={name:data.name,nutrients,basis:Number(data.basis),unit:data.unit,metadata:{brand:data.brand||null,barcode:data.barcode||null},category:data.category||null};const remaining=(food?.portions.slice(1)||[]).map(({label,quantity,unit,conversion_source})=>({label,quantity,unit,conversion_source}));p.portions=data.portion_label&&data.portion_quantity?[{label:data.portion_label,quantity:Number(data.portion_quantity),unit:data.portion_unit,conversion_source:portion&&portion.label===data.portion_label&&Number(portion.quantity)===Number(data.portion_quantity)&&portion.unit===data.portion_unit?portion.conversion_source:'Manuell bestätigte Portion'},...remaining]:remaining;let id=saved?.food_id;if(saved){await this.api('foods/update',{...p,food_id:id,expected_version:saved.version},true);saved={...saved,version:saved.version+1};}else{[id]=await this.api('foods/create',p,true);saved={food_id:id,version:1};}const prefs={food_id:id,aliases:data.aliases.split(',').map(x=>x.trim()).filter(Boolean)};if(data.personal_label&&data.personal_quantity)prefs.portions=[...(food?.personal.portions||[]).filter(p=>p.selectable).map(({id,label,quantity,unit,conversion_source})=>({id,label,quantity,unit,conversion_source})),{label:data.personal_label,quantity:Number(data.personal_quantity),unit:data.unit,conversion_source:'Persönliche manuelle Portion'}];await this.api('foods/preferences',prefs,true);const imgFile=this.root.querySelector('#foodImageFile')?.files?.[0];if(imgFile){const reader=new FileReader();const uploaded=await new Promise((res,rej)=>{reader.onload=()=>res(reader.result);reader.onerror=rej;reader.readAsDataURL(imgFile);});const comma=String(uploaded).indexOf(',');await this.api('foods/set_image',{food_id:id,data_base64:String(uploaded).slice(comma+1),mime_type:imgFile.type},true);}this.view='search';await this.load();this.message('Lebensmittel gespeichert.');});};}
}
customElements.define('hanutrition-panel',HANutritionPanel);
