// Cache the public app shell only. Never cache customer, transaction, or model responses.
const CACHE='hisaab-shell-v28';
const SHELL=['/','/assets/style.css','/assets/app.js','/assets/i18n.js','/assets/i18n-catalog.js','/assets/icon.svg','/assets/icon-192.png','/assets/icon-512.png','/manifest.webmanifest','/assets/audio-worklet.js','/assets/wake.js','/assets/setup.js','/assets/credit.js','/assets/admin.js','/assets/nav.js','/assets/stock.js'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL)));self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('hisaab-shell-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method!=='GET'||u.origin!==location.origin)return;
if(e.request.mode==='navigate'){e.respondWith(fetch(e.request).catch(()=>caches.match('/')));return}
if(SHELL.includes(u.pathname)){e.respondWith(fetch(e.request).catch(()=>caches.match(e.request)));return}
});