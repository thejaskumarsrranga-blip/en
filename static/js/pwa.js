'use strict';
(function(){
 const btn=document.getElementById('install-app');
 let deferred=null;
 const standalone=()=>matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;
 function update(){if(btn)btn.hidden=standalone();}
 update();
 if('serviceWorker' in navigator&&window.isSecureContext){
  window.addEventListener('load',()=>navigator.serviceWorker.register('/sw.js',{scope:'/'}).catch(err=>console.warn('EnergyGuard offline support unavailable',err)));
 }
 window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();deferred=e;update();});
 window.addEventListener('appinstalled',()=>{deferred=null;if(btn)btn.hidden=true;});
 if(btn)btn.addEventListener('click',async()=>{
  if(deferred){const prompt=deferred;deferred=null;try{await prompt.prompt();await prompt.userChoice;}catch(e){console.warn(e);}update();return;}
  const d=document.createElement('dialog');d.className='dialog';
  d.innerHTML='<h2>Install EnergyGuard</h2><p>On Chrome or Edge, open the browser menu and choose Install EnergyGuard or Install page as app. On iPhone or iPad, open in Safari, tap Share, then Add to Home Screen.</p><p class="form-note">Installation depends on browser support. The installed app still needs an internet connection for live readings.</p><button class="primary">Close</button>';
  document.body.append(d);d.querySelector('button').onclick=()=>d.close();d.addEventListener('close',()=>d.remove(),{once:true});d.showModal();
 });
})();
