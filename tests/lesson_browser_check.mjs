// Headless local UI check using Chromium's own protocol. No packages or game access.
import {spawn} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';

const executable=process.argv[2]||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const profile=await mkdtemp(join(tmpdir(),'sf6-lesson-ui-'));
const browser=spawn(executable,['--headless','--disable-gpu',`--user-data-dir=${profile}`,'--remote-debugging-port=0','--no-first-run','--no-default-browser-check','about:blank'],{stdio:['ignore','ignore','pipe']});
let socket;
const results=[];
try {
 const endpoint=await new Promise((resolveEndpoint,reject)=>{
  let log='';const timer=setTimeout(()=>reject(new Error('Chrome endpoint timeout')),12000);
  browser.stderr.on('data',chunk=>{log+=chunk;const match=log.match(/DevTools listening on (ws:\/\/\S+)/);if(match){clearTimeout(timer);resolveEndpoint(match[1]);}});
  browser.once('error',reject);browser.once('exit',code=>reject(new Error(`Chrome exited ${code}: ${log.slice(-1200)}`)));
 });
 socket=new WebSocket(endpoint);await new Promise((ok,no)=>{socket.addEventListener('open',ok,{once:true});socket.addEventListener('error',no,{once:true});});
 let id=0;const pending=new Map();
 socket.addEventListener('message',event=>{const message=JSON.parse(event.data);const p=pending.get(message.id);if(!p)return;pending.delete(message.id);clearTimeout(p.timer);message.error?p.reject(new Error(JSON.stringify(message.error))):p.resolve(message.result);});
 function send(method,params={},sessionId) {return new Promise((resolveCommand,reject)=>{const ident=++id;const timer=setTimeout(()=>{pending.delete(ident);reject(new Error(`CDP timed out: ${method}`));},10000);pending.set(ident,{resolve:resolveCommand,reject,timer});socket.send(JSON.stringify({id:ident,method,params,...(sessionId?{sessionId}:{})}));});}
 const {targetId}=await send('Target.createTarget',{url:'about:blank'});
 const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true});
 const cdp=(method,params={})=>send(method,params,sessionId);
 async function evaluate(expression) {const r=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.text+' '+JSON.stringify(r.exceptionDetails));return r.result.value;}
 async function wait(expression) {await evaluate(`new Promise((ok,no)=>{const end=performance.now()+3500;function check(){if(${expression})ok(true);else if(performance.now()>end)no(new Error('condition timed out'));else setTimeout(check,20);}check();})`);}
 async function check(name,expression) {assert.equal(await evaluate(expression),true,name);results.push(name);}
 async function key(type,key,code) {await cdp('Input.dispatchKeyEvent',{type,key,code});}
 await cdp('Emulation.setDeviceMetricsOverride',{width:1280,height:800,deviceScaleFactor:1,mobile:false});
 await cdp('Page.navigate',{url:pathToFileURL(resolve('prototype/lesson.html')).href});
 await wait('window.lessonPrototype');
 await check('start action stays visible on the Deck viewport',`(()=>{const r=document.querySelector('#start').getBoundingClientRect();return r.top>0&&r.bottom<=innerHeight&&r.width>0;})()`);
 await check('all training choices are visible without scrolling on the Deck viewport',`(()=>{const region=document.querySelector('.panel-form').getBoundingClientRect();return [...document.querySelectorAll('[name="topic"]')].every(e=>{const r=e.getBoundingClientRect();return r.top>=region.top&&r.bottom<=region.bottom;});})()`);
 await evaluate(`document.querySelector('#start').click();lessonPrototype.offer();`);
 await check('prompt HUD is transparent, below the health bar, and outside the control panel',`(()=>{const hud=document.querySelector('#options-hud'),s=getComputedStyle(hud),health=document.querySelector('.health').getBoundingClientRect();return !hud.hidden&&s.backgroundColor==='rgba(0, 0, 0, 0)'&&s.pointerEvents==='none'&&!document.querySelector('#control-panel').contains(hud)&&hud.getBoundingClientRect().top>health.bottom;})()`);
 await key('keyDown','ArrowDown','ArrowDown');
 await check('first direction resumes and is preserved as the starting input',`lessonPrototype.flow.phase==='active'&&lessonPrototype.flow.firstInput.keys.includes('DOWN')`);
 await key('keyUp','ArrowDown','ArrowDown');
 await key('keyDown','x','KeyX');await key('keyUp','x','KeyX');
 await wait(`lessonPrototype.flow.route&&lessonPrototype.flow.route.id==='short'`);
 await evaluate(`document.querySelector('#panel-toggle').click()`);
 await check('opening and closing the control panel does not hide the options HUD',`!document.querySelector('#control-panel').hidden&&!document.querySelector('#options-hud').hidden`);
 await check('active-episode settings action states that it applies next segment',`document.querySelector('#start').textContent==='下一段应用'`);
 await evaluate(`document.querySelector('[name="topic"][value="spacing"]').checked=false;document.querySelector('#start').click()`);
 await check('applying settings closes only the panel and preserves the ongoing route',`(()=>{const f=lessonPrototype.flow;return !f.panelOpen&&f.phase==='active'&&f.route.id==='short'&&f.actions[0]==='short'&&f.topics.includes('spacing')&&!f.pendingConfig.topics.includes('spacing')&&!document.querySelector('#options-hud').hidden;})()`);
 await evaluate(`document.querySelector('#miss-link').click()`);
 await check('missed follow-up is visible without pausing the ongoing segment',`!lessonPrototype.flow.paused&&lessonPrototype.flow.notice.kind==='miss'&&document.querySelector('#options-hud').textContent.includes('不暂停')`);
 await evaluate(`document.querySelector('#end-sequence').click()`);await wait(`lessonPrototype.flow.phase==='observing'`);
 await check('segment result never opens a pause result menu',`!lessonPrototype.flow.paused&&!lessonPrototype.flow.panelOpen&&Boolean(lessonPrototype.flow.result)`);
 await check('queued settings commit only after the whole segment ends',`lessonPrototype.flow.pendingConfig===null&&!lessonPrototype.flow.topics.includes('spacing')`);
 await evaluate(`lessonPrototype.offer();`);
 await check('new opportunity can pause only after the prior segment',`lessonPrototype.flow.phase==='prompt'`);
 await evaluate(`(()=>{const context=document.querySelector('#context');context.value='replay_watch';context.dispatchEvent(new Event('change'));lessonPrototype.offer();})()`);
 await key('keyDown','x','KeyX');await key('keyUp','x','KeyX');
 await check('watch-only replay requires actual takeover instead of pretending to grant control',`lessonPrototype.flow.phase==='needs_takeover'&&!document.querySelector('#takeover').hidden`);
 await evaluate(`document.querySelector('#takeover').click();`);
 await check('verified simulated takeover returns to an input-resumable prompt',`lessonPrototype.flow.phase==='prompt'&&lessonPrototype.flow.context==='replay_takeover'`);
 await evaluate(`(()=>{const context=document.querySelector('#context');context.value='battle';context.dispatchEvent(new Event('change'));})()`);
 await check('versus drops the whole teaching HUD',`lessonPrototype.flow.phase==='blocked'&&document.querySelector('#options-hud').hidden`);
 await evaluate(`(()=>{const c=document.querySelector('#context');c.value='training';c.dispatchEvent(new Event('change'));if(!lessonPrototype.flow.panelOpen)document.querySelector('#panel-toggle').click();document.querySelectorAll('[name="topic"]').forEach(e=>e.checked=false);document.querySelector('#start').click();})()`);
 await check('empty topic selection stays in the panel with an actionable error',`!document.querySelector('#panel-error').hidden&&!document.querySelector('#control-panel').hidden`);
 await evaluate(`(()=>{document.querySelector('[name="topic"][value="whiff"]').checked=true;document.querySelector('#start').focus();})()`);
 await key('keyDown','a','KeyA');await key('keyUp','a','KeyA');
 await check('controller-style A can activate the focused start action',`!lessonPrototype.flow.panelOpen&&lessonPrototype.flow.phase==='observing'`);
 for(const [width,height] of [[1280,800],[1920,1080],[390,844]]) {
  await cdp('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
  await check(`no horizontal overflow at ${width}x${height}`,`document.documentElement.scrollWidth<=innerWidth`);
 }
 await send('Browser.close');
 console.log(JSON.stringify({scope:'synthetic browser UX only; not a game acceptance test',passed:results.length,checks:results},null,2));
} finally {
 if(socket&&socket.readyState===WebSocket.OPEN)socket.close();
 browser.kill('SIGTERM');
 await new Promise(ok=>{if(browser.exitCode!==null)ok();else{browser.once('exit',ok);setTimeout(ok,3000);}});
 await rm(profile,{recursive:true,force:true,maxRetries:5,retryDelay:150});
}
