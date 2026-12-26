'use strict';
// Cache ONLY public static files; authenticated HTML, API and POST requests
// always use the network. No private readings/credentials are persisted offline.
const CACHE='energyguard-public-v1.2.0';
const OFFLINE='/static/offline.html';
const PUBLIC=[OFFLINE,'/static/css/app.css','/static/js/app.js','/static/js/pwa.js','/static/icons/icon-192.png','/static/icons/icon-512.png','/manifest.webmanifest'];
const allowed=new Set(PUBLIC);
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(PUBLIC)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('energyguard-public-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{
 const r=e.request,u=new URL(r.url);
 if(r.method!=='GET'||u.origin!==self.location.origin)return;
 if(r.mode==='navigate'){
  e.respondWith(fetch(r).catch(()=>caches.open(CACHE).then(c=>c.match(OFFLINE))));return;
 }
 if(!allowed.has(u.pathname))return;
 e.respondWith(fetch(r).then(res=>{
   if(res.ok&&res.type==='basic'){const copy=res.clone();return caches.open(CACHE).then(c=>c.put(u.pathname,copy)).catch(()=>{}).then(()=>res);}
   return res;
 }).catch(()=>caches.open(CACHE).then(c=>c.match(u.pathname))));
});
