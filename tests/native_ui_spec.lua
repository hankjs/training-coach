package.path='./reframework/autorun/?.lua;'..package.path
local NativeUI=require('FootworkCoach/native_ui')
local Pause=require('FootworkCoach/pause')
local Config=require('FootworkCoach/config')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function fixture(with_calibration)
 local v={mode=2,network=false,hooks={},calls={},bits=64,clock=0,guid=0}
 local list
 list=function(items)return{items=items or{},call=function(self,k,...)
  local a={...}
  if k=='get_Count'or k=='get_Length'then return #self.items end
  if k=='get_Item'or k=='GetValue'then return self.items[a[1]+1]end
  if k=='Add'then self.items[#self.items+1]=a[1];return end
  if k=='Remove'then for i,x in ipairs(self.items)do if x==a[1]then table.remove(self.items,i);return end end;return end
  if k=='GetRange'then return list()end
  if k=='MemberwiseClone'then local c={};for i,x in ipairs(self.items)do c[i]=x end;return list(c)end
  error('unsupported list '..k)
 end}end
 local td,object,guid
 local constants={['app.Option.UnitInputType']={Button_Type0=0,Button_Type1=1,Button_Type2=2,SpinText=3,Slider=4},
  ['app.Option.DecideEventType']={OpenSubMenu=10,OpenBattleHudSetting=11,SettingReset=1},
  ['app.Option.SettingDataType']={Value=1},['app.Option.TabType']={General=0},['app.Option.ValueType']={Last=20000}}
 guid=function()v.guid=v.guid+1;local id=v.guid;return{NewGuid=guid,read_qword=function()return id end,
  call=function(_,k)eq(k,'ToString()');return 'guid-'..id end}end
 td=function(name)return{
  get_full_name=function()return name end,
  get_fields=function()local f={};for k,x in pairs(constants[name]or{})do local key,val=k,x;f[#f+1]={is_static=function()return true end,get_name=function()return key end,get_data=function()return val end}end;return f end,
  get_field=function(_,key)return{get_offset_from_base=function()return key=='TitleMessage'and 16 or 32 end,get_data=guid}end,
  get_method=function(_,key)
   if name=='app.UIFlowOptionBGDialog'and key:find('Start(',1,true)then return{call=function(_,_,sd)
    local h={ended=false,call=function(self,k)if k=='get_IsEnd'then return self.ended elseif k=='End'then self.ended=true;return end;error(k)end}
    v.handles=v.handles or{};v.handles[#v.handles+1]=h;v.top=sd.TopUnit;return h
   end}end
   return name..'.'..key
  end}
 end
 object=function(name)return{add_ref=function()end,get_type_definition=function()return td(name)end,write_qword=function()end,
  get_field=function(self,k)return self[k]end,set_field=function(self,k,x)self[k]=x end,
  call=function(self,k,...)
   local a={...}
   if k=='MakeUnitData'then local u=object('unit');u.setting=self;u.children=list();return u end
   if k=='get_Setting'then return self.setting end
   if k=='get_ChildUnits'then return self.children end
   if k=='set_PrevValue'then self.prev=a[1];return end
   if k=='set_ValueSetting'then self.vs=a[1];self.value=a[1].InitValue;return end
   if k=='MakeValueData'then return{}end
   if k=='get_Value'then return self.value or 0 end
   if k=='SetValue'then self.value=a[1];return end
   error('unsupported object '..name..'.'..k)
  end}
 end
 local base=object('unit');base.setting=object('setting');base.setting.ValueMessageList=list();base.setting.ChildUnitList=list()
 local general=list({base});local opts={UnitLists={call=function()return general end}}
 local pm={get_address=function()return 5 end,get_field=function()return v.bits end,call=function(_,k,on,kind)
  eq(k,'requestPause');eq(kind,8);v.calls[#v.calls+1]=on;v.bits=on and 320 or 64
 end}
 local sdk={PreHookResult={SKIP_ORIGINAL='skip'},find_type_definition=td,create_instance=object,
  to_int64=function(x)return x end,to_ptr=function(x)return x end,to_managed_object=function(x)return x end,to_valuetype=function(x)return x end,
  create_managed_string=function(x)return{text=x,add_ref=function()end}end,
  get_managed_singleton=function(name)
   if name=='app.OptionManager'then return opts elseif name=='app.PauseManager'then return pm
   elseif name=='app.UIAgentManager'then return{get_field=function()
    for _,h in ipairs(v.handles or{})do if not h.ended then return list({{Agent={call=function()return{call=function()return'OptionDialog'end}end}}})end end
    return list()
   end}end
  end,
  hook=function(method,pre,post)v.hooks[method]={pre=pre,post=post}end}
 local storage={};local thread={get_hook_storage=function()return storage end}
 local adapter={context=function()return{mode=v.mode,network_checked=true,network_battle=v.network,training_verified=true,replay_verified=true}end}
 local pause=Pause.new(sdk,adapter)
 local model={config=Config.defaults(),session={tab=1,open=true},module_keys={'all','spacing'},module_names={'综合','距离'},
  message=function(x)v.message=x end,status=function()return'观察中'end,point_text=function()return'局面'end,
  option_text=function()return'停步'end,result_text=function()return'结果'end,data_text=function()return'资料'end,
  prepare=function(kind)v.prepared=kind end,configure=function(k,x)v.configured={k,x}end}
 for _,key in ipairs({'bookmark','resume','export','save','start','stop','confirm_control','finish','retry','select_point','select_option','save_plan','confirm_func','fallback','takeover','compare'})do
  model[key]=function()v.action=key;if v.on_action then return v.on_action(key)end end
 end
 model.closed=function()v.closed=true end
 if with_calibration then
  model.calibration={kind_names={'待机','步行'},profile_text=function()return'本地档案'end,
   action_text=function()return'动作 0'end,get=function(k)if k=='side'or k=='kind'then return 1 elseif k=='startup'then return 4 elseif k=='active'then return 0 end;return false end,
   set=function(k,x)v.calibration_field={k,x}end}
  for _,key in ipairs({'new_profile','select','register','range','confirm_ranges','response','drive','bound'})do
   model.calibration[key]=function()v.calibration_action=key end
  end
 end
 local ui=NativeUI.new(sdk,thread,adapter,pause,model);assert(ui.ready,tostring(ui.error))
 function v:tick(n)for _=1,n or 1 do self.clock=self.clock+1;ui:tick()end end
 function v:decide(page,key)
  local unit=assert(ui.groups[page].by_key[key].unit)
  local param={call=function(_,k)eq(k,'GetFocusUnit');return unit end}
  local hook=self.hooks['app.UIFlowOptionBGDialog.Param.GetFocusDecideEventType']
  hook.pre({[2]=param});return hook.post(1)
 end
 return v,ui,pause,general,model
end

test('six native pages use native units and one owned presentation pause',function()
 local v,ui,p,g=fixture();assert(ui:open(1));eq(#g.items,1);eq(#ui.groups,6);eq(#v.calls,0);v:tick(4);eq(#g.items,2);eq(#v.calls,1);assert(p:confirmed());assert(v.top)
end)
test('native button dispatch runs once on game thread',function()
 local v,ui=fixture();ui:open(3);v:tick(4);eq(v:decide(3,'demo'),0);eq(v.prepared,nil);v:tick();eq(v.prepared,'demo')
end)
test('native page transition preserves the battle pause',function()
 local v,ui,p=fixture();ui:open(1);v:tick(4);ui.groups[1].by_key.page.unit.value=2;v:tick(10);v:tick(6);eq(#v.calls,1);assert(p:confirmed())
end)
test('network transition removes only own root and closes own dialog',function()
 local v,ui,p,g=fixture();ui:open();v:tick(4);v.network=true;v:tick();eq(#g.items,1);eq(ui:is_open(),false);eq(p.held,false);eq(#v.calls,2)
 for _,h in ipairs(v.handles)do assert(h.ended)end
end)
test('queued native action cannot run after mode transition',function()
 local v,ui=fixture();ui:open(3);v:tick(4);v:decide(3,'demo');v.mode=14;v:tick();eq(v.prepared,nil)
end)
test('focus hook blocks native training menu only during own window',function()
 local v,ui=fixture();ui:open();v:tick(4)
 local h=v.hooks['app.training.TrainingManager.OpenMenu(app.training.TrainingManager.MenuType, app.training.BaseParam)']
 eq(h.pre({}),'skip');v.network=true;eq(h.pre({}),nil)
end)
test('reset invalidates existing hook closures and releases own pause',function()
 local v,ui,p=fixture();ui:open();v:tick(4);ui:shutdown();eq(p.held,false)
 local h=v.hooks['app.UIFlowOptionBGDialog.Param.GetFocusDecideEventType'];h.pre({});eq(h.post(1),1)
end)
test('pre-existing game pause is not acquired by coach menu',function()
 local v,ui,p=fixture();v.bits=320;ui:open();v:tick(8);eq(#v.calls,0);eq(p.held,nil);eq(ui:is_open(),false)
end)
test('enable choice callback reads the actual native control value',function()
 local v,ui=fixture();ui:open();v:tick(4);ui.groups[1].by_key.enabled.unit.value=1;v:tick(6);eq(v.configured[1],'enabled');eq(v.configured[2],true)
end)
test('native tree rebuilds after returning from a prohibited mode',function()
 local v,ui,p,g=fixture();ui:open();v:tick(4);v.mode=14;v:tick();v.mode=2;assert(ui:open());v:tick(4);eq(#g.items,2);assert(p:confirmed())
end)
test('suspend from rendering only tears down a dialog on its next game-thread tick',function()
 local v,ui,p=fixture();ui:open();v:tick(4);ui:suspend();eq(ui:is_open(),false);assert(p.held);eq(v.handles[1].ended,false)
 v:tick();eq(v.handles[1].ended,true);eq(p.held,false)
end)
test('a queued open cannot build native units after mode changes',function()
 local v,ui,p,g=fixture();ui:open();v.mode=14;v:tick();eq(#g.items,1);eq(#v.calls,0);eq(ui:is_open(),false)
end)
test('closing the native dialog with B notifies the application to release its pause owners',function()
 local v,ui,p=fixture();ui:open();v:tick(4);v.handles[1].ended=true;v:tick(20);eq(v.closed,true);eq(p.held,false)
end)
test('controller calibration fields are native units and do not auto-dispatch buttons',function()
 local v,ui=fixture(true);ui:open(6);v:tick(12);eq(v.calibration_action,nil)
 v:decide(6,'mapping_save');v:tick();eq(v.calibration_action,'register')
end)
test('starting an action closes the native dialog instead of rebuilding it',function()
 local v,ui,p,_,model=fixture();ui:open(4);v:tick(4)
 v.on_action=function(key)eq(key,'start');model.session.open=false;ui:suspend();v.started=true end
 v:decide(4,'start');v:tick(6)
 assert(v.started);eq(ui:is_open(),false);eq(#v.handles,1);assert(v.handles[1].ended)
end)
test('a blocked action retains its explanation in the native dialog',function()
 local v,ui,_,_,model=fixture();ui:open(4);v:tick(4)
 v.on_action=function(key)eq(key,'start');model.message('请先确认控制方')end
 v:decide(4,'start');v:tick(8)
 eq(v.message,'请先确认控制方');assert(ui:is_open())
end)
test('font enlargement is idempotent and restores the original values on suspension',function()
 local v,ui=fixture();local size={w=20,h=20};local text={get_address=function()return 801 end,
  call=function(_,k,x)if k=='get_FontSize'then return{w=size.w,h=size.h}end;eq(k,'set_FontSize');size=x end}
 local function array(values)return{call=function(_,k,i)if k=='get_Length'then return #values end;eq(k,'GetValue');return values[i+1]end}end
 local control={get_address=function()return 802 end,call=function(_,k,t)eq(k,'getChildren(System.Type)');return array(t=='via.gui.Text'and{text}or{})end}
 ui.sdk.typeof=function(t)return t end;ui.opt.row_control=function()return control end
 ui:open(4);v:tick(8);eq(size.h,25);eq(size.w,25)
 v:tick(8);eq(size.h,25);ui:suspend();v:tick();eq(size.h,20);eq(size.w,20)
end)
print('native_ui: '..passed..' passed')
