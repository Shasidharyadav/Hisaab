import * as SecureStore from 'expo-secure-store';
const key='hisaab_session_v1';
const url=(process.env.EXPO_PUBLIC_API_URL||'').replace(/\/$/,'');
let token=null;
export function configured(){return /^https:\/\/[^/?#]+$/.test(url)}
export async function restore(){if(!configured())return false;token=await SecureStore.getItemAsync(key);return !!token}
export async function logout(){token=null;await SecureStore.deleteItemAsync(key)}
export async function api(path,body){
  if(!configured())throw new Error('Configure the authorized HTTPS backend before signing in.');
  const headers={Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'}),...(token?{Authorization:'Bearer '+token}:{})};
  const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),75000);
  try{
    const res=await fetch(url+'/api/'+path,{method:body===undefined?'GET':'POST',headers,body:body===undefined?undefined:JSON.stringify(body),signal:controller.signal,credentials:'omit'});
    const data=await res.json();
    if(res.status===401){await logout();throw new Error('Sign in required.')}
    if(!res.ok)throw new Error(typeof data.detail==='string'?data.detail:'Request could not be completed.');
    return data;
  }finally{clearTimeout(timeout)}
}
export async function login(email,password){
  const data=await api('mobile/login',{email,password});token=data.token;
  try{await SecureStore.setItemAsync(key,token,{keychainAccessible:SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY})}catch{ /* session stays in memory */ }
}
