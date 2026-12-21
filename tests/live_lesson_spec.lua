package.path='./reframework/autorun/?.lua;'..package.path
local Lesson=require('FootworkCoach/lesson')
local Observer=require('FootworkCoach/lesson_observer')
local Commands=require('FootworkCoach/lesson_commands')
local Config=require('FootworkCoach/lesson_config')
local U=require('FootworkCoach/util')
local passed=0
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function snapshot(frame)
 local function p(i)return{character=i==1 and 32 or 1,style='classic',action_id=0,action_frame=0,action_total=30,
  state_name='STAND',x=i==1 and-1 or 1,y=0,hp=10000,hitstun=0,blockstun=0,hitstop=0}end
 return{context={mode=2,network_checked=true,network_battle=false,training_verified=true},frame=frame or 1,
  segment_key='one',battle_instance=10,paused=false,objects={known=true,count=0},players={p(1),p(2)}}
end
local function point()
 return{id='cue',topic='whiff',side=1,title='fixture',options={
  {id='a',command='2MP > 236LP',steps={{actions={['627']=true}},{actions={['900']=true}}}},
  {id='b',command='2MP > 236MP',steps={{actions={['627']=true}},{actions={['901']=true}}}}}}
end
local function running()
 local l=Lesson.new();assert(l:configure('practice',{whiff=true}));l:observe(snapshot(1));assert(l:offer(point(),snapshot(1)))
 assert(l:pause_confirmed(0));assert(l:physical(2,false,true));assert(l:resumed());return l
