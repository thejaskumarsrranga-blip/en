'use strict';
/* Test-only DOM harness. No browser/runtime Node dependency in deployed app. */
const {JSDOM,VirtualConsole}=require('jsdom');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs'),assert=require('node:assert/strict');
const fixture=JSON.parse(execFileSync('python',['tests/ui_fixture.py'],{encoding:'utf8',maxBuffer:5*1024*1024}));
const errors=[];const vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(e.message));
const dom=new JSDOM(fixture.html,{url:'https://energyguard.example/',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc});
const w=dom.window,d=w.document;
let requests=0;
w.fetch=async(url)=>{
 requests++;
 const q=new URL(url,w.location.origin).searchParams;
 const state=JSON.parse(JSON.stringify(fixture.state));
 state.scope=q.get('scope')||'simulation';state.selected=q.get('room')||'204';
 if(state.scope==='device'){state.rooms=[];state.series=[];state.alerts=[];state.totals=[];state.forecast=[];state.heat=[];state.history=[];state.selected='';}
 return {status:200,ok:true,json:async()=>state};
};
const pause=()=>new Promise(r=>setTimeout(r,35));
const click=s=>{const e=d.querySelector(s);assert.ok(e,s);e.click()};
const change=(s,v)=>{const e=d.querySelector(s);assert.ok(e,s);e.value=v;e.dispatchEvent(new w.Event('change',{bubbles:true}));};
(async()=>{
 try{
  w.eval(fs.readFileSync('static/js/app.js','utf8'));
  await pause();assert.ok(d.querySelector('#twin'));
  for(const page of ['rooms','live','alerts','analytics','model','simulation','devices','reports','settings','overview']){
   click(`#nav button[data-page="${page}"]`);await pause();assert.ok(d.querySelector('#view .panel'),page);
   if(page==='alerts'){
    assert.ok(d.querySelectorAll('th')[2].textContent.includes('kWh'));
    assert.ok(d.querySelector('a[href*="/api/export/alerts"]').href.includes('filter=all'));
    change('#alert-filter','high');assert.ok(d.querySelector('a[href*="/api/export/alerts"]').href.includes('filter=high'));
    assert.ok(d.querySelector('tbody td:nth-child(3)').textContent.includes('kWh'));
   }
   if(page==='live')assert.ok(d.querySelector('#view').textContent.includes('same snapshot'));
   if(page==='model')assert.ok(d.querySelector('#view').textContent.includes('Synthetic vs UCI benchmark'));
   if(page==='devices'){
    assert.ok(d.querySelector('#view').textContent.includes('1,311 hourly records'));assert.ok(d.querySelector('#view').textContent.includes('201 Created'));
    assert.ok(d.querySelector('#python-example').textContent.includes('os.environ["DEVICE_API_KEY"]'));
    assert.ok(d.querySelector('#view').textContent.includes('20,000 records'));
    assert.ok(d.querySelector('#view').textContent.includes('Partial energy only'));
    assert.ok(d.querySelector('#view').textContent.includes('30/60 min'));
    assert.ok(d.querySelector('#confirm-import').disabled);
    assert.ok(d.querySelector('#import-form select option[value="CSV01"]'));
    assert.ok(!d.querySelector('#import-form select option[value="REPLAY01"]'));
    assert.ok(d.querySelector('[data-rotate-key="REPLAY01"]'));
    assert.ok(d.querySelector('[data-revoke-key="REPLAY01"]'));
    assert.ok(d.querySelector('#batch-code').textContent.includes('event_id'));
    change('#device-form select[name="mode"]','cumulative');
    assert.equal(d.querySelector('#device-form [name="stale_after_minutes"]').value,'30');
   }
  }
  click('button[data-action="zoom-in"]');assert.ok(d.querySelector('#world').style.getPropertyValue('--zoom'));
  change('#scope','device');await pause();assert.ok(d.querySelector('#view').textContent.includes('Location registry'));
  assert.ok(d.querySelector('#source-hint').textContent.includes('Registered meters'));
  change('#scope','simulation');await pause();assert.ok(d.querySelector('#twin'));
  assert.ok(requests>=3);assert.deepEqual(errors,[]);
  console.log('PASS: 10 DOM views, expected kWh, filtered export, comparison, API docs, zoom control and source switching.');
 }finally{dom.window.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
