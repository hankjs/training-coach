package.path='./reframework/autorun/?.lua;'..package.path
local Native=require('FootworkCoach/native')
local passed=0
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function fixture(mapped)
 local f={raw=0,frame=10,paused=true,network=false,instance=10,device=1,writes=0,hooks={},storage={},hid_reads=0,mapped_reads=0,heavy_reads=0,light_reads=0}
 local pad={get_address=function()return 123 end,get_type_definition=function()return{get_method=function()return'hid'end}end}
 package.loaded['FootworkCoach/native']={new=function()return{pad_object=pad,pad=function()f.hid_reads=f.hid_reads+1;return{raw_mask=f.raw,mask=f.raw,device=f.device}end}end}
 package.loaded['FootworkCoach/lesson_input']=nil
 local Input=require('FootworkCoach/lesson_input')
 local function player(address)return{get_address=function()return address end,get_field=function(_,k)return f[k]or 0 end,set_field=function(_,k,v)f.writes=f.writes+1;f[k]=v end}end
 f.players={player(201),player(202)}
 local layer={get_address=function()return f.layer_address or 501 end}
 local digital={call=function(_,_,index,flag)
  f.mapped_reads=f.mapped_reads+1
  local raw=f.mapped_mask or 0
  local hook=f.hooks.mapped
  if hook then hook.pre({[2]=layer:get_address(),[3]=index,[4]=flag and 1 or 0});return hook.post(raw)end
  return raw
 end}
 local get_layer={call=function()return layer end}
 local device_method={call=function(_,_,index)return f.assignments and f.assignments[index]or index end}
 local api={to_int64=function(v)return v end,to_ptr=function(v)return v end,
  hook=function(method,pre,post)f.hooks[method==digital and'mapped'or method]={pre=pre,post=post}end,
  find_type_definition=function(name)
   if name=='nBattle.cPlayer'then return{get_method=function()return'input'end}end
   if name=='gBattle'then return{get_field=function()return{get_data=function()return{mcPlayer={[0]=f.players[1],[1]=f.players[2]}}end}end}end
   if mapped and name=='app.InputManager'then return{get_method=function(_,n)
    if n=='get_Battle'then return get_layer end
    if n:find('GetPlayerDeviceIndex',1,true)then return device_method end
   end}end
   if mapped and name=='app.BattleInputLayer'then return{get_method=function(_,n)
    if n=='GetDigitalInput(System.Int32,System.Boolean)'then return digital end
    if n=='GetDigitalInput(app.BattleInputLayerParam[],System.Int32,System.Boolean)'then return'array'end
    if mapped=='probes'and n=='TestDigitalInput(System.Int32)'then return'testmapped'end
   end}end
  end}
 local function context()return{mode=f.mode or 2,network_checked=true,network_battle=f.network,training_verified=true,
  replay_verified=true,native_takeover_verified=f.takeover==true,takeover_side=f.side}end
 function f:snapshot()return{context=context(),frame=f.frame,paused=f.paused,segment_key='one',battle_instance=f.instance,
  players={{facing_right=true,character=32,style='classic',input_absolute=f.pl_input_new or 0,input_relative=f.pl_sw_new or 0},
   {facing_right=false,character=1,style='classic',input_absolute=0,input_relative=0}}}end
 local adapter={context=context,snapshot=function()f.heavy_reads=f.heavy_reads+1;return f:snapshot()end,
  input_snapshot=function()f.light_reads=f.light_reads+1;return f:snapshot()end}
 f.input=Input.new(api,adapter,{device=1,build_label='test-build'},{get_hook_storage=function()return f.storage end})
 f.default_trace=f.input.detailed_trace
 f.input:set_trace(true)
 assert(f.input:install())
 if mapped then
  local bits={};for _,v in ipairs({1,2,4,8,16,32,64,128,256,512,2048,2147483648})do
   bits[#bits+1]={native=v,absolute=v,relative_right=v==4 and 8 or(v==8 and 4 or v),relative_left=v}
  end
  assert(f.input:set_native_mapping({schema='footwork-coach.input-mapping.v1',build='test-build',character=32,
   style='classic',verified=true,source='local_game_test',test_id='fixture-mapping',bits=bits}))
 end
 function f:hid(raw)self.hooks.hid.pre({[2]=123});return self.hooks.hid.post(raw)end
 function f:native(side)self.hooks.input.pre({[2]=side==1 and 201 or 202});return self.hooks.input.post(77)end
 function f:mapped(raw,index,address)
  self.hooks.array.pre({[2]=address or layer:get_address(),[3]=777,[4]=index or 0,[5]=0})
  return self.hooks.array.post(raw)
 end
 return f
end
test('local P2 training fallback is isolated by build, mode and assignment',function()
 local f=fixture(true);f.assignments={[0]=0,[1]=-1}
 eq(f.input:native_device(2),nil)
 f.input.config.build_label='steam-build:26450656'
 eq(f.input:native_device(2),1);eq(f.input:native_device(1),0)
 f.network=true;eq(f.input:native_device(2),nil);f.network=false
 f.mode=24;eq(f.input:native_device(2),nil);f.mode=2
 f.assignments[0]=1;eq(f.input:native_device(2),nil)
 f.assignments[1]=3;eq(f.input:native_device(2),3)
end)
test('quick tap is retained after physical release and read back on the intended player',function()
 local f=fixture();assert(f.input:handoff({raw_mask=2,device=1},f:snapshot(),1));f.raw=0;f.paused=false;f.frame=11
 eq(f:hid(0),2);f.pl_input_new=2;f.pl_sw_new=2;eq(f:native(1),77);eq(f.input.pending,nil)
 eq(f.input.last_handoff.side,1);eq(f.input.last_handoff.relative,2);eq(f.writes,0);eq(f:hid(0),0)
end)
test('native input from the other side cannot complete a handoff',function()
 local f=fixture();assert(f.input:handoff({raw_mask=32,device=1},f:snapshot(),1));f.paused=false;f.frame=11;f:hid(0);f:native(2)
 assert(f.input.pending);eq(f.input.last_handoff,nil);f:native(1);assert(f.input.last_handoff)
end)
test('held physical input merges with the cached tap without duplication',function()
 local f=fixture();f.input:handoff({raw_mask=2,device=1},f:snapshot(),1);eq(f:hid(2),2);eq(f:hid(16),18)
end)
test('management input is consumed until explicitly released by runtime',function()
 local f=fixture();f.input.consume=true;eq(f:hid(16385),0);f.input.consume=false;eq(f:hid(2),2)
end)
test('self reads do not consume UI navigation or mark a handoff delivered',function()
 local f=fixture();f.input.panel=true;f.input.reading=true;eq(f:hid(32),32);f.input.reading=false;eq(f:hid(32),0)
end)
test('waiting at a prompt does not feed held directions into native input buffers',function()
 local f=fixture();f.input.prompt=true;eq(f:hid(2),0);f.input.reading=true;eq(f:hid(2),2);f.input.reading=false
 f.input:handoff({raw_mask=2,device=1},f:snapshot(),1);f.paused=false;f.frame=11;eq(f:hid(0),2)
 f:native(1);eq(f.input.prompt,false);eq(f:hid(8),8)
end)
test('a replaced controller at the same device index does not inherit the cached input',function()
 local f=fixture();f.input:handoff({raw_mask=2,device=1},f:snapshot(),1)
 f.input.reader.pad_object={get_address=function()return 124 end};f.hooks.hid.pre({[2]=124})
 eq(f.hooks.hid.post(0),0);eq(f.input.pending,nil)
end)
test('network transitions preserve original return values and cancel writes',function()
 local f=fixture();f.input:handoff({raw_mask=2,device=1},f:snapshot(),1);f.network=true;eq(f:hid(8),8);f:native(1);eq(f.writes,0);eq(f.input.pending,nil)
end)
test('changed battle instance drops the cached first input',function()
 local f=fixture();f.input:handoff({raw_mask=2,device=1},f:snapshot(),1);f.instance=11;eq(f:hid(0),0);eq(f.input.pending,nil)
end)
test('expired simulation window never replays a stale tap',function()
 local f=fixture();f.input:handoff({raw_mask=2,device=1},f:snapshot(),1);f.frame=13;eq(f:hid(0),0);eq(f.input.pending,nil)
end)
test('watch replay and wrong takeover side cannot own an input',function()
 local f=fixture();f.mode=24;eq(f.input:handoff({raw_mask=2,device=1},f:snapshot(),1),false)
 f.takeover=true;f.side=2;eq(f.input:handoff({raw_mask=2,device=1},f:snapshot(),1),false)
 assert(f.input:handoff({raw_mask=2,device=1},f:snapshot(),2))
end)
test('hook exceptions return native data and disable further writes',function()
 local f=fixture();f.input.reader.pad_object={get_address=function()error('lost object')end}
 eq(f:hid(32),32);eq(f.input.ready,false);eq(f.writes,0)
end)
test('script reset makes installed callbacks inert',function()
 local f=fixture();f.input.consume=true;f.input:shutdown();eq(f:hid(32),32);eq(f:native(1),77);eq(f.writes,0)
end)
test('real boundary readiness is distinct from legacy HID auxiliary availability',function()
 local f=fixture();eq(f.input.ready,true);eq(f.input.mapped_ready,false)
 f=fixture(true);eq(f.input.mapped_ready,true);eq(f.input:read_native_mapped(1).device_index,0)
end)
test('mapped read preserves native 32-bit mapping rather than Xbox raw buttons',function()
 local f=fixture(true);f.raw=16;f.mapped_mask=2147483650
 local p=f.input:read();eq(p.raw_mask,16);eq(p.native_mapped.mask,2147483650)
 assert(f.input:handoff(p,f:snapshot(),1));eq(f.input.pending.native_mask,2147483650)
 f.paused=false;f.frame=11;f.raw=0;eq(f:mapped(0),2147483650)
 f.pl_input_new=2147483650;f.pl_sw_new=2147483650;f:native(1)
 eq(f.input.pending,nil);eq(f.input.last_handoff.mapped,2147483650)
end)
test('mapped pause does not accumulate held input and self reads bypass isolation',function()
 local f=fixture(true);f.input.prompt=true;f.mapped_mask=8;f.raw=8
 eq(f:mapped(8),0);eq(f.input:read_native_mapped(1).mask,8)
 assert(f.input:handoff(f.input:read(),f:snapshot(),1));eq(f:mapped(8),0)
 eq(f.input.pending.delivered,false);eq(f:hid(8),8)
end)
test('mapped keyboard Down needs no simultaneous physical pad button',function()
 local f=fixture(true);f.raw=0;f.mapped_mask=2
 assert(f.input:handoff(f.input:read(),f:snapshot(),1))
 f.paused=false;f.frame=11;eq(f:mapped(0),2)
 f.frame=12;eq(f:mapped(0),0)
 local g=fixture(false);g.raw=0;eq(g.input:handoff(g.input:read(),g:snapshot(),1),false)
end)
test('cached native tap is supplied in one simulation frame and observed after pipeline delay',function()
 local f=fixture(true);f.raw=2;f.mapped_mask=2;assert(f.input:handoff(f.input:read(),f:snapshot(),1))
 f.paused=false;f.frame=11;f.raw=0;eq(f:mapped(0),2);eq(f:mapped(0),2)
 f:native(1);assert(f.input.pending);eq(f.input.last_handoff,nil)
 f.frame=12;eq(f:mapped(0),0);f:native(1);assert(f.input.pending)
 f.frame=13;eq(f:mapped(0),0);f.pl_input_new=2;f.pl_sw_new=2;f:native(1)
 eq(f.input.pending,nil);eq(f.input.last_handoff.injected_frame,11);eq(f.input.last_handoff.frame,13)
 eq(f.input.last_handoff.grade,'native_pipeline_readback_observed')
 eq(f.writes,0) -- no second, direct player-field injection of the same Down
end)
test('mapped getter cannot replay a cached tap on another player device or layer',function()
 local f=fixture(true);f.raw=16;f.mapped_mask=64;assert(f.input:handoff(f.input:read(),f:snapshot(),1))
 f.paused=false;f.frame=11;f.raw=0
 eq(f:mapped(8,1),8);eq(f:mapped(8,0,999),8);eq(f.input.pending.delivered,false)
 eq(f:mapped(8,0),72);eq(f.input.pending.delivered,true)
end)
test('native assignment change cancels the cached tap rather than changing its target',function()
 local f=fixture(true);f.raw=2;f.mapped_mask=2;assert(f.input:handoff(f.input:read(),f:snapshot(),1))
 f.paused=false;f.frame=11;f.assignments={[0]=1,[1]=0};eq(f:mapped(0,1),0);eq(f.input.pending,nil)
end)
test('mapped input isolation owns only the selected player and shortcut press is immediate',function()
 local f=fixture(true);f.input.panel=true;eq(f:mapped(64,0),0);eq(f:mapped(64,1),64)
 f.input.panel=false;f.raw=16385;eq(f:mapped(2,0),0);eq(f:mapped(2,1),2)
end)
test('mapped input with no corresponding mapped command stays paused and does not guess',function()
 local f=fixture(true);f.raw=16;f.mapped_mask=0;eq(f.input:handoff(f.input:read(),f:snapshot(),1),false)
 eq(f.input.pending,nil);eq(f.input.status,'mapped_first_input_unavailable')
end)
test('mapped pending expires four ticks after delivery without falsely claiming success',function()
 local f=fixture(true);f.raw=2;f.mapped_mask=2;assert(f.input:handoff(f.input:read(),f:snapshot(),1))
 f.paused=false;f.frame=11;f.raw=0;eq(f:mapped(0),2)
 f.frame=13;eq(f:mapped(0),0);f:native(1);assert(f.input.pending);eq(f.input.last_handoff,nil)
 f.frame=15;eq(f:mapped(0),0);f:native(1);eq(f.input.pending,nil);eq(f.input.last_handoff,nil)
end)
test('readback on fourth tick does not resend the paused keyboard tap',function()
 local f=fixture(true);f.raw=0;f.mapped_mask=2;assert(f.input:handoff(f.input:read(),f:snapshot(),1))
 f.paused=false;f.frame=11;f.mapped_mask=0;eq(f:mapped(0),2)
 for i=12,15 do
  f.frame=i;f.input:read();eq(f:mapped(0),0)
  if i==15 then f.pl_input_new=2;f.pl_sw_new=2 end
  f:native(1)
 end
 eq(f.input.last_handoff.injected_frame,11);eq(f.input.last_handoff.frame,15);eq(f.writes,0)
end)
test('mapped context changes and shutdown preserve original game return values',function()
 local f=fixture(true);f.input.panel=true;f.network=true;eq(f:mapped(64),64)
 f.network=false;f.input:shutdown();eq(f:mapped(64),64);eq(f.writes,0)
end)
test('bounded diagnostics distinguish self reads native calls and owned device calls',function()
 local f=fixture(true);f.mapped_mask=2;f.input:read_native_mapped(1)
 local d=f.input.mapped_diagnostics;eq(d.read_calls,1);eq(d.self_calls,1);eq(d.native_calls,0)
 eq(f:mapped(2,0),2);eq(f:mapped(8,1),8);eq(d.native_calls,0)
 local a=d.probes.digital_array;eq(a.native_calls,2);eq(a.owned_calls,1)
 eq(a.indices['0'],1);eq(a.indices['1'],1);eq(a.last_native.index,1);eq(a.last_native.mask,8)
 eq(d.last_read.device_index,0);eq(d.last_read.mask,2)
end)
test('the actual array boundary isolates input while the Test getter only observes',function()
 local f=fixture('probes');f.input.panel=true
 for _,entry in ipairs({{'array','digital_array'},{'testmapped','test_digital'}})do
  local h=f.hooks[entry[1]];assert(h);h.pre({[2]=501,[3]=0,[4]=0,[5]=0})
  eq(h.post(2147483650),entry[1]=='array'and 0 or 2147483650)
  local d=f.input.mapped_diagnostics.probes[entry[2]];eq(d.calls,1);eq(d.last_mask,2147483650)
 end
 eq(f.writes,0)
end)
test('player hook isolates the owned side at both entry and return and reports native calls',function()
 local f=fixture(true);f.input.panel=true;f.pl_input_new=64;f.pl_sw_new=64
 f:native(2);eq(f.pl_input_new,64);eq(f.writes,0)
 f:native(1);eq(f.pl_input_new,0);eq(f.pl_sw_new,0);eq(f.writes,4)
 local d=f.input.player_diagnostics;eq(d.native_calls,2);eq(d.by_side['1'],1);eq(d.by_side['2'],1)
 eq(d.last.side,1);eq(d.last.before_absolute,64);eq(d.last.written_absolute,0);eq(d.last.write_reason,'post_isolation')
end)
test('management release drains at native zero and source blocking prevents a phantom queued menu key',function()
 local f=fixture(true);f.input.panel=true;f.raw=16;f.mapped_mask=16;f.input:read()
 assert(f.input.management_draining);eq(f:mapped(16),0);assert(f.input.management_drain.native_ingress_blocked)
 f.input.panel=false;f.input.consume=false;f.raw=0;f.mapped_mask=0
 f.pl_input_new=0;f.pl_sw_new=0;f.input:read();f:native(1);eq(f.input.management_draining,false)
 eq(f.input.management_drain,nil);eq(f.pl_input_new,0)
end)
test('a queued menu key cannot escape drain merely because HID was released',function()
 local f=fixture(true);f.input.consume=true;f.raw=16;f.mapped_mask=16;f.input:read()
 f.input.consume=false;f.raw=0;f.mapped_mask=0;f.pl_input_new=0;f.pl_sw_new=0;f.input:read();f:native(1)
 assert(f.input.management_draining) -- no source-blocking evidence, so early zero is insufficient
 -- The engine eventually produces the previously queued key between pre/post.
 f.hooks.input.pre({[2]=201});f.pl_input_new=16;f.pl_sw_new=16;f.hooks.input.post(77)
 eq(f.pl_input_new,0);assert(f.input.management_draining)
 f:native(1);eq(f.input.management_draining,false);eq(f.pl_input_new,0)
end)
test('an already-paused lesson can drain a source-blocked panel without waiting for simulation to resume',function()
 local f=fixture(true);f.input.panel=true;f.raw=16;f.mapped_mask=16;f.input:read();eq(f:mapped(16),0)
 f.input.panel=false;f.input.consume=false;f.raw=0;f.mapped_mask=0
 f.input:read();eq(f.input.management_draining,false);eq(f.paused,true)
end)
test('unknown modern native bit domains are passed through without claiming false readback',function()
 local f=fixture(true);f.input.native_mappings={};f.raw=16;f.mapped_mask=160
 assert(f.input:handoff(f.input:read(),f:snapshot(),1));eq(f.input.pending.expected_absolute,nil)
 f.paused=false;f.raw=0;f.frame=11;eq(f:mapped(0),160)
 f.frame=13;f.pl_input_new=288;f.pl_sw_new=288;f:native(1)
 eq(f.input.pending,nil);eq(f.input.last_handoff,nil);eq(f.input.status,'first_input_mapping_unverified');eq(f.writes,0)
end)
test('stable native calibration observes only single bits and never subtracts a known combination',function()
 local f=fixture(true);f.input.native_mappings={};f.paused=false;f.mapped_mask=64
 for frame=11,18 do f.frame=frame;f.pl_input_new=128;f.pl_sw_new=128;f:native(1)end
 local samples=f.input.calibration.samples;local id='32:classic:0:64:true';assert(samples[id]);eq(samples[id].absolute,128)
 eq(samples[id].verified,false);eq(f.input:observed_expected(64,f:snapshot(),1,0),128)
 f.mapped_mask=160
 for frame=19,30 do f.frame=frame;f.pl_input_new=288;f.pl_sw_new=288;f:native(1)end
 eq(samples['32:classic:0:128:true'],nil);eq(samples['32:classic:0:160:true'],nil)
 assert(f.input.calibration.rejected_combinations>=8);eq(f.writes,0)
end)
test('calibration remains local to build style character and facing and failed imports are transactional',function()
 local f=fixture(true);f.paused=false;f.mapped_mask=2
 for frame=11,18 do f.frame=frame;f.pl_input_new=2;f.pl_sw_new=2;f:native(1)end
 local saved=f.input:export_calibration();local g=fixture(true);assert(g.input:load_calibration(saved))
 eq(g.input:observed_expected(2,g:snapshot(),1,0),2)
 local s=g:snapshot();s.players[1].style='modern';eq(g.input:observed_expected(2,s,1,0),nil)
 s=g:snapshot();s.players[1].facing_right=false;eq(g.input:observed_expected(2,s,1,0),nil)
 saved.build='other';eq(g.input:load_calibration(saved),false);eq(g.input:observed_expected(2,g:snapshot(),1,0),2)
end)
test('conflicting stable calibration is quarantined and cannot silently become trusted again',function()
 local f=fixture(true);f.paused=false;f.mapped_mask=2
 for frame=11,18 do f.frame=frame;f.pl_input_new=2;f.pl_sw_new=2;f:native(1)end
 for frame=19,26 do f.frame=frame;f.pl_input_new=4;f.pl_sw_new=8;f:native(1)end
 eq(f.input.calibration.samples['32:classic:0:2:true'].conflict,true)
 for frame=27,40 do f.frame=frame;f.pl_input_new=2;f.pl_sw_new=2;f:native(1)end
 eq(f.input:observed_expected(2,f:snapshot(),1,0),nil)
end)
test('calibration generation changes only for new evidence or a newly detected conflict',function()
 local f=fixture(true);f.paused=false;f.mapped_mask=2;eq(f.input.calibration_generation,0)
 for frame=11,50 do f.frame=frame;f.pl_input_new=2;f.pl_sw_new=2;f:native(1)end
 eq(f.input.calibration_generation,1)
 for frame=51,70 do f.frame=frame;f.pl_input_new=4;f.pl_sw_new=8;f:native(1)end
 eq(f.input.calibration_generation,2)
 for frame=71,90 do f.frame=frame;f.pl_input_new=2;f.pl_sw_new=2;f:native(1)end
 eq(f.input.calibration_generation,2)
 local saved=f.input:export_calibration();local g=fixture(true);assert(g.input:load_calibration(saved));eq(g.input.calibration_generation,0)
 saved.build='other';eq(g.input:load_calibration(saved),false);eq(g.input.calibration_generation,0)
end)
test('malformed persisted calibration cannot clear a conflict or claim an unidentified build',function()
 local f=fixture(true);f.paused=false;f.mapped_mask=2
 for frame=11,18 do f.frame=frame;f.pl_input_new=2;f.pl_sw_new=2;f:native(1)end
 local saved=f.input:export_calibration();saved.samples['32:classic:0:2:true'].conflict='false'
 eq(f.input:load_calibration(saved),false);eq(f.input.calibration_generation,1)
 saved.samples['32:classic:0:2:true'].conflict=false;saved.build=nil;f.input.config.build_label=nil
 eq(f.input:load_calibration(saved),false);eq(f.input.calibration_generation,1)
 f.mapped_mask=64;f.frame=19;f:native(1);eq(f.input.ready,true)
end)
test('production hooks use light input state and reuse the current frame without detailed traces',function()
 local f=fixture(true);eq(f.default_trace,false);f.input:set_trace(false);f.input:bind_side(1)
 f.paused=false;f.mapped_mask=2;f.raw=2;f.input:read()
 local hid,mapped=f.hid_reads,f.mapped_reads
 for _=1,25 do f:mapped(2);f:native(1);f:native(2)end
 eq(f.heavy_reads,0);eq(f.hid_reads,hid);eq(f.mapped_reads,mapped)
 eq(#f.input.player_diagnostics.recent,0);eq(f.input.player_diagnostics.last,nil)
 eq(f.input.mapped_diagnostics.last_native,nil);eq(f.input.mapped_diagnostics.last_read,nil)
 local d=f.input.mapped_diagnostics.probes.digital_array;eq(d.native_calls,25);eq(next(d.indices),nil)
 d.native_calls=1000000000;f:mapped(2);eq(d.native_calls,1000000000)
end)
test('source ingress catches a new shortcut before runtime polling with one physical read per frame',function()
 local f=fixture(true);f.input:set_trace(false);f.input:bind_side(1);f.paused=false;f.input:read()
 local hid,mapped=f.hid_reads,f.mapped_reads;f.frame=11;f.raw=16385
 for _=1,20 do eq(f:mapped(2),0);f:native(1)end
 eq(f.hid_reads,hid+1);eq(f.mapped_reads,mapped);eq(f.heavy_reads,0)
 assert(f.input.management_draining);assert(f.input.management_drain.native_ingress_blocked)
end)
test('a stopped coach leaves player hooks without snapshot controller or mapped getter work',function()
 local f=fixture(true);f.input:set_trace(false);f.input.config.enabled=false;f.paused=false;f.input:bind_side(1)
 local light,hid,mapped=f.light_reads,f.hid_reads,f.mapped_reads
 for _=1,50 do f:native(1);f:native(2)end
 eq(f.light_reads,light);eq(f.heavy_reads,0);eq(f.hid_reads,hid);eq(f.mapped_reads,mapped);eq(f.writes,0)
end)
test('native array hook conversion failures stop match ownership and preserve original input',function()
 for _,phase in ipairs({'pre','post'})do
  local f=fixture(true);local stopped=0
  f.input.match={owns_input=function()return true end,request=function()return{}end,
   deliver=function()return 16 end,stop=function()stopped=stopped+1 end}
  if phase=='pre'then f.input.sdk.to_int64=function()error('native conversion')end
  else f.input.sdk.to_ptr=function()error('native return conversion')end end
  eq(f:mapped(8),8);eq(stopped,1);eq(f.input.ready,false);eq(f.input.mapped_ready,false)
  eq(f:mapped(2),2);eq(stopped,1)
 end
end)
package.loaded['FootworkCoach/native']=Native
print('lesson input: '..passed..' passed')
