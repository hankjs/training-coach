"use strict";
const assert=require("node:assert/strict");
const {LessonFlow}=require("../prototype/lesson-flow.js");
let passed=0;
const point=(id="p1")=>({id,topic:"whiff",options:[
  {id:"short",actions:["short","finish"]},
  {id:"branch",actions:["short","other"]},
  {id:"guard",actions:["guard"]}
]});
function fresh() { const f=new LessonFlow();f.start("practice",["whiff"]);f.observe({frame:0,epoch:"a"});return f; }
function sample(f,extra={}) { f.observe({frame:f.frame+1,epoch:"a",...extra}); }
function test(name,fn) { fn();console.log(`ok ${++passed} - ${name}`); }
test("entry only needs a mode and a nonempty topic selection",()=>{
 const f=new LessonFlow();assert.equal(f.start("practice",[]),false);assert.equal(f.start("other",["whiff"]),false);
 assert.equal(f.start("coach",["whiff","whiff"]),true);assert.deepEqual(f.topics,["whiff"]);assert.equal(f.panelOpen,false);
});
test("fresh first direction both resumes and remains in forwarded input",()=>{
 const f=fresh();f.offer(point());assert.equal(f.paused,true);
 assert.deepEqual(f.input(["DOWN"]),{resume:true,forward:["DOWN"]});assert.equal(f.phase,"active");assert.equal(f.route,null);
});
test("held input and its release cannot dismiss a newly shown prompt",()=>{
 const f=fresh();f.input(["LEFT"]);f.offer(point());assert.equal(f.input(["LEFT"]).resume,false);
 assert.equal(f.input([]).resume,false);assert.equal(f.input(["LEFT"]).resume,true);
});
test("menu chords never resume and cannot leak a held tail into resume",()=>{
 const f=fresh();f.offer(point());assert.equal(f.input(["UP"],{management:true}).resume,false);
 assert.equal(f.input(["UP"]).resume,false);f.input([]);assert.equal(f.input(["X"]).resume,true);
});
test("control panel and transparent option HUD have independent visibility",()=>{
 const f=fresh();f.offer(point());assert.equal(f.hudVisible,true);f.togglePanel();assert.equal(f.hudVisible,true);
 assert.equal(f.input(["X"]).resume,false);f.input([]);f.togglePanel();assert.equal(f.hudVisible,true);
 assert.equal(f.input(["X"]).resume,true);
});
test("settings submitted during an episode preserve its mode, route evidence and prompt boundary",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);sample(f,{action:"short"});f.togglePanel();
 assert.equal(f.applySettings("coach",["punish"]),"deferred");
 assert.equal(f.panelOpen,false);assert.equal(f.mode,"practice");assert.deepEqual(f.topics,["whiff"]);
 assert.equal(f.phase,"active");assert.equal(f.point.id,"p1");assert.deepEqual(f.actions,["short"]);assert.equal(f.matched.length,2);
 assert.equal(f.offer({...point("next"),topic:"punish"}),false);
 sample(f,{action:"finish",contact:"hit"});for(let n=0;n<12;n++)sample(f,{neutral:true,sequenceOpen:false});
 assert.equal(f.result.mode,"practice");assert.equal(f.result.topic,"whiff");assert.equal(f.result.complete,true);
 assert.equal(f.mode,"coach");assert.deepEqual(f.topics,["punish"]);assert.equal(f.pendingConfig,null);
 assert.equal(f.offer(point("old-topic")),false);assert.equal(f.offer({...point("next"),topic:"punish"}),true);
});
test("changing settings during the stable ending does not reset its progress or finish early",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);for(let n=0;n<7;n++)sample(f,{neutral:true,sequenceOpen:false});
 f.togglePanel();assert.equal(f.applySettings("coach",["punish"]),"deferred");
 assert.equal(f.phase,"settling");assert.equal(f.quietFrames,7);assert.equal(f.result,null);
 for(let n=0;n<4;n++)sample(f,{neutral:true,sequenceOpen:false});assert.equal(f.mode,"practice");assert.equal(f.phase,"settling");
 sample(f,{neutral:true,sequenceOpen:false});assert.equal(f.mode,"coach");assert.equal(f.phase,"observing");assert.equal(f.paused,false);
});
test("pending settings preserve a paused opportunity and an invalid edit cannot replace them",()=>{
 const f=fresh();f.offer(point());f.togglePanel();assert.equal(f.applySettings("coach",["punish"]),"deferred");
 assert.equal(f.phase,"prompt");assert.equal(f.paused,true);assert.equal(f.point.id,"p1");assert.equal(f.mode,"practice");
 f.togglePanel();assert.equal(f.applySettings("practice",[]),false);assert.equal(f.panelOpen,true);
 assert.deepEqual(f.pendingConfig,{mode:"coach",topics:["punish"]});
 f.setContext("replay_takeover");assert.equal(f.pendingConfig,null);assert.equal(f.mode,"coach");assert.equal(f.point,null);
});
test("a physical button alone is never route or success evidence",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);assert.equal(f.route,null);assert.deepEqual(f.matched,[]);
 for(let n=0;n<12;n++)sample(f,{neutral:true,sequenceOpen:false});assert.equal(f.result.complete,false);assert.equal(f.result.grade,"observation_only");
});
test("shared starters preserve all matching branches until an actual action distinguishes them",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);sample(f,{action:"short"});assert.equal(f.matched.length,2);assert.equal(f.route,null);
 sample(f,{action:"finish",contact:"hit"});assert.equal(f.route.id,"short");
});
test("a dropped follow-up only posts feedback, with no pause or new prompt",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);sample(f,{action:"short"});sample(f,{linkMissed:true});
 assert.equal(f.phase,"active");assert.equal(f.paused,false);assert.equal(f.notice.kind,"miss");assert.equal(f.offer(point("p2")),false);
});
test("hitstop, action changes and long nonneutral sequences cannot end the episode",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);
 for(let n=0;n<800;n++)sample(f,{neutral:false,sequenceOpen:true});assert.equal(f.phase,"active");assert.equal(f.result,null);
});
test("neutral debounce resets when pressure or a follow-up returns",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);
 for(let n=0;n<11;n++)sample(f,{neutral:true,sequenceOpen:false});assert.equal(f.phase,"settling");
 sample(f,{neutral:false,sequenceOpen:true});assert.equal(f.quietFrames,0);
 for(let n=0;n<11;n++)sample(f,{neutral:true,sequenceOpen:false});assert.equal(f.phase,"settling");
 sample(f,{neutral:true,sequenceOpen:false});assert.equal(f.phase,"observing");assert.equal(f.paused,false);
});
test("neutral alone is insufficient while a confirmed sequence remains open",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);for(let n=0;n<100;n++)sample(f,{neutral:true,sequenceOpen:true});
 assert.equal(f.phase,"active");assert.equal(f.result,null);
});
test("only a fresh opportunity after the full episode can create the next pause",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);assert.equal(f.offer(point("stale")),false);
 for(let n=0;n<12;n++)sample(f,{neutral:true,sequenceOpen:false});
 assert.equal(f.offer(point()),false);assert.equal(f.point,null);assert.equal(f.offer(point("new")),true);assert.equal(f.phase,"prompt");
});
test("unselected topics cannot interrupt training",()=>{
 const f=fresh();assert.equal(f.offer({...point(),topic:"impact"}),false);assert.equal(f.phase,"observing");
});
test("unmapped actual choices remain observation-only rather than an invented error",()=>{
 const f=fresh();f.offer(point());f.input(["B"]);sample(f,{action:"unmapped",contact:"unknown"});
 for(let n=0;n<12;n++)sample(f,{neutral:true,sequenceOpen:false});assert.equal(f.result.complete,false);assert.equal(f.result.contact,"unknown");
 assert.equal(f.result.grade,"observation_only");
});
test("duplicate frames do not advance a quiet boundary and a gap cancels grading",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);sample(f,{neutral:true,sequenceOpen:false});
 f.observe({frame:f.frame,epoch:"a",neutral:true,sequenceOpen:false});assert.equal(f.quietFrames,1);
 f.observe({frame:f.frame+5,epoch:"a",neutral:true,sequenceOpen:false});assert.equal(f.phase,"observing");assert.equal(f.result,null);
 assert.match(f.notice.text,/不评分/);
});
test("a scene change invalidates the episode instead of restoring individual fields",()=>{
 const f=fresh();f.offer(point());f.input(["X"]);f.observe({frame:0,epoch:"b"});assert.equal(f.phase,"observing");assert.equal(f.point,null);
});
test("watching replay cannot pretend a new input grants player control",()=>{
 const f=fresh();f.setContext("replay_watch");f.offer(point());assert.equal(f.phase,"needs_takeover");
 assert.deepEqual(f.input(["X"]),{resume:false,forward:[]});f.setContext("replay_takeover");assert.equal(f.phase,"observing");
});
test("coach demonstration resumes on input but does not feed that input into the demonstrated fighter",()=>{
 const f=fresh();f.start("coach",["whiff"]);f.offer(point());assert.deepEqual(f.input(["X"]),{resume:true,forward:[]});
});
test("versus immediately drops all hints and prevents input forwarding",()=>{
 const f=fresh();f.offer(point());f.setContext("battle");assert.equal(f.hudVisible,false);assert.equal(f.paused,false);
 assert.deepEqual(f.input(["X"]),{resume:false,forward:[]});assert.equal(f.offer(point("p2")),false);
});
test("explicit stop cannot automatically resume or rearm",()=>{
 const f=fresh();f.offer(point());f.stop();assert.equal(f.phase,"stopped");assert.equal(f.offer(point("p2")),false);
 assert.deepEqual(f.input(["X"]),{resume:false,forward:[]});
});
test("result and opportunity histories stay bounded across repeated episodes",()=>{
 const f=fresh();for(let i=0;i<180;i++) { f.input([]);assert.equal(f.offer(point(`p${i}`)),true);f.input(["X"]);
  for(let n=0;n<12;n++)sample(f,{neutral:true,sequenceOpen:false}); }
 assert.equal(f.records.length,128);assert.equal(f.seen.size,128);
});
console.log(`lesson UX contract: ${passed} passed (synthetic prototype only, no game validation)`);
