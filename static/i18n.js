import {catalog,aliases,languages} from './i18n-catalog.js';
const key='hisaab-ui-locale-v1';
let locale='en';
try{const stored=localStorage.getItem(key);if(Object.hasOwn(languages,stored))locale=stored}catch{}
export function tr(value){
  if(typeof value!=='string'||locale==='en')return value;
  const normalized=value.trim();
  const translated=catalog[locale]?.[aliases[normalized]??normalized];
  return translated===undefined?value:value.replace(normalized,()=>translated);
}
const texts=[],attrs=[];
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
  const picker=document.getElementById('uiLanguage');
  for(const [code,label] of Object.entries(languages)){const option=document.createElement('option');option.value=code;option.textContent=label;picker.append(option);}
  picker.value=locale;
  picker.addEventListener('change',()=>{if(!Object.hasOwn(languages,picker.value))return;locale=picker.value;try{localStorage.setItem(key,locale)}catch{}apply();window.dispatchEvent(new Event('hisaab-language-change'));});
  apply();
}
function apply(){
  document.documentElement.lang=locale;
  for(const [node,source] of texts)if(node.isConnected)node.nodeValue=tr(source);
  for(const [el,attr,source] of attrs)if(el.isConnected)el.setAttribute(attr,tr(source));
  const headline=document.getElementById('localizedHomeTitle');
  if(headline)headline.textContent=tr('Your shop,\nin your hands.');
  document.querySelectorAll('[data-current-language]').forEach(el=>el.textContent=languages[locale]);
}
export function selectedLanguage(){return locale}