end
test('shared starter remains ambiguous until distinct follow-up',function()
 local l=running();l:event({kind='action',action=627});eq(#l.matches,2);eq(l.route,nil)
 l:event({kind='action',action=901});eq(#l.matches,1);eq(l.route.id,'b');eq(l.progress_count,2)
end)
test('already held input and release alone do not resume',function()
 local l=Lesson.new();l:configure('practice',{whiff=true});l:offer(point(),snapshot());l:pause_confirmed(2)
 eq(l:physical(2,false,true),false);eq(l:physical(0,false,true),false);eq(l:physical(2,false,true),true)
end)
test('management chord and open panel cannot acknowledge prompt',function()
 local l=Lesson.new();l:configure('practice',{whiff=true});l:offer(point(),snapshot());l:pause_confirmed(0)
 eq(l:physical(16385,true,true),false);l:physical(0,false,true);l.panel=true;eq(l:physical(32,false,true),false)
end)
test('first down of a motion is the stored acknowledgement',function()
 local l=running();eq(l.first_input.mask,2);eq(l.first_input.control,'practice')
end)
test('episode continues for 800 frames without a wall-clock cutoff',function()
 local l=running();for i=2,801 do l:observe(snapshot(i),{neutral=false,sequence_open=true,events={}})end
 eq(l.phase,'active');eq(#l.records,0)
end)
test('a dropped follow-up hints without pausing',function()
 local l=running();l:event({kind='miss'});eq(l.phase,'active');eq(l.missed,true)
end)
test('settings changed mid-episode commit at the next boundary',function()
 local l=running();l:event({kind='action',action=627});local ok,why=l:configure('coach',{air=true})
 assert(ok);eq(why,'next_episode');eq(l.mode,'practice');eq(#l.matches,2)
 for i=2,13 do l:observe(snapshot(i),{neutral=true,sequence_open=false,events={}})end
 eq(l.mode,'coach');eq(l.topics.air,true);eq(l.result.mode,'practice');eq(#l.records,1)
end)
test('one neutral frame or an open continuation cannot finish an episode',function()
 local l=running();l:observe(snapshot(2),{neutral=true,sequence_open=false});eq(l.phase,'settling')
 for i=3,30 do l:observe(snapshot(i),{neutral=true,sequence_open=true})end
 eq(#l.records,0);eq(l.phase,'active')
end)
test('new cues during a combo are discarded rather than queued',function()
 local l=running();local p=point();p.id='later';eq(l:offer(p,snapshot(2)),false);eq(l.seen.later,nil)
end)
test('frame gaps cancel grading rather than invent continuation',function()
 local l=running();l:observe(snapshot(5),{neutral=true,sequence_open=false});eq(l.phase,'observing');eq(#l.records,0)
end)
test('instance and character changes invalidate the active episode',function()
 local l=running();local s=snapshot(2);s.battle_instance=11;l:observe(s);eq(l.point,nil);eq(#l.records,0)
end)
test('network battle immediately hides historical options and records',function()
 local l=running();local s=snapshot(2);s.context.network_battle=true;l:observe(s);eq(l.phase,'blocked');eq(l:hud_visible(),false)
end)
test('unknown physical masks and oversized option tables are rejected',function()
 local l=running();eq(l:physical(-1,false,true),false);local p=point();for i=3,33 do p.options[i]={id=tostring(i),steps={{movement='stop'}}}end
 l:cancel(nil,'observing');eq(l:offer(p,snapshot(2)),false)
end)
test('malformed options and incomplete fighters are rejected without ending in a runtime exception',function()
 local l=Lesson.new();l:configure('practice',{whiff=true});local p=point();p.options[1]=42
 eq(l:offer(p,snapshot()),false);l=running();local s=snapshot(2);s.players[2]=nil
 l:observe(s);eq(l.phase,'observing');eq(l.point,nil)
end)
test('mixed hit and block evidence remains mixed',function()
 local l=running();l:event({kind='contact',contact='block'});l:event({kind='contact',contact='hit'});eq(l.contact,'hit_and_block')
end)
test('observer requires known state and all object slots accounted for',function()
 local o=Observer.new();local s=snapshot(1);eq(o:sample(s,1).neutral,true)
 s=snapshot(2);s.players[2].state_name=nil;eq(o:sample(s,1).neutral,false)
 s=snapshot(3);s.objects.known=false;eq(o:sample(s,1).neutral,false)
 s=snapshot(4);s.objects.count=1;eq(o:sample(s,1).neutral,false)
end)
test('hitstop and airborne states do not count as neutral',function()
 local s=snapshot();s.players[1].hitstop=1;eq(Observer.free(s.players[1]),false)
 s.players[1].hitstop=0;s.players[1].y=.3;eq(Observer.free(s.players[1]),false)
end)
test('observed guard belongs to the defending side',function()
 local o=Observer.new();o:sample(snapshot(1),1);local s=snapshot(2);s.players[1].blockstun=8
 local e=o:sample(s,1).events;eq(e[1].kind,'contact');eq(e[1].contact,'block_received')
end)
test('follow-up miss uses a verified simulation window and does not repeat',function()
 local o=Observer.new();local p=point();p.followup={verified=true,latest=2,starters={['627']=true},targets={['900']=true}}
 o:sample(snapshot(1),1,p);local s=snapshot(2);s.players[1].action_id=627;s.players[1].state_name='ATCK';o:sample(s,1,p)
 for i=3,4 do local q=U.copy(s);q.frame=i;q.players[1].action_frame=i-2;o:sample(q,1,p)end
 local q=U.copy(s);q.frame=5;q.players[1].action_frame=3;eq(o:sample(q,1,p).events[1].kind,'miss')
 q.frame=6;q.players[1].action_frame=4;eq(#o:sample(q,1,p).events,0)
end)
test('malformed follow-up windows do not throw or create misses',function()
 local o=Observer.new();local p=point();p.followup={verified=true,latest='guess',starters={['627']=true}}
 o:sample(snapshot(1),1,p);local s=snapshot(2);s.players[1].action_id=627;s.players[1].state_name='ATCK';assert(o:sample(s,1,p))
end)
test('missing previous opponent position cannot create movement evidence',function()
 local o=Observer.new();local s=snapshot(1);s.players[2].x=nil;o:sample(s,1)
 local evidence=o:sample(snapshot(2),1)
 for _,event in ipairs(evidence.events)do assert(event.kind~='movement')end
end)
test('non-table follow-up metadata and incomplete fighter observations stay unknown',function()
 local o=Observer.new();local p=point();p.followup=true;o:sample(snapshot(1),1,p)
 local s=snapshot(2);s.players[1].action_id=627;s.players[1].state_name='ATCK';assert(o:sample(s,1,p))
 s=snapshot(3);s.players[2]=nil;local evidence=o:sample(s,1,p);eq(evidence.neutral,false);eq(evidence.sequence_open,true)
end)
test('notation compiler never invents charge or modern assist recipes',function()
 assert(Commands.classic('236+LP'));eq(Commands.classic('[4]6LP'),nil);eq(Commands.classic('AUTO+弱'),nil)
 eq(Commands.classic('236LP').runtime_verified,false);eq(Commands.classic('2HP').steps[1].relative_mask,66)
end)
test('legacy preferences cannot silently enable or transfer unsafe calibrations',function()
 local c=Config.load({schema=1,enabled=true,p1_style='modern',ranges={fake={verified=true}}})
 eq(c.enabled,false);eq(c.p1_style,'unknown');eq(next(c.ranges),nil)
end)
test('knowledge-only prompts start human practice without inventing a demonstration or an attack match',function()
 local l=Lesson.new();l:configure('coach',{whiff=true});local p=point();p.options={}
 p.knowledge_options={{id='unmeasured',knowledge_only=true,command='5LK'}}
 assert(l:offer(p,snapshot(1)));assert(l:pause_confirmed(0));eq(l.demo_finished,true)
 assert(l:physical(2,false,true));assert(l:resumed());l:event({kind='action',action=627})
 eq(#l.matches,0);assert(l:finish());eq(#l.result.complete,0);eq(l.result.grade,'observation_only')
end)
test('a refreshed paused point retains immutable context in its observation record',function()
 local l=Lesson.new();l:configure('practice',{whiff=true});local p=point();p.frame=1
 assert(l:offer(p,snapshot(1)));local frozen=snapshot(3);frozen.paused=true
 local changed=U.copy(p);changed.situation={distance_native=2.1,opponent_phase='recovery'}
 assert(l:refresh_paused(changed,frozen));eq(l.point.offered_frame,1);eq(l.point.pause_frame,3)
 changed.situation.distance_native=100;eq(l.point.situation.distance_native,2.1)
 assert(l:pause_confirmed(0));assert(l:physical(2,false,true));assert(l:resumed());assert(l:finish())
 eq(l.records[1].situation.distance_native,2.1);eq(l.records[1].pause_frame,3);eq(l.records[1].offered_frame,1)
end)
test('knowledge and explicitly inapplicable attacks cannot bypass the primary matcher gate',function()
 for _,f in ipairs({{knowledge_only=true},{feasibility={status='unknown'}},{feasibility={status='unavailable'}}})do
  local l=Lesson.new();l:configure('practice',{whiff=true});local p=point()
  for k,v in pairs(f)do p.options[1][k]=v end
  eq(l:offer(p,snapshot(1)),false);eq(l.point,nil)
 end
end)
print('live lesson: '..passed..' passed')
