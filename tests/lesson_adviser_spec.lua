package.path='./reframework/autorun/?.lua;'..package.path
local Adviser=require('FootworkCoach/lesson_adviser')
local U=require('FootworkCoach/util')
local Commands=require('FootworkCoach/lesson_commands')
local Traits=require('FootworkCoach/lesson_move_traits')
local passed=0
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function row(id,notation,startup)
 return{id=id,name=id,notation=notation,notation_key=notation,group='normal',ground_normal=true,startup=startup,
  active=3,modern_status='listed',modern_routes={'2+弱'},runtime_verified=false,executable=false}
end
local function pack()
 local a,b,c=row('LP','5LP',4),row('HP','5HP',12),row('cHP','2HP',9)
 return{curriculum={schema='footwork-coach.curriculum.v1',runtime_verified=false,executable=false,order={'Ingrid','Ryu'},
  by_id={['32']='Ingrid',['1']='Ryu'},characters={
   Ingrid={character_id=32,name='Ingrid',moves={a,b,c},action_links={['600']={moves={'LP'},runtime_verified=false},['609']={moves={'HP'},runtime_verified=false},['630']={moves={'cHP'},runtime_verified=false}}},
   Ryu={character_id=1,name='Ryu',moves={U.copy(a)},action_links={['600']={moves={'LP'},runtime_verified=false}}}}}}
end
local commands={characters={['1']={actions={['17']={classic='66'},['489']={classic='DP'},['500']={classic='DI'}}}}}
local function snapshot(frame)
 local function p(i)return{character=i==1 and 32 or 1,style='classic',action_id=0,action_frame=0,action_total=30,
  state_name='STAND',x=i==1 and -1 or 1,y=0,hp=10000,hitstun=0,blockstun=0,hitstop=0,drive=60000}end
 return{context={mode=2,network_checked=true,network_battle=false,training_verified=true},frame=frame,
  segment_key='one',battle_instance=10,paused=false,players={p(1),p(2)}}
