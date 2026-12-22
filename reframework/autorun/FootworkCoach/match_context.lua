-- BattleDesc and EGameMode checked on Steam 26450656. This capability never
-- grants training, pause, snapshot or replay access.
local M={}
local function number(v)
    return tonumber(tostring(v)) or tonumber(tostring(v:get_field('value__')))
end
local function field(o,k)
    return o:get_type_definition():get_field(k):get_data(o)
end
local excluded={[2]=true,[13]=true,[14]=true,[15]=true,[23]=true,[24]=true,[25]=true}
function M.supported(mode)
    return type(mode)=='number' and mode>=1 and mode<=32 and mode%1==0 and not excluded[mode]
end
function M.valid(c)
    if type(c)~='table' or c.match_verified~=true or c.network_checked~=true or not M.supported(c.mode)
        or (c.side~=1 and c.side~=2) or c.build~='steam-build:26450656' then return false end
    if c.network_battle==true then
        return c.network_mode==c.mode and c.member~=nil and c.member>=0
    end
    return c.network_battle==false and c.network_mode==0 and c.mode~=16 and c.mode~=17 and c.mode~=18
end
local function read(a)
    local api=a.sdk
    local session=field(api.get_managed_singleton('app.network.NetworkManager'),'<Session>k__BackingField')
    local fg=session and field(session,'<FGBattle>k__BackingField')
    local net=0
    if fg then net=number(field(field(fg,'<BattleRule>k__BackingField'),'GameMode')) end
    if net~=0 and not M.supported(net) then return end
    local hud=field(api.get_managed_singleton('app.GuiManager'),'<Hud>k__BackingField')
    local desc
    for _,entry in pairs(field(hud,'mHudManagerList'):get_elements())do
        if entry and entry:get_type_definition():get_full_name()=='app.BattleHudManager' then
            if desc then return end
            desc=field(entry,'<BattleDesc>k__BackingField')
        end
    end
    local mode=number(field(field(desc,'Rule'),'GameMode'))
    if not M.supported(mode) then return end
    local online=field(desc,'IsNetwork')
    if online~=(net~=0) or online and net~=mode then return end
    local member=number(field(desc,'SelfSessionMemberindex'))
    local selected=a.config.side
    local sides={}
    for i=1,2 do
        local p=desc:call('getPlayerFighterDesc',i-1)
        local ctrl=number(field(p,'CtrlType'))
        local slot=number(field(p,'PadId'))
        local local_player=ctrl==0 and (not online or member>=0 and member==number(field(p,'SessionMemberIndex')))
        sides[i]={mine=local_player,ctrl=ctrl,pad=slot,id=number(field(p,'FighterId')),
                  level=number(field(p,'AILevel')),style=a:decode_style(field(p,'CommandType'))}
    end
    if online or selected~=1 and selected~=2 then
        if sides[1].mine and sides[2].mine then
            selected=sides[2].id==32 and sides[1].id~=32 and 2 or 1
        else selected=sides[1].mine and 1 or 2 end
    end
    local me,other=sides[selected],sides[3-selected]
    if not me.mine or not me.style or me.pad<0 or me.pad>=16 or online and other.mine then return end
    if mode==4 and (online or other.ctrl~=2) then return end
    local c={mode=mode,network_checked=true,network_mode=net,network_battle=online,member=member,
        side=selected,device=me.pad,character=me.id,opponent=other.id,style=me.style,
        cpu_level=other.ctrl==2 and other.level or nil,match_verified=true,build=a.config.build_label,
        descriptor=desc:get_address()}
    if not M.valid(c) or not c.descriptor or c.descriptor==0 then return end
    a.context_mode=mode;a.battle_desc=desc
    c.allowed=true
    return c
end
function M.context(adapter)
    adapter.context_mode=nil;adapter.battle_desc=nil
    local ok,c=pcall(read,adapter)
    if ok and c then return c end
    return {allowed=false,reason=ok and 'match_unavailable' or 'match_identity_unknown'}
end
function M.same(a,b)
    if not M.valid(a) or not M.valid(b) then return false end
    for _,key in ipairs({'mode','descriptor','member','device','side','character','style','opponent','cpu_level','network_battle'})do
        if a[key]~=b[key] then return false end
    end
    return true
end
return M
