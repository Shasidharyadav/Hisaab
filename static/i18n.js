import {catalog,aliases,languages as bundled} from './i18n-catalog.js';
const key='hisaab-ui-locale-v1',prefix='hisaab-language-pack-v1:';
const languages=Object.assign(Object.create(null),bundled),remote=Object.create(null);
const safeCode=c=>typeof c==='string'&&/^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}$/.test(c)&&c.length<=32;
const keys=Object.keys(catalog.en);
const valid=p=>p&&safeCode(p.code)&&typeof p.name==='string'&&p.name.length<=120&&typeof p.version==='string'&&/^[a-f0-9]{64}$/.test(p.version)&&p.machine_translated===true&&p.messages&&Object.keys(p.messages).length===keys.length&&keys.every(k=>Object.hasOwn(p.messages,k)&&typeof p.messages[k]==='string'&&p.messages[k].trim()&&p.messages[k].length<=1000);
const install=p=>{if(!valid(p)||Object.hasOwn(bundled,p.code))return false;remote[p.code]=p;languages[p.code]=p.name;return true};
let locale='en',picker,revision=0;
try{
 for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);if(k?.startsWith(prefix)){try{install(JSON.parse(localStorage.getItem(k)))}catch{}}}
 const stored=localStorage.getItem(key);if(Object.hasOwn(languages,stored))locale=stored;
}catch{}
const review=new Set(['Confirm & record','Discard','Review sale','Review transaction','Cash received (₹)','Credit limit (₹)','Amount (₹)','Leave blank for full cash']);
export function tr(value){
 if(typeof value!=='string'||locale==='en')return value;
 const normalized=value.trim(),source=Object.hasOwn(aliases,normalized)?aliases[normalized]:normalized;
 const messages=Object.hasOwn(catalog,locale)?catalog[locale]:remote[locale]?.messages;
 if(!messages||!Object.hasOwn(messages,source)||typeof messages[source]!=='string')return value;
 const translated=messages[source];
 const bilingual=remote[locale]&&review.has(source)?translated+' / '+source:translated;
 return value.replace(normalized,()=>bilingual);
}
async function request(path){
 const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),7000);
 try{const res=await fetch('/api/localization/'+path,{signal:ctrl.signal,credentials:'omit',cache:'no-store'});if(!res.ok)throw Error('Language pack unavailable');return await res.json()}finally{clearTimeout(timer)}
}
const texts=[],attrs=[];
function addOption(code,name,machine=false){
 if(!safeCode(code)||typeof name!=='string'||name.length>120||[...picker.options].some(o=>o.value===code))return;
 const option=document.createElement('option');option.value=code;option.textContent=name+(machine?' (Google translation)':'');picker.append(option)
}
async function discover(){
 try{const data=await request('languages');for(const entry of (Array.isArray(data.languages)?data.languages:[]).slice(0,500)){if(safeCode(entry.code)&&typeof entry.name==='string'&&!Object.hasOwn(bundled,entry.code))addOption(entry.code,entry.name,true)}}catch{}
}
async function select(code){
 const turn=++revision;
 if(!Object.hasOwn(bundled,code)&&!remote[code]){
   picker.disabled=true;
   try{const p=await request('packs/'+encodeURIComponent(code));if(turn!==revision||p.code!==code||!install(p))throw Error('Invalid language pack');try{localStorage.setItem(prefix+code,JSON.stringify(p))}catch{}}
   catch{picker.value=locale;window.alert('Language pack unavailable. Your previous language is unchanged.');return}
   finally{picker.disabled=false}
 }
 if(turn!==revision||!Object.hasOwn(languages,code))return;
 locale=code;try{localStorage.setItem(key,locale)}catch{}
 apply();window.dispatchEvent(new Event('hisaab-language-change'));
}
export function initLocalization(){
 const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
 while(walker.nextNode()){
  const n=walker.currentNode,s=n.nodeValue.trim();
  if(!s||n.parentElement.closest('script,style,svg,[data-no-i18n]'))continue;
  if(Object.hasOwn(catalog.en,s)||Object.hasOwn(aliases,s))texts.push([n,n.nodeValue]);
 }
 for(const el of document.querySelectorAll('[placeholder],[aria-label],[title]')){
  for(const attr of ['placeholder','aria-label','title']){
   const value=el.getAttribute(attr);
   if(value&&(Object.hasOwn(catalog.en,value)||Object.hasOwn(aliases,value)))attrs.push([el,attr,value]);
  }
 }
 picker=document.getElementById('uiLanguage');
 for(const [code,label] of Object.entries(languages))addOption(code,label,!!remote[code]);
 picker.value=locale;picker.addEventListener('change',()=>void select(picker.value));
 apply();void discover();
}
function apply(){
 document.documentElement.lang=locale;
 document.documentElement.dir=/^(ar|fa|he|iw|ur|ps|sd|yi|ug|dv|ckb)(-|$)/.test(locale)?'rtl':'ltr';
 for(const [node,source] of texts)if(node.isConnected)node.nodeValue=tr(source);
 for(const [el,attr,source] of attrs)if(el.isConnected)el.setAttribute(attr,tr(source));
 const headline=document.getElementById('localizedHomeTitle');
 if(headline)headline.textContent=tr('Your shop,\nin your hands.');
 document.querySelectorAll('[data-current-language]').forEach(el=>el.textContent=languages[locale]);
 const warning=document.getElementById('translationWarning');
 if(warning)warning.hidden=!remote[locale];
}
export function selectedLanguage(){return locale}