end
local function adviser(config)return Adviser.new(config or{},pack(),commands)end
test('punish separates unmeasured attack knowledge from actual defense options',function()
 local a=adviser();local s=snapshot(1);s.players[1].blockstun=2;a:update(s,1,{punish=true},true)
 s=snapshot(2);s.players[2].action_total=20;s.players[2].action_frame=14;s.players[2].state_name='ATCK'
 local p=a:update(s,1,{punish=true},true);eq(p.topic,'punish');eq(#p.options,1)
 eq(p.options[1].id,'guard');eq(#p.knowledge_options,3);eq(p.knowledge_options[1].id,'LP')
 eq(p.knowledge_options[1].plan,nil);eq(p.knowledge_options[1].feasibility.status,'unknown')
end)
test('source parry DP is never mislabeled as drive rush',function()
 local a=adviser();a:update(snapshot(1),1,{dash=true},true);local s=snapshot(2);s.players[2].action_id=489
 eq(a:update(s,1,{dash=true},true),nil)
end)
test('source forward dash can prompt only after an observed start',function()
 local a=adviser();a:update(snapshot(1),1,{dash=true},true);local s=snapshot(2);s.players[2].action_id=17
 local p=a:update(s,1,{dash=true},true);eq(p.topic,'dash');eq(p.options[1].id,'guard');eq(p.knowledge_options[1].id,'LP')
 s.frame=3;s.players[2].action_frame=1;eq(a:update(s,1,{dash=true},true),nil)
end)
test('in-episode cue is not delayed and surfaced when offering reopens',function()
 local a=adviser();a:update(snapshot(1),1,{dash=true},true);local s=snapshot(2);s.players[2].action_id=17
 eq(a:update(s,1,{dash=true},false),nil);s.frame=3;s.players[2].action_frame=1
 eq(a:update(s,1,{dash=true},true),nil)
end)
test('unknown control style cannot invent a button recipe',function()
 local a=adviser();local p=snapshot(1).players[1];p.style='unknown';eq(#a:normal_options(p,20),0)
 p.style='modern';local options=a:normal_options(p,20);eq(options[1].plan,nil);eq(options[1].command,'2+弱')
end)
test('air cue uses observed lift-off and retains conditional options',function()
 local a=adviser();a:update(snapshot(1),1,{air=true},true);local s=snapshot(2);s.players[2].y=.4
 local p=a:update(s,1,{air=true},true);eq(p.topic,'air');eq(p.options[1].id,'guard');eq(p.knowledge_options[1].id,'cHP')
end)
test('retreat alone never creates an error or a spacing cue',function()
 local a=adviser();a:update(snapshot(1),1,{spacing=true},true);local s=snapshot(2);s.players[1].x=-2
 eq(a:update(s,1,{spacing=true},true),nil)
end)
test('ambiguous source variants never become a unique live move',function()
 local p=pack();p.curriculum.characters.Ingrid.action_links['600'].moves={'LP','HP'}
 local a=Adviser.new({},p,commands);local me=snapshot(1).players[1];me.action_id=600;eq(a:row(me),nil)
 local options=a:normal_options(me,20);eq(#options,2);for _,o in ipairs(options)do assert(o.id~='LP')end
end)
test('network context clears prior observations and suppresses every cue',function()
 local a=adviser();a:update(snapshot(1),1,{dash=true},true);local s=snapshot(2);s.players[2].action_id=17;s.context.network_battle=true
 eq(a:update(s,1,{dash=true},true),nil);eq(a.previous,nil)
end)
test('guard uses observed blocking evidence rather than imaginary movement',function()
 local a=adviser();local s=snapshot(1);s.players[1].blockstun=1;a:update(s,1,{punish=true},true)
 s=snapshot(2);s.players[2].action_frame=30;local p=a:update(s,1,{punish=true},true)
 eq(p.options[1].steps[1].contact,'block_received')
end)
test('buffered attack already underway does not get interrupted by a punish prompt',function()
 local a=adviser();local s=snapshot(1);s.players[1].blockstun=1;a:update(s,1,{punish=true},true)
 s=snapshot(2);s.players[1].state_name='ATCK';s.players[1].action_id=600
 eq(a:update(s,1,{punish=true},true),nil)
end)
test('DI candidates list a counter-DI action rather than a fake backstep demonstration',function()
 local c=U.copy(commands);c.characters['32']={actions={['855']={classic='DI'},['1485']={classic='DI'}}}
 local a=Adviser.new({},pack(),c);a:update(snapshot(1),1,{impact=true},true)
 local s=snapshot(2);s.players[2].action_id=500;s.players[1].style='modern'
 local p=a:update(s,1,{impact=true},true);eq(#p.options,0);eq(p.knowledge_options[1].id,'counter_di');eq(p.knowledge_options[1].command,'DI（按游戏内绑定）')
 eq(p.knowledge_options[1].plan,nil);assert(p.knowledge_options[1].steps[1].actions['855'])
end)
test('idle opponent never supplies a punish window from idle animation length',function()
 local a=adviser();local s=snapshot(1);s.players[1].blockstun=1;a:update(s,1,{punish=true},true)
 s=snapshot(2);s.players[2].action_total=999;s.players[2].action_frame=1
 local p=a:update(s,1,{punish=true},true);eq(p.timing.opponent_can_act,true)
 for _,o in ipairs(p.options)do eq(o.startup,nil)end
end)
test('actual opponent head start is distinguished from a source baseline',function()
 local a=adviser();a:update(snapshot(1),1,{punish=true},true)
 for f=2,4 do local s=snapshot(f);s.players[1].state_name='GUARD';s.players[1].blockstun=5-f
  a:update(s,1,{punish=true},true)end
 local p=a:update(snapshot(5),1,{punish=true},true)
 eq(p.timing.observed_lead,-3);eq(p.timing.opponent_first_actionable_frame,2)
end)
test('a connected move never becomes a whiff cue when its active frames end',function()
 local a=adviser();a:update(snapshot(1),1,{whiff=true},true)
 for f=2,8 do local s=snapshot(f);s.players[2].action_id=600;s.players[2].action_frame=f-1;s.players[2].state_name='ATCK'
  if f>=5 then s.players[1].blockstun=10-f;s.players[1].state_name='GUARD'end
  eq(a:update(s,1,{whiff=true},true),nil)end
 local s=snapshot(9);s.players[2].action_id=600;s.players[2].action_frame=8;s.players[2].state_name='ATCK'
 eq(a:update(s,1,{whiff=true},true),nil)
end)
local function boxes(left,right,strike)
 return{complete=true,strike=strike and{{left=left,right=right,bottom=0,top=1}}or{},
  hurt=not strike and{{left=left,right=right,bottom=0,top=1}}or{}}
end
local function whiff_series(a,bad_frame,unknown_objects)
 local cue
 for f=1,7 do local s=snapshot(f);s.players[2].action_id=600;s.players[2].action_frame=f;s.players[2].state_name='ATCK'
  s.players[2].boxes=boxes(1,2,true);s.players[1].boxes=boxes(-1,0,false)
  if f==bad_frame then s.players[1].boxes=boxes(1,2,false)end
  s.objects=unknown_objects and{known=false}or{known=true,count=0}
  cue=a:update(s,1,{whiff=true},true)or cue
 end
 return cue
end
test('whole observed active interval can report geometric separation without promising a hit',function()
 local p=whiff_series(adviser());eq(p.topic,'whiff');eq(p.geometry.active_samples,3);eq(p.geometry.overlap,false)
 eq(p.options[1].certainty,'movement_only');eq(p.knowledge_options[1].certainty,'conditional_reference')
end)
test('one overlapping active frame prevents a complete-separation claim',function()
 local p=whiff_series(adviser(),5);eq(p.topic,'whiff');eq(p.geometry,nil)
end)
test('unknown projectile state prevents a full gap claim',function()
 local p=whiff_series(adviser(),nil,true);eq(p.geometry,nil)
end)
test('retreat that exits observed attack boxes can teach stopping without a saved range',function()
 local a=adviser();local s=snapshot(1);s.players[2].state_name='ATCK';s.players[2].action_id=600
 s.players[2].boxes=boxes(-1,0,true);s.players[1].boxes=boxes(-1,0,false);a:update(s,1,{spacing=true},true)
 s=snapshot(2);s.players[2].state_name='ATCK';s.players[2].action_id=600;s.players[2].action_frame=1
 s.players[1].x=-2;s.players[2].boxes=boxes(-1,0,true);s.players[1].boxes=boxes(-2,-1.5,false)
 local p=a:update(s,1,{spacing=true},true);eq(p.topic,'spacing');eq(p.geometry.horizontal_gap,.5);eq(p.options[1].id,'stop')
end)
test('raw and cancel drive rush source actions are distinct from parry',function()
 for _,command in ipairs({'RAW DR','DRC'})do
  local c=U.copy(commands);c.characters['1'].actions['739']={classic=command}
  local a=Adviser.new({},pack(),c);a:update(snapshot(1),1,{dash=true},true)
  local s=snapshot(2);s.players[2].action_id=739;eq(a:update(s,1,{dash=true},true).topic,'dash')
 end
end)
test('a loaded mechanic profile can recognize an observed action without altering source catalogs',function()
 local a=adviser():set_profiles({mechanic=function(_,s,side,tag)
  if tag=='raw_drive_rush'then return{actions={['909']=true},evidence_level='observed'}end end})
 a:update(snapshot(1),1,{dash=true},true);local s=snapshot(2);s.players[2].action_id=909
 eq(a:update(s,1,{dash=true},true).topic,'dash')
end)
test('confirmation paths start after the actual landed starter',function()
 local a=adviser():set_routes({options=function(_,character,style,starter)
  eq(character,32);eq(style,'classic');eq(starter,600)
  return{{id='source-combo',title='接下段',command='LK → 236MK',certainty='conditional_reference',
   steps={{actions={['612']=true}},{actions={['901']=true}}}}}end})
 a:update(snapshot(1),1,{confirm=true},true);local s=snapshot(2);s.players[1].action_id=600;s.players[2].hitstun=10
 local p=a:update(s,1,{confirm=true},true);eq(p.topic,'confirm');eq(#p.options,0);eq(#p.knowledge_options[1].steps,2);eq(p.followup,nil)
end)
test('health loss without observed hitstun cannot trigger confirmation',function()
 local a=adviser():set_routes({options=function()error('must not query routes on ambiguous damage')end})
 a:update(snapshot(1),1,{confirm=true},true);local s=snapshot(2);s.players[2].hp=9900
 eq(a:update(s,1,{confirm=true},true),nil)
end)
test('Drive positive-to-zero transition needs no guessed maximum gauge',function()
 local a=adviser();a:update(snapshot(1),1,{resource=true},true);local s=snapshot(2);s.players[1].drive=0
 local p=a:update(s,1,{resource=true},true);eq(p.topic,'resource');assert(p.title:find('归零',1,true))
 s.frame=3;eq(a:update(s,1,{resource=true},true),nil)
end)
test('a decrease in unknown Drive units cannot imply a quarter-gauge threshold',function()
 local a=adviser();a:update(snapshot(1),1,{resource=true},true);local s=snapshot(2);s.players[1].drive=100
 eq(a:update(s,1,{resource=true},true),nil)
end)
test('profile-bound Drive maximum supplies an actual threshold crossing',function()
 local a=adviser():set_profiles({drive_max=function()return 60000 end})
 a:update(snapshot(1),1,{resource=true},true);local s=snapshot(2);s.players[1].drive=15000
 eq(a:update(s,1,{resource=true},true).topic,'resource')
end)
test('back direction with stalled walking teaches space without inventing a stage wall',function()
 local a=adviser();local cue
 for f=1,13 do local s=snapshot(f);s.players[1].state_name='WALK';s.players[1].input_relative=8
  cue=a:update(s,1,{resource=true},true)or cue end
 eq(cue.topic,'resource');assert(cue.title:find('未拉开距离',1,true))
 local s=snapshot(14);s.players[1].state_name='WALK';s.players[1].input_relative=8
 eq(a:update(s,1,{resource=true},true),nil)
end)
test('standing without a reliable direction read cannot be labeled a stalled retreat',function()
 local a=adviser();for f=1,20 do eq(a:update(snapshot(f),1,{resource=true},true),nil)end
end)
test('optional profile read failures preserve live source detection',function()
 local a=adviser():set_profiles({mechanic=function()error('invalid profile data')end})
 a:update(snapshot(1),1,{dash=true},true);local s=snapshot(2);s.players[2].action_id=17
 eq(a:update(s,1,{dash=true},true).topic,'dash')
end)
test('ambiguous simultaneous hit and block evidence never opens confirmation routes',function()
 local a=adviser():set_routes({options=function()error('ambiguous contact must not query confirmation')end})
 a:update(snapshot(1),1,{confirm=true},true);local s=snapshot(2);s.players[2].hitstun=10;s.players[2].blockstun=10
 eq(a:update(s,1,{confirm=true},true),nil)
end)
test('a measured stage-bound corner profile triggers only when crossing its boundary',function()
 local a=adviser():set_profiles({corner=function()return{left=-3,right=3,threshold=.5,verified=true}end})
 local s=snapshot(1);s.players[1].x=-2.4;a:update(s,1,{resource=true},true)
 s=snapshot(2);s.players[1].x=-2.6;local p=a:update(s,1,{resource=true},true)
 eq(p.topic,'resource');assert(p.title:find('角落',1,true))
 s.frame=3;eq(a:update(s,1,{resource=true},true),nil)
end)
test('DI and throw recipes use their own classic buttons; double taps have neutral edges',function()
 eq(Commands.classic('DI').steps[1].relative_mask,576);eq(Commands.classic('LP+LK').steps[1].relative_mask,144)
 eq(Commands.classic('DP').steps[1].relative_mask,288)
 local p=Commands.classic('66');eq(#p.steps,4);eq(p.steps[1].relative_mask,4);eq(p.steps[2].relative_mask,0)
 eq(p.steps[3].relative_mask,4);eq(Commands.classic('[4]6HP'),nil);eq(Commands.classic('DRC'),nil)
end)
local function modern_route()
 return{profile='sprt',direct_evidence=true,confidence='direct_structural',source='bcm_profile',
  raw_direction_inputs={},raw_button_mask=16,raw_button_condition=16416,raw_dc_exc_flags=2,raw_ng_key_flags=512,
  visible_direction='2',visible_button='弱'}
end
test('modern direct one-button source route preserves its engine mask instead of guessing Xbox bindings',function()
 local p=Commands.modern({modern_route()});eq(p.steps[1].relative_mask,18);eq(p.runtime_verified,false)
 local c=U.copy(commands);c.characters['32']={actions={['600']={classic='LP',motion_routes={modern_route()}}}}
 local a=Adviser.new({},pack(),c);local me=snapshot(1).players[1];me.style='modern'
 eq(a:normal_options(me,5)[1].plan.steps[1].relative_mask,18)
end)
test('assist, hold, inherited, unknown-condition and contradictory modern routes never become recipes',function()
 for _,field in ipairs({'assist_combo_evidence','charge_context_evidence','rebind_evidence','inheritance_evidence'})do
  local r=modern_route();r[field]=true;eq(Commands.modern({r}),nil)
 end
 local r=modern_route();r.raw_button_condition=999;eq(Commands.modern({r}),nil)
 r=modern_route();r.raw_direction_inputs={6};eq(Commands.modern({r}),nil)
 r=modern_route();r.visible_direction='5';r.raw_dc_exc_flags=0;eq(Commands.modern({r,modern_route()}),nil)
 r=modern_route();r.visible_direction='6';eq(Commands.modern({r}),nil)
end)
local function rich_pack()
 local p=pack();local c=p.curriculum.characters.Ingrid
 local function special(id,notation,notes,kind,startup)
  local r=row(id,notation,startup or 8);r.ground_normal=false;r.move_type=kind or'special';r.notes=notes
  r.name=id;r.modern='来源现代输入';r.modern_routes={};c.moves[#c.moves+1]=r;return r
 end
 special('LK Sun Rise','236LK',{'Invincible to airborne strikes on frames 1-14','Cannot hit cross-up (behind Ingrid)'},'special',8)
 c.action_links['944']={moves={'LK Sun Rise'},runtime_verified=false}
 special('OD Sun Rise','236KK',{'Low crush on frames 14-26 (not actually airborne)','The last fourth hit comes out on hit only (cannot be canceled)'},'special',14)
 c.action_links['949']={moves={'OD Sun Rise'},runtime_verified=false}
 special('Sun Veil','22K',{'Strike and Projectile invincible on frames 6-20',
  'Absorbing a strike results in a counter-attack that knocks down the opponent on hit (this counter can be Blocked / Perfect Parried if triggered by moves with low enough recovery)',
  'Counter-Attack properties: 12F start-up + 3F active + 21F recovery (45F total) | Strike attack | Fully invincible frames 1-14 | Armor Break | Safe on block (-3)',
  'Can absorb a 1-hit projectile regular or OD dissipates the projectile with 28F total recovery but no counter-attack','Cannot absorb multi-hit or Super projectiles'},'special',6)
 special('OD Sun Veil','22KK',{'Strike / Throw / Projectile invincible on frames 1-20',
  'Absorbing a strike or throw results in a counter-attack that knocks down the opponent on hit (but can be blocked if triggered by a safe jump with 3F leniency)',
  'Counter-Attack properties: 6F start-up + 6F active + 21F recovery (40F total) | Strike attack | Fully invincible frames 1-11 | Armor Break',
  'Can absorb multiple hits of regular or OD projectiles (dissipates the projectile with no counter-attack)'},'special',1)
 c.action_links['1102']={moves={'OD Sun Veil'},runtime_verified=false}
 special('Strange Knuckle','LPLK',{'No true throw loop'},'throw',5);c.action_links['650']={moves={'Strange Knuckle'},runtime_verified=false}
 special('Cosmic Ray','236236P',{'Fully invincible on frames 1-22','Armor Break','Projectile that targets the opponent location from anywhere on screen'},'super',20)
 c.action_links['1287']={moves={'Cosmic Ray'},runtime_verified=false}
 special('Sunburst Blow','214214K',{'Dark Ingrid only','Armor Break'},'special',27);c.action_links['1318']={moves={'Sunburst Blow'},runtime_verified=false}
 special('Crest Move','214HP (1 stock)',{'Consumes 1 Sun Crest for more hits','Armor Break'},'special',18)
 c.action_links['920']={moves={'Crest Move'},runtime_verified=false}
 local ryu=p.curriculum.characters.Ryu;local shot=row('Hadoken','236LP',14);shot.move_type='special';shot.ground_normal=false
 shot.notes={'Sends a horizontal 1-hit projectile'};ryu.moves[#ryu.moves+1]=shot;ryu.action_links['900']={moves={'Hadoken'},runtime_verified=false}
 local commands_copy=U.copy(commands);commands_copy.characters['32']={actions={['1101']={classic='22+K'},['855']={classic='DI'}}}
 return p,commands_copy
end
local function rich_adviser()
 local p,c=rich_pack();return Adviser.new({},p,c)
end
local function find(options,id)for _,o in ipairs(options)do if o.id==id then return o end end end
test('Ingrid air response includes source Sun Rise and counter conditions rather than treating every OD as invincible',function()
 local a=rich_adviser();a:update(snapshot(1),1,{air=true},true);local s=snapshot(2);s.players[2].y=.4
 local p=a:update(s,1,{air=true},true);local rise=find(p.knowledge_options,'LK Sun Rise');assert(rise);eq(rise.plan,nil)
 eq(rise.source_traits.invulnerability_window.first,1);assert(rise.condition:find('Cannot hit cross-up',1,true))
 eq(find(p.knowledge_options,'OD Sun Rise'),nil)
 local veil=find(p.knowledge_options,'Sun Veil');eq(veil.source_traits.invulnerability_window.first,6)
 eq(veil.plan,nil);eq(veil.feasibility.status,'unknown')
end)
test('unknown OD availability stays a visible knowledge condition; confirmed burnout removes the option',function()
 local a=rich_adviser();local me=snapshot(1).players[1]
 local o=find(a:trait_options(me,'air'),'OD Sun Veil');assert(o.availability_unknown);eq(o.plan,nil)
 me.burnout=true;eq(find(a:trait_options(me,'air'),'OD Sun Veil'),nil)
 me.burnout=false;o=find(a:trait_options(me,'air'),'OD Sun Veil');assert(o.plan);eq(o.source_traits.invulnerability_window.first,1)
 me.drive=0;eq(find(a:trait_options(me,'air'),'OD Sun Veil'),nil)
end)
test('DI options also explain close throw and source armor-breaking counters',function()
 local a=rich_adviser();a:update(snapshot(1),1,{impact=true},true);local s=snapshot(2);s.players[2].action_id=500
 local p=a:update(s,1,{impact=true},true);assert(find(p.knowledge_options,'counter_di'));assert(find(p.knowledge_options,'Strange Knuckle'))
 local veil=find(p.knowledge_options,'Sun Veil');assert(veil.source_traits.armor_break);eq(veil.plan,nil)
 eq(find(p.knowledge_options,'Cosmic Ray').plan,nil)
end)
test('part-body invincibility and negative anti-air examples do not become full response properties',function()
 local t=Traits.analyze({id='hand',move_type='special',notation='236LP',notes={
  'No hurtbox extension at all on frame 17 when initially throwing the fireball, and then slight projectile invincible hurtbox extension on her hand on frames 18-44',
  'Large gap between active frames can cause anti-air SA1 to whiff entirely on high airborne opponents'}})
 eq(t.projectile_invulnerable,nil);eq(t.air_option,nil)
 t=Traits.analyze({id='leg',move_type='normal',notation='2MK',notes={'Projectile invincible on lower body (legs) on frames 8-23'}})
 eq(t.projectile_invulnerable,nil)
end)
test('projectile cue requires both a matching source action and an actual object increase',function()
 local a=rich_adviser();local s=snapshot(1);s.objects={known=true,count=0};a:update(s,1,{projectile=true},true)
 s=snapshot(2);s.objects={known=true,count=1};s.players[2].action_id=900
 local p=a:update(s,1,{projectile=true},true);eq(p.topic,'projectile');assert(p.reason:find('不宣称物件归属',1,true))
 eq(p.options[1].plan.steps[1].frames,60)
 local veil=find(p.knowledge_options,'Sun Veil');assert(veil.condition:find('Cannot absorb multi-hit or Super projectiles',1,true))
 assert(find(p.knowledge_options,'OD Sun Veil').availability_unknown)
 for _,kind in ipairs({'no_source','no_increase','unknown_objects'})do
  a=rich_adviser();s=snapshot(1);s.objects={known=true,count=0};a:update(s,1,{projectile=true},true)
  s=snapshot(2);s.players[2].action_id=kind=='no_source'and 600 or 900
  s.objects={known=kind~='unknown_objects',count=kind=='no_increase'and 0 or 1}
  eq(a:update(s,1,{projectile=true},true),nil)
 end
end)
test('known stock and stance constraints exclude inapplicable source moves; unknowns cannot auto-execute',function()
 local a=rich_adviser();local me=snapshot(1).players[1]
 local dark=find(a:trait_options(me,'impact'),'Sunburst Blow');assert(dark.availability_unknown);eq(dark.plan,nil)
 me.stance='normal';eq(find(a:trait_options(me,'impact'),'Sunburst Blow'),nil)
 me.stocks=0;eq(find(a:trait_options(me,'impact'),'Crest Move'),nil)
 me.stocks=1;local crest=find(a:trait_options(me,'impact'),'Crest Move');eq(crest.availability_unknown,nil)
end)
test('super availability is bound to the specific source move and not inferred from a generic meter flag',function()
 local a=rich_adviser();local me=snapshot(1).players[1];me.can_use_super=true
 local super=find(a:trait_options(me,'impact'),'Cosmic Ray');eq(super.plan,nil);assert(super.availability_unknown)
 me.available_actions={['Cosmic Ray']=true};super=find(a:trait_options(me,'impact'),'Cosmic Ray');assert(super.plan)
 local t=Traits.analyze({id='Octopus',notation='4268KK',name='Sun Octopus',move_type='super',notes={'Dark Ingrid only'}})
 eq(t.requires.od,nil)
end)
test('three-button special inputs are not mistaken for OD and repeated down gets a release edge',function()
 local t=Traits.analyze({id='Vanishing',notation='6KKK',name='Vanishing Sun (forward)',move_type='special',notes={'Fully invincible on frames 13-27'}})
 eq(t.requires.od,nil);eq(Commands.classic('6KKK').steps[1].relative_mask,900)
 local p=Commands.classic('22K');eq(p.representative_button,'LK');eq(#p.steps,4)
 eq(p.steps[1].relative_mask,2);eq(p.steps[2].relative_mask,0);eq(p.steps[3].relative_mask,130)
end)
test('unmapped source throw remains knowledge only and cannot match an arbitrary action or hit',function()
 local p,c=rich_pack();p.curriculum.characters.Ingrid.action_links['650']=nil
 local a=Adviser.new({},p,c);local option=find(a:trait_options(snapshot(1).players[1],'impact'),'Strange Knuckle')
 eq(option.knowledge_only,true);eq(option.plan,nil);assert(option.condition:find('不演示、不评分',1,true))
 local lesson=require('FootworkCoach/lesson').new();lesson:configure('practice',{impact=true})
 assert(lesson:offer({id='source-throw',side=1,topic='impact',options={},knowledge_options={option}},snapshot(1)))
 lesson:pause_confirmed(0);assert(lesson:physical(16,false,true));assert(lesson:resumed())
 lesson:event({kind='action',action=650});lesson:event({kind='contact',contact='hit'})
 eq(lesson.route,nil);eq(#lesson.matches,0);assert(lesson:finish());eq(#lesson.result.complete,0)
end)
test('source-described charge moves never become uncharged tap demonstrations',function()
 local p,c=rich_pack();local guile=p.curriculum.characters.Ingrid
 local r=row('Somersault','28LK',5);r.move_type='special';r.ground_normal=false
 r.notes={'Invincible to airborne strikes on frames 1-9','Takes 45 frames to charge (holds charge for 12F after leaving charge)'}
 guile.moves[#guile.moves+1]=r;guile.action_links['1000']={moves={'Somersault'},runtime_verified=false}
 local a=Adviser.new({},p,c);local me=snapshot(1).players[1]
 local o=find(a:trait_options(me,'air'),'Somersault');eq(o.source_traits.requires.charge.frames,45);eq(o.plan,nil)
 assert(o.availability_unknown:find('蓄力',1,true));me.charge_ready={Somersault=true};assert(find(a:trait_options(me,'air'),'Somersault').plan)
end)
test('explicit overhead and low projectile sources select different guard knowledge and input directions',function()
 for _,kind in ipairs({'Overhead','Low hitting'})do
  local p,c=rich_pack();p.curriculum.characters.Ryu.moves[2].notes={'1-hit '..kind..' projectile'}
  local a=Adviser.new({},p,c);local s=snapshot(1);s.objects={known=true,count=0};a:update(s,1,{projectile=true},true)
  s=snapshot(2);s.players[2].action_id=900;s.objects={known=true,count=1}
  local cue=a:update(s,1,{projectile=true},true);local guard=find(cue.options,'guard')
  eq(cue.source_projectile_traits.projectile_guard,kind=='Overhead'and'standing'or'crouching')
  eq(guard.plan.steps[1].dir,kind=='Overhead'and'back'or'down_back')
 end
end)
test('source multi-hit or Super projectiles exclude explicitly incompatible single-shot absorbers',function()
 local a=rich_adviser();local me=snapshot(1).players[1]
 for _,target in ipairs({{projectile_hits=2},{projectile_hits=5,super_projectile=true}})do
  local opts=a:trait_options(me,'projectile',target);eq(find(opts,'Sun Veil'),nil)
  assert(find(opts,'OD Sun Veil'))
 end
 local t=Traits.analyze({id='double',move_type='special',notation='46HP',notes={'Two separate 1-hit projectiles'}})
 eq(t.projectile_emitter,true)
 local feint=Traits.analyze({id='feint',move_type='special',notation='236K (hold)',notes={'Great tool for mixing up your zoning / pressure and baiting the opponent'}})
 eq(feint.projectile_emitter,nil)
end)
test('source airborne-only targets and forward-jump restrictions remain applicable conditions',function()
 local t=Traits.analyze({id='air-super',move_type='super',notation='236236K',notes={'Can only hit airborne opponents'}})
 eq(t.air_target_only,true);eq(Traits.matches(t,'air'),true)
 t=Traits.analyze({id='forward-jump',move_type='special',notation='214214P',notes={'Can only be performed during forward jump (not neutral or back jump)'}})
 eq(Traits.availability(t,{y=0}),false);eq(Traits.availability(t,{y=1,jump_direction='back'}),false)
 local available,unknown=Traits.availability(t,{y=1});eq(available,true);assert(unknown)
 available,unknown=Traits.availability(t,{y=1,jump_direction='forward'});eq(available,true);eq(unknown,nil)
end)
test('unchanged object counts never parse projectile notes on simulation frames',function()
 local a=rich_adviser();local original=Traits.analyze;local calls=0
 Traits.analyze=function(r)calls=calls+1;return original(r)end
 local ok,err=pcall(function()
  for f=1,180 do local s=snapshot(f);s.players[2].action_id=900;s.players[2].action_frame=f
   s.players[2].state_name='ATCK';s.objects={known=true,count=1,diagnostic_payload={do_not_copy=true}}
   eq(a:update(s,1,{projectile=true},true),nil)
  end
 end)
 Traits.analyze=original;assert(ok,err);eq(calls,0);eq(a.previous.objects.diagnostic_payload,nil)
 local s=snapshot(181);s.players[2].action_id=900;s.players[2].action_frame=181
 s.players[2].state_name='ATCK';s.objects={known=true,count=2}
 eq(a:update(s,1,{projectile=true},true).topic,'projectile')
end)
test('cached normal templates retain independent plans and dynamic window filters',function()
 local a=adviser();local me=snapshot(1).players[1];local first=a:normal_options(me,20)
 first[1].steps[1].actions['600']=nil;first[1].plan.steps[1].relative_mask=999
 local original=Commands.classic;local calls=0
 Commands.classic=function(n)calls=calls+1;return original(n)end
 local ok,err=pcall(function()
  local fast=a:normal_options(me,5);eq(#fast,1);eq(fast[1].steps[1].actions['600'],true)
  assert(fast[1].plan.steps[1].relative_mask~=999)
  local heavy=a:normal_options(me,20,{['5HP']=true});eq(#heavy,1);eq(heavy[1].id,'HP')
 end)
 Commands.classic=original;assert(ok,err);eq(calls,0)
end)
test('trait parsing is cached by source row without retaining replaced packs',function()
 local r={id='cached',move_type='special',notation='236LP',notes={'Invincible to airborne strikes on frames 1-8'}}
 local t=Traits.analyze(r);eq(Traits.analyze(r),t);eq(t.air_invulnerable,true)
 local weak=setmetatable({r},{__mode='v'});r=nil;collectgarbage('collect');collectgarbage('collect')
 eq(weak[1],nil);eq(t.air_invulnerable,true)
end)
test('normal option query work stays bounded when the source character grows',function()
 local function measure(extra)
  local p=pack();local c=p.curriculum.characters.Ingrid
  for i=1,extra do local r=row('unused'..i,'236LP',9);r.group='special';r.ground_normal=false
   c.moves[#c.moves+1]=r;c.action_links[tostring(2000+i)]={moves={r.id},runtime_verified=false}
  end
  local a=Adviser.new({},p,commands);local me=snapshot(1).players[1];eq(#a:normal_options(me,20),3)
  local ticks=0;if jit then jit.off();jit.flush()end
  debug.sethook(function()ticks=ticks+1 end,'',100)
  for i=1,30 do a:normal_options(me,20)end
  debug.sethook();if jit then jit.on()end;return ticks
 end
 local small,large=measure(0),measure(1200)
 assert(large<=small*1.25+10,'normal query rescanned unrelated source actions: '..small..' / '..large)
end)
test('per-frame action rows remain indexed while contact and active-frame sampling continue',function()
 local a=adviser();a.reference.recognize=function()error('allocating recognition query on simulation frame')end
 local cue=whiff_series(a);eq(cue.topic,'whiff');eq(cue.geometry.active_samples,3)
end)
test('pressure waits for the first free frame and drops interrupted moves',function()
 local function run(change)
  local a=adviser();local function tick(s)return a:update(s,1,{pressure=true},true)end
  tick(snapshot(1))
  local s=snapshot(2);local me=s.players[1]
  me.state_name='ATCK';me.action_id=609;me.hitstop=9;s.players[2].blockstun=12
  eq(tick(s),nil)
  s.frame=3;me.hitstop=0;me.action_frame=14
  if change then change(s)end
  eq(tick(s),nil)
  local p=tick(snapshot(4));eq(tick(snapshot(5)),nil);return p
 end
 local p=assert(run());eq(p.topic,'pressure');eq(#p.options,2)
 eq(run(function(s)s.players[1].hitstun=3 end),nil)
 eq(run(function(s)s.players[1].action_id=610 end),nil)
 eq(run(function(s)s.players[2].hitstun=3 end),nil)
 eq(run(function(s)s.segment_key='new'end),nil)
end)
print('lesson adviser: '..passed..' passed')
