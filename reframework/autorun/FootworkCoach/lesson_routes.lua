-- Observe source combo routes without inventing cancel timing or button binds.
-- Every returned route is a conditional reference, never a guaranteed combo.
local U=require('FootworkCoach/util')
local Core=require('FootworkCoach/core')
local M={};local R={};R.__index=R
local motion={qcf='236',qcb='214',dp='623',rdp='421',hcf='41236',hcb='63214',
    qcfx2='236236',qcbx2='214214'}
local prefix={['st.']='5',['s.']='5',['cr.']='2',['c.']='2',['b+']='4',['f+']='6',['d+']='2'}
local function text(v,n)return type(v)=='string'and #v>0 and #v<=n end
local function identity(v)return tostring(v or''):lower():gsub('[%s%p]','')end
local function array(t,limit)
    if type(t)~='table'or #t>limit then return false end
    local n=0;for k in pairs(t)do n=n+1;if type(k)~='number'or k%1~=0 or k<1 or k>#t then return false end end
    return n==#t
end
local function notation(v)
    if not text(v,128)then return end
    local s=v:upper():gsub('[%s+]','')
    if s=='DI'or s=='DRC'or s=='RAWDR'or s=='66'or s=='44'then return s end
    if s:match('^[LMH][PK]$')then return'5'..s end
    if s:match('^[1-9]+[LMH][PK]$')or s:match('^[1-9]+[PK][PK]$')or s:match('^[1-9]+[PK]$')
        or s:match('^[1-9]+[LMH][PK][LMH][PK]$')or s:match('^[1-9]+[PK][PK][PK]$')
        or s:match('^%[[1-9]%][1-9]+[LMH][PK]$')or s:match('^J%.[LMH][PK]$')then return s end
