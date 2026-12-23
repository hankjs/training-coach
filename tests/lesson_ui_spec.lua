package.path='./reframework/autorun/?.lua;'..package.path
local UI=require('FootworkCoach/lesson_ui')
local Lesson=require('FootworkCoach/lesson')
local U=require('FootworkCoach/util')
local passed=0
local function test(name,fn)local ok,why=pcall(fn);assert(ok,name..': '..tostring(why));passed=passed+1;print('ok '..passed..' - '..name)end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function contains(text,value)assert(text:find(value,1,true),'missing '..value..' in '..text)end
local function draw(lesson,demo,details,hint)
 local f={texts={},windows={},depth=0,ends=0}
 local gui={load_font=function(_,size)eq(size,26);return 1 end,push_font=function()f.depth=f.depth+1 end,
  pop_font=function()f.depth=f.depth-1 end,get_display_size=function()return{x=1280,y=720}end,
  set_next_window_pos=function(p)f.pos=p end,set_next_window_size=function(s)f.size=s end,
  begin_window=function(name,_,flags)f.current=name;f.windows[#f.windows+1]={name=name,pos=f.pos,size=f.size,flags=flags};return true end,
  end_window=function()f.ends=f.ends+1 end,text=function(value)f.texts[#f.texts+1]={window=f.current,value=value}end,
  button=function()return false end,same_line=function()end,combo=function(_,value)return false,value end,
  collapsing_header=function(name)return details and name=='本点全部路线与来源'end}
 local model={lesson=lesson,demo=demo,config={mode=lesson.mode,side=1,topics={confirm=true}},modifier_name='View',input={status='fixture'},
  knowledge={summary=function()return'reference'end,update_text=function()return'offline'end},enqueue=function()error('render must not enqueue gameplay')end}
 if hint then
  model.config.enabled=true;model.adviser={projection=hint}
  model.snapshot={context={mode=2},frame=50,segment_key='now',battle_instance=1,paused=false}
 end
 UI.new(gui):draw(model);eq(f.depth,0);eq(f.ends,#f.windows)
 function f:text(window)local out={};for _,entry in ipairs(self.texts)do if entry.window==window then out[#out+1]=entry.value end end;return table.concat(out,'\n'),#out end
 return f
end
local function point(topic,options)return{id='fixture',topic=topic,side=1,title='确认后续',reason='实际命中；来源路线需要现场核对',options=options}end
local function lesson(p)
 local l=Lesson.new();assert(l:configure('practice',{[p.topic]=true}))
 assert(l:offer(p,{context={mode=2,network_checked=true,network_battle=false,training_verified=true},players={{},{}},paused=false,
  frame=10,segment_key='fixture',battle_instance=1}));assert(l:pause_confirmed());return l
end
local function option(id,command,steps,condition)return{id=id,title=command,command=command,steps=steps,condition=condition or'无库存条件',source='source-'..id,source_revision='rev-'..id}end
local function action(id)return{actions={[tostring(id)]=true}}end
test('spacing shows measured contact timing instead of earlier source startup',function()
 local p=point('spacing',{{command='强',startup=9,steps={{actions={['618']=true}}},
  feasibility={runtime_verified=true,window_basis='none',travel_frames=0,needed_frames=15,observed_hits={400,400},summary='原地距离已测'}}})
 local lines=UI.option_lines(p)
 contains(lines[1],'强 15F · 实测 400+400');assert(not lines[1]:find('原地距离已测'))
 p.options[1].feasibility.observed_frames={15,22}
 contains(UI.option_lines(p)[1],'强 15/22F · 实测 400+400')
 p.topic='whiff';p.options[1].feasibility.window_basis='observed_back_walk'
 contains(UI.option_lines(p)[1],'强 15/22F · 实测 400+400')
 p.topic='punish';p.options[1].feasibility.window_basis='passive_guard_control'
 p.options[1].feasibility.window_frames=17
 contains(UI.option_lines(p)[1],'强 15/22F · 实测 400+400 · 对照恢复 17F')
 p.options[1].feasibility.delayed_guard=5
 contains(table.concat(UI.option_lines(p)),'晚 5F 被防')
 p.options[1].feasibility.delayed_guard=nil
 p.options[1].feasibility.delay_test={6,'miss','guard'}
 contains(table.concat(UI.option_lines(p)),'晚 6F · 对手按后挥空 / 下后被防')
 p.options[1].feasibility.runtime_verified=false
 contains(UI.option_lines(p)[1],'原地距离已测')
end)
test('equivalent actions merge only with compatible conditions and preserve source options',function()
 local p=point('whiff',{
  option('a','LP',{action(1)},'站立；无资源要求'),option('b','5LP',{action(1)},'站立；无资源要求'),
  option('c','LP',{action(1)},'需特定库存'),option('d','LP',{action(2)},'站立；无资源要求')})
 local groups=UI.option_groups(p,{})
 eq(#groups,3);eq(groups[1].count,2);eq(#groups[1].indices,2);contains(groups[1].label,'LP / 5LP')
 eq(groups[2].count,1);eq(#p.options,4);eq(p.options[2].source,'source-b');eq(p.options[2].command,'5LP')
end)
test('thirty confirm routes display next operations and real lesson actions advance the branches',function()
 local options={}
 for i=1,30 do
  local branch=(i-1)%3;local next_branch=math.floor((i-1)/3)%2
  options[i]=option('r'..i,({'5LP','5MP','5HP'})[branch+1]..' → '..({'236LP','236MP'})[next_branch+1]..' → SA1 route'..i,
   {action(100+branch),action(200+next_branch),action(300+i)},i%2==0 and'需要库存'or'无库存条件')
 end
 local l=lesson(point('confirm',options));local groups,counts=UI.option_groups(l.point,l.progress)
 eq(#groups,3);eq(counts.total,30);for _,group in ipairs(groups)do eq(group.count,10);eq(group.condition_count,2)end
 local f=draw(l);local text,lines=f:text('SF6 Coach Options')
 contains(text,'5LP');contains(text,'5MP');contains(text,'5HP');contains(text,'条件2种');assert(lines<=10,'initial next-operation tree must fit at 26px')
 assert(l:physical(16,false,true));assert(l:resumed());l:event{kind='action',action=100}
 groups,counts=UI.option_groups(l.point,l.progress);eq(#groups,2);eq(counts.excluded,20)
 text=draw(l):text('SF6 Coach Options');contains(text,'236LP');contains(text,'236MP');assert(not text:find('· 5MP',1,true))
 eq(#l.point.options,30);eq(l.progress[1],1);eq(l.progress[2],-1);eq(options[1].command,'5LP → 236LP → SA1 route1')
end)
test('modern next-operation labels never substitute classic source notation',function()
 local a=action(1);a.source_notation='236LP';local b=action(2);b.source_notation='623HP'
 local p=point('confirm',{option('modern','下+SP → 前+SP',{a,b})})
 contains(table.concat(UI.option_lines(p,{[1]=1}),'\n'),'前+SP')
 assert(not table.concat(UI.option_lines(p,{[1]=1}),'\n'):find('623HP',1,true))
 local unknown=option('unknown','路线原文待核对',{a,b})
 contains(table.concat(UI.option_lines(point('confirm',{unknown}),{}),'\n'),'路线原文待核对')
end)
test('eight demonstration results consume summary and one recent row instead of eight route rows',function()
 local records={};local contacts={'hit','hit','block','block','block','hit_and_block','none_observed','none_observed'}
 for i=1,8 do records[i]={command='demo-'..i,contact=contacts[i],expected_route_observed=i~=8}end
 local lines=UI.demo_lines({status='completed',records=records})
 eq(#lines,2);contains(lines[1],'试演 8 项');contains(lines[1],'命中 2');contains(lines[1],'被防 3');contains(lines[1],'两者 1')
 contains(lines[2],'demo-8');contains(lines[2],'未出预期招式');assert(not table.concat(lines,'\n'):find('demo-1',1,true))
 local running=UI.demo_lines({status='restoring',records=records,option={command='current-route'}})
 eq(#running,2);contains(running[2],'恢复同点');contains(running[2],'current-route');assert(not running[2]:find('demo-8',1,true))
end)
test('eight normal choices and a completed demonstration fit the 720p HUD without record history pushing choices away',function()
 local options,records={},{}
 for i,command in ipairs({'5LP','5MP','5HP','2LP','2MP','2HP','5LK','2MK'})do
  options[i]=option('n'..i,command,{action(i)})
  records[i]={command='old-demo-'..i,contact='hit',expected_route_observed=true}
 end
 local l=lesson(point('whiff',options));l.mode='coach';l.demo_finished=true
 local f=draw(l,{status='completed',records=records});local text,lines=f:text('SF6 Coach Options')
 for _,o in ipairs(options)do contains(text,o.command)end
 contains(text,'old-demo-8');assert(not text:find('old-demo-1',1,true))
 assert(lines<=17,'26px HUD must leave vertical room at 1280x720; observed '..lines..' text rows')
end)
test('unclassified damage observations remain unknown rather than counted as no contact',function()
 local lines=UI.demo_lines({status='completed',records={{command='LP',contact='damage_unknown',expected_route_observed=true}}})
 contains(lines[1],'未见接触 0');contains(lines[1],'未核对 1');contains(lines[2],'掉血原因未核对')
end)
test('return-to-start notice disappears on real human resume while live miss notices remain',function()
 local l=lesson(point('whiff',{option('normal','5LP',{action(1)})}));l.mode='coach';l.demo_finished=true
 l.notice={kind='info',text='演示已回到起点 · 任意新操作开始自己练习'}
 local demo={status='completed',records={{command='5LP',contact='none_observed'}}}
 contains(draw(l,demo):text('SF6 Coach Options'),'演示已回到起点')
 assert(l:physical(16,false,true));assert(l:resumed());eq(l.phase,'active')
 local text=draw(l,demo):text('SF6 Coach Options')
 assert(not text:find('演示已回到起点',1,true));assert(not text:find('任意新操作开始自己练习',1,true))
 contains(text,'本段继续');contains(text,'5LP')
 l:event{kind='miss',text='后续没接上 · 本段继续，不暂停'}
 contains(draw(l,demo):text('SF6 Coach Options'),'后续没接上')
end)
test('transparent HUD stays under left healthbar and all thirty full source routes remain in panel details',function()
 local options={};for i=1,30 do options[i]=option('r'..i,'5LP → route'..i,{action(1),action(100+i)},'资源条件-'..i)end
 local l=lesson(point('confirm',options));l.panel=true
 local f=draw(l,nil,true);eq(#f.windows,2);eq(f.windows[1].pos[1],1280*.075);eq(f.windows[1].pos[2],720*.155)
 assert(U.has(f.windows[1].flags,128),'HUD must remain transparent');eq(f.windows[1].size[1],1280*.46)
 local text=f:text('SF6 Training Coach 1.0.0')
 for i=1,30 do contains(text,'route'..i);contains(text,'资源条件-'..i);contains(text,'source-r'..i);contains(text,'rev-r'..i)end
 eq(#l.point.options,30);l.panel=false;f=draw(l);eq(#f.windows,1);contains(f:text('SF6 Coach Options'),'5LP')
end)
test('completed and eliminated branches report progress without altering the matcher',function()
 local p=point('confirm',{option('a','LP',{action(1)}),option('b','MP',{action(2)})})
 local progress={[1]=1,[2]=-1};local text=table.concat(UI.option_lines(p,progress),'\n')
 contains(text,'已完成 1 条');eq(progress[2],-1);eq(#p.options,2)
end)
test('distance and animation context stay visible without asserting an uncancellable window',function()
 local p=point('whiff',{option('jab','5LP',{action(1)})})
 p.situation={distance_native=2.125,own_can_act=true,opponent_can_act=false,opponent_move='Standing HP',
  opponent_phase='recovery',remaining_animation=14}
 local text=draw(lesson(p)):text('SF6 Coach Options')
 contains(text,'间距 2.12 游戏单位');contains(text,'我方可行动');contains(text,'Standing HP')
 contains(text,'收招段');contains(text,'动画余 14F');assert(not text:find('确反窗口',1,true))
 p.situation.opponent_can_act=true;p.situation.remaining_animation=999
 text=table.concat(UI.situation_lines(p),'\n');contains(text,'可行动');assert(not text:find('999',1,true))
 p.situation.distance_native=0/0;text=table.concat(UI.situation_lines(p),'\n');contains(text,'间距未读到')
end)
test('per-option feasibility stays distinct and rejected attacks appear only in panel explanations',function()
 local a=option('a','5LP',{action(1)});a.feasibility={status='verified',summary='原地可达',
  reason='仅在本点匹配的站立收招状态成立',range_min=1,range_max=2.4,needed_frames=6,window_frames=10,slack_frames=4}
 local b=option('b','5LP',{action(1)});b.feasibility={status='conditional',summary='需先前走',travel_frames=2}
 local p=point('whiff',{a,b});p.knowledge_options={option('far','2LK',{action(9)})}
 p.knowledge_options[1].feasibility={status='unavailable',summary='当前够不到',reason='当前距离超出该状态下已测区间'}
 local groups=UI.option_groups(p,{});eq(#groups,2)
 local l=lesson(p);l.panel=true
 local f=draw(l,nil,true);local hud=f:text('SF6 Coach Options');local panel=f:text('SF6 Training Coach 1.0.0')
 contains(hud,'原地可达');contains(hud,'需先前走');contains(hud,'另有 1 项');assert(not hud:find('2LK',1,true))
 contains(panel,'2LK');contains(panel,'当前够不到');contains(panel:gsub('\n',''),'不参与动作匹配与演示')
 contains(panel,'输入 / 移动 / 发生共 6F');contains(panel,'窗口 10F');contains(panel,'余量 4F')
 eq(#l.point.options,2);eq(#l.point.knowledge_options,1)
end)
test('conditional live reach has no stale frame or cross-battle display',function()
 local l=Lesson.new();assert(l:configure('coach',{spacing=true}))
 local hint={frame=50,segment_key='now',battle_instance=1,label='若对方受击框不变',detail='预计相交 · 弱 5F'}
 local function visible()return draw(l,nil,nil,hint):text('SF6 Coach Options'):find('预计相交',1,true)end
 assert(visible());hint.frame=49;assert(not visible())
 hint.frame=50;hint.battle_instance=2;assert(not visible())
 hint.battle_instance=1;hint.segment_key='earlier';assert(not visible())
 hint.segment_key='now';l.panel=true;assert(not visible())
end)
test('knowledge-only prompt cannot display results from the preceding lesson',function()
 local p=point('impact',{});p.knowledge_options={option('di','DI',{action(855)})}
 local l=lesson(p);l.mode='coach';assert(l.demo_finished)
 local demo={status='completed',records={{command='stale-route',contact='hit'}}}
 local text=draw(l,demo):text('SF6 Coach Options')
 assert(not text:find('stale-route',1,true));contains(text,'待测')
end)
test('defense shows received damage separately from outgoing contact',function()
 local lines=UI.demo_lines({status='completed',records={
  {command='停步',received='hit',own_hp_losses={{amount=300}},contact='none_observed'},
  {command='后',received='block',contact='none_observed'}}})
 contains(lines[1],'停步 挨打 -300');contains(lines[1],'后 防住')
end)
print('lesson ui: '..passed..' passed')
