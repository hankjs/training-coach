package.path = './reframework/autorun/?.lua;' .. package.path
local Adapter = require('FootworkCoach/adapter')
local Config = require('FootworkCoach/config')
local Core = require('FootworkCoach/core')
local Native = require('FootworkCoach/native')
local passed=0
local function eq(a,b) assert(a==b,tostring(a)..' ~= '..tostring(b)) end
local function test(name,fn) local ok,err=pcall(fn);if not ok then error(name..': '..tostring(err)) end;passed=passed+1;print('ok '..passed..' - '..name) end
local function context(mode)
    return {mode=mode or 2,network_checked=true,network_battle=false,training_verified=true,replay_verified=true,reason='fixture'}
end
local function p(ch,x) return {facing_right=ch==1,input_absolute=0,input_relative=0,super=0,character=ch,style='classic',x=x,y=0,action_id=0,action_frame=0,action_total=10,hp=10000,drive=6000,hitstun=0,blockstun=0,hitstop=0} end
local function boot(with_controller)
    local s={context=context(),reads=0,windows=0,ends=0,fonts=0,writes=0,texts={},toggles={},buttons={},headers=true,open=true,config=Config.defaults()}
    local callbacks={}
    if with_controller then
        s.pad=0
        package.loaded['FootworkCoach/native']={new=function(_,_,_,executor)
            return {diagnostic='fixture input interface',hook_ready=false,
                install=function()end,disarm=function(_,why)executor:cancel(why)end,shutdown=function()end,
                pad=function()return {mask=s.pad,device=1}end,func_binding=function()return nil end,
                buttons_released=function()return s.pad==0 end}
        end}
    else package.loaded['FootworkCoach/native']=Native end
    _G.re={on_frame=function(fn)callbacks.frame=fn end,on_draw_ui=function(fn)callbacks.ui=fn end,
        on_config_save=function(fn)callbacks.save=fn end,on_script_reset=function(fn)callbacks.reset=fn end}
    _G.sdk={}
    _G.json={load_file=function(path)if path=='FootworkCoach/user_config.json' then return s.config end end,
        dump_file=function()s.writes=s.writes+1;return true end}
    _G.imgui={
        text=function(v)if s.throw_text then s.throw_text=false;error('simulated widget failure') end;s.texts[#s.texts+1]=v end,
        checkbox=function(label,v)local new=s.toggles[label];s.toggles[label]=nil;if new~=nil then return true,new end;return false,v end,
        combo=function(_,v)return false,v end,input_text=function(_,v)return false,v end,
        slider_int=function(_,v)return false,v end,button=function(label)label=label:gsub('^> ',''):gsub('^  ',''):gsub('##.*$','');local v=s.buttons[label];s.buttons[label]=nil;return v==true end,
        same_line=function()end,collapsing_header=function()return s.headers end,
        progress_bar=function(_,_,label)s.texts[#s.texts+1]=label end,
        load_font=function()return 1 end,push_font=function()s.fonts=s.fonts+1 end,pop_font=function()s.fonts=s.fonts-1 end,
        set_next_window_size=function()end,begin_window=function()s.windows=s.windows+1;return s.open end,
        end_window=function()s.ends=s.ends+1 end}
    package.loaded['FootworkCoach/adapter']={new=function()
        return {capabilities={},diagnostics={},context=function()
            if s.context_sequence and #s.context_sequence>0 then return table.remove(s.context_sequence,1) end
            return s.context
        end,snapshot=function()
            s.reads=s.reads+1
            s.simframe=(s.simframe or 0)+(s.paused and 0 or 1)
            return {context=s.context,frame=s.simframe,source_frame=100+s.simframe,round=1,segment_key='fixture',
                paused=s.paused==true,players={p(1,0),p(2,3)},matchup_key='fixture',recording_playing=true}
        end}
    end}
    dofile('legacy/FootworkCoach-0.3.0.lua')
    s.callbacks=callbacks
    function s:enable()self.buttons['启用本次教练']=true;self.callbacks.frame();self.callbacks.frame()end
    function s:contains(pattern)return string.find(table.concat(self.texts,''),pattern,1,true)~=nil end
    return s
end
test('non-training modes never render analysis or read snapshots',function()
    for _,mode in ipairs({0,3,14,18,25})do
        local s=boot();s.context=context(mode);s.callbacks.frame();eq(s.reads,0);eq(s.windows,0);eq(s.writes,0)
    end
end)
test('unknown network status cannot be manually enabled',function()
    local s=boot();s.context.network_checked=false;s.toggles['启用本次训练']=true;s.callbacks.frame();eq(s.reads,0);eq(s.windows,0)
end)
test('enabling inside training reads only on the next update',function()
    local s=boot();s:enable();eq(s.reads,1);eq(s.windows,s.ends);eq(s.fonts,0)
end)
test('mode transition hides historical cues and prevents manual export',function()
    local s=boot();s:enable();local reads,windows=s.reads,s.windows
    s.context=context(14);s.buttons['导出本地观察记录']=true;s.callbacks.frame();eq(s.reads,reads);eq(s.windows,windows);eq(s.writes,0)
end)
test('second context check suppresses a window during a transition',function()
    local s=boot();s:enable();local windows=s.windows
    s.context_sequence={context(),context(14)};s.callbacks.frame();eq(s.windows,windows)
end)
test('paused training separates an input plan from a geometric demonstration',function()
    local s=boot();s:enable();s.paused=true;s.callbacks.frame()
    assert(s:contains('暂停决策板'));assert(s:contains('不模拟命中'));assert(s:contains('目标游戏验证'));eq(s.fonts,0)
end)
test('paused replay is supported without a training recording flag',function()
    local s=boot();s.context=context(24);s:enable();s.paused=true;s.callbacks.frame();assert(s:contains('暂停决策板'))
end)
test('closing a window always balances begin/end and stops reads',function()
    local s=boot();s:enable();s.open=false;s.callbacks.frame();eq(s.windows,s.ends);eq(s.fonts,0)
    local n=s.reads;s.callbacks.frame();eq(s.reads,n)
end)
test('a widget failure balances window/font and disables analysis',function()
    local s=boot();s:enable();s.throw_text=true;s.callbacks.frame();eq(s.windows,s.ends);eq(s.fonts,0)
    local n=s.reads;s.callbacks.frame();eq(s.reads,n)
end)
test('local export is explicit and unavailable outside allowed modes',function()
    local s=boot();s:enable();s.buttons['导出本地观察记录']=true;s.callbacks.frame();eq(s.writes,1)
    s.context=context(3);s.buttons['导出本地观察记录']=true;s.callbacks.frame();eq(s.writes,1)
end)
test('controller can enable the coach without a mouse',function()
    local s=boot(true);s.callbacks.frame();s.callbacks.frame();s.pad=32;s.callbacks.frame();s.pad=0;s.callbacks.frame();assert(s.reads>0);eq(s.fonts,0)
end)
test('View plus Right adds one bookmark and controller tabs reach it',function()
    local s=boot(true);s:enable();s.callbacks.frame();s.pad=16392;s.callbacks.frame();s.callbacks.frame();s.pad=0;s.callbacks.frame();s.pad=1024;s.callbacks.frame();assert(s:contains('局面 1/1'))
end)
test('X requires native pause instead of pretending the game paused',function()
    local s=boot(true);s:enable();s.callbacks.frame();s.pad=64;s.callbacks.frame();assert(s:contains('请先使用游戏原生暂停'))
end)
test('manual practice completes through preparation, control confirmation and results',function()
    local s=boot();s:enable();s.paused=true;s.callbacks.frame();s.buttons['我来练习 [Y]']=true;s.callbacks.frame();s.callbacks.frame()
    assert(s:contains('核对准备'));s.buttons['确认游戏当前控制 1P']=true;s.callbacks.frame();s.buttons['开始本次练习']=true;s.callbacks.frame()
    s.paused=false;for _=1,120 do s.callbacks.frame() end
    assert(s:contains('以上是观测结果'));assert(s:contains('首'))
end)
test('replay teaching hands off to native takeover without an execution button',function()
    local s=boot();s.context=context(24);s:enable();s.paused=true;s.callbacks.frame();s.buttons['准备游戏内演示 [X]']=true;s.callbacks.frame();s.callbacks.frame()
    assert(s:contains('等待原生接管'));assert(s:contains('本地训练前不写输入'))
end)
package.loaded['FootworkCoach/adapter']=Adapter
package.loaded['FootworkCoach/native']=Native
print('ui: '..passed..' passed')