end
local function parse_token(raw)
    local s=raw:lower():gsub('%s+','')
    -- Parentheses can denote stocks, held variants, PC/CH, delay, or state.
    -- Preserve the original route for reading; do not strip the condition.
    if s:find('[()%[%]<>/]')then return nil,'conditional_or_alternate_input'end
    if s=='di'then return'DI',false end
    if s=='dr'then return nil,'drive_rush_kind_unspecified'end
    if s=='dash'then return'66',false end
    if s=='backdash'then return'44',false end
    if s:match('^[lmh][pk]$')then return'5'..s:upper(),true end
    for p,d in pairs(prefix)do
        if s:sub(1,#p)==p then return notation(d..s:sub(#p+1)),false end
    end
    local m,button=s:match('^([a-z0-9]+)%+([a-z]+)$')
    if m and motion[m]then return notation(motion[m]..button),false end
    return notation(s),false
end
function M.parse(input)
    if not text(input,2048)then return nil,'invalid_route_text'end
    local value=input:gsub('%s+[xX][xX]%s+','|xx|'):gsub(',','|link|')
    if value:find('xx')and not value:find('|xx|',1,true)then return nil,'unsupported_separator'end
    local out,separator={},nil
    for token in(value..'|'):gmatch('(.-)|')do
        if token=='xx'or token=='link'then separator=token
        else
            local n,bare=parse_token(token)
            if not n then return nil,bare or'unsupported_input'end
            out[#out+1]={notation=n,bare=bare==true,separator=separator,raw=token}
            separator=nil
        end
    end
    if #out<2 or #out>32 then return nil,'route_step_count'end
    return out
end
local function modern(action)
    if action.support=='classic_only'then return end
    if text(action.modern,256)then return action.modern end
    if text(action.motion,256)then return action.motion end
end
local function prepare_character(c)
    if type(c)~='table'or not text(c.name,128)or type(c.actions)~='table'then return end
    local out={name=c.name,notations={},target_inputs={},steps={classic={},modern={}}}
    local count=0
    for id,a in pairs(c.actions)do
        count=count+1
        if count>10000 or type(id)~='string'or not id:match('^%d+$')or type(a)~='table'then return end
        local n=notation(a.classic)
        if n then
            out.notations[n]=out.notations[n]or{}
            out.notations[n][#out.notations[n]+1]={id=id,action=a}
        elseif type(a.classic)=='string'then
            local target=a.classic:upper():gsub('%s+',''):match('^>([LMH][PK])$')
            if target then out.target_inputs[target]=true end
        end
    end
    return out
end
function M.new(pack)
    local self=setmetatable({characters={},source_routes={},starters={},option_cache={},parsed=0,rejected=0,status='离线路线尚未载入'},R)
    if type(pack)~='table'or pack.runtime_verified~=false or not array(pack.routes,20000)
        or type(pack.commands)~='table'or type(pack.commands.characters)~='table'then return self end
    local by_name={};local nc=0
    for cid,c in pairs(pack.commands.characters)do
        nc=nc+1
        if nc>256 or type(cid)~='string'or not cid:match('^%d+$')then return self end
        local prepared=prepare_character(c)
        if prepared then
            local name=identity(c.name)
            -- Two catalogue IDs with the same name are ambiguous, not aliases.
            if by_name[name]~=nil then by_name[name]=false else by_name[name]=cid end
            self.characters[cid]=prepared
        end
    end
    for _,route in ipairs(pack.routes)do
        if type(route)=='table'and text(route.id,128)and text(route.character,128)and text(route.input,2048)
            and route.status=='source_candidate'and route.runtime_verified==false and route.executable==false
            and text(route.category,256)and type(route.notes)=='string'and #route.notes<=8192 then
            local cid=by_name[identity(route.character)]
            local tokens=M.parse(route.input)
            local c=cid and self.characters[cid]
            local valid=type(c)=='table'and tokens~=nil
            if valid then for _,token in ipairs(tokens)do
                if not c.notations[token.notation]then valid=false;break end
                -- Bare "xx HP" may be a target-combo continuation (>HP), not
                -- standing HP. Refuse to choose between those engine actions.
                if token.bare and token.separator=='xx'and c.target_inputs[token.notation:sub(2)]then valid=false;break end
            end end
            if valid then
                self.source_routes[cid]=self.source_routes[cid]or{}
                local entry={route=U.copy(route),tokens=tokens}
                self.source_routes[cid][#self.source_routes[cid]+1]=entry
                self.starters[cid]=self.starters[cid]or{}
                for _,initial in ipairs(c.notations[tokens[1].notation])do
                    local entries=self.starters[cid][initial.id]
                    if not entries then entries={};self.starters[cid][initial.id]=entries end
                    entries[#entries+1]=entry
                end
                self.parsed=self.parsed+1
            else self.rejected=self.rejected+1 end
        else self.rejected=self.rejected+1 end
    end
    self.status='可观测来源路线 '..self.parsed..'；未解析 '..self.rejected..'（仍可阅读原文）'
    return self
end
local function action_step(c,token,style)
    local cached=c.steps[style][token.notation]
    if cached then return cached.step,cached.display end
    if cached==false then return end
    local rows=c.notations[token.notation];if not rows then return end
    local ids,display,seen={},{},{}
    for _,row in ipairs(rows)do
        local command=style=='classic'and token.notation or modern(row.action)
        if command then
            ids[row.id]=true
            if not seen[command]then seen[command]=true;display[#display+1]=command end
        end
    end
    if not next(ids)then c.steps[style][token.notation]=false;return end
    table.sort(display)
    local step={actions=ids,source_notation=token.notation};local label=table.concat(display,' / ')
    c.steps[style][token.notation]={step=step,display=label}
    return step,label
end
function R:options(character,style,starter_action)
    if(style~='classic'and style~='modern')or not U.finite(character)or character%1~=0
        or not U.finite(starter_action)or starter_action%1~=0 then return{}end
    local cid=tostring(character);local c=self.characters[cid];if not c then return{}end
    local aid=tostring(starter_action)
    self.option_cache[cid]=self.option_cache[cid]or{classic={},modern={}}
    local cache=self.option_cache[cid][style]
    if cache[aid]then return U.copy(cache[aid])end
    local out,seen={},{}
    -- The complete catalogue is indexed at pack load. Only routes beginning
    -- with this actual action are considered, once per control style.
    for _,entry in ipairs(self.starters[cid]and self.starters[cid][aid]or{})do
        local initial=action_step(c,entry.tokens[1],style)
        if initial and initial.actions[aid]then
            local steps,commands={},{};local valid=true
            for i=2,#entry.tokens do
                local s,display=action_step(c,entry.tokens[i],style)
                if not s then valid=false;break end
                steps[#steps+1]=s;commands[#commands+1]=display
            end
            if valid and not seen[entry.route.id]then
                local r=entry.route;seen[r.id]=true
                out[#out+1]={id='route:'..r.id,title=r.input,command=table.concat(commands,' → '),
                    condition='来源条件：'..r.category..'；'..(r.notes~=''and r.notes or'无额外原文注记')..
                        '。已命中首招，继续观察动作；库存、站蹲、取消与距离仍需核对',
                    certainty='conditional_reference',source='fat_combo_reference',source_revision=r.source_revision,
                    steps=steps,starter_action=starter_action,source_input=r.input,
                    runtime_verified=false,executable=false,timing_known=false,source_only=true,requires_context_test=true,
                    feasibility={status='unknown',summary='后续距离与取消待测',
                        reason='首招命中不代表后续全部成立；需要逐响应的本机距离、状态、资源与输入测试'}}
            end
        end
    end
    table.sort(out,function(a,b)
        if #a.steps~=#b.steps then return #a.steps<#b.steps end
        return a.id<b.id
    end)
    -- The lesson state has a bounded option set. Drop long routes before short
    -- ones; never silently truncate individual follow-up sequences.
    while #out>32 do table.remove(out)end
    cache[aid]=out
    return U.copy(out)
end
function R:confirm(s,side)
    if not Core.allowed(s and s.context)or not s.players or(side~=1 and side~=2)or not s.players[side]then return{}end
    local me=s.players[side]
    return self:options(me.character,me.style,me.action_id)
end
M.notation=notation
return M
