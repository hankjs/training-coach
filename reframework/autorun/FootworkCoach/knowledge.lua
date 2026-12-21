-- Pure local data reader. Source routes are references, never executable inputs.
local Reference=require("FootworkCoach/reference")
local M={};local K={};K.__index=K
local function name(s)return string.lower(tostring(s or "")):gsub("[^%w]","")end
function M.new(load)
    return setmetatable({load=load,index=1,move_index=1,follow_action=true,reference_selection={own=0,opponent=0},status="尚未加载离线资料"},K)
end
function K:reload()
    local ok,p=pcall(self.load,"FootworkCoach/knowledge_pack.json")
    if not ok or type(p)~="table"or p.schema~="footwork-coach.knowledge.v1"or type(p.routes)~="table"
        or type(p.commands)~="table"or type(p.commands.characters)~="table"or type(p.coverage)~="table"or p.runtime_verified~=false then
        self.status="新资料不可用，继续使用已加载资料";return false
    end
    if #p.routes>20000 then self.status="资料条数超出限制，保留已有资料";return false end
    for _,r in ipairs(p.routes)do
        if type(r.character)~="string"or type(r.input)~="string"or type(r.notes)~="string"
            or r.executable~=false or r.runtime_verified~=false or r.status~="source_candidate"then
            self.status="资料格式不受支持，保留已有资料";return false
        end
    end
    local reference
    if p.curriculum~=nil then
        reference=Reference.new(p.curriculum)
        if not reference then self.status="角色资料未通过检查，保留已有资料";return false end
    end
    self.pack=p;self.reference=reference;self.index=1;self.move_index=1;self.reference_selection={own=0,opponent=0}
    self.follow_action=true;self.status="离线资料已加载";return true
end
function K:ensure()if not self.tried then self.tried=true;self:reload()end;return self.pack end
function K:poll(now)
    now=now or os.time()
    if self.checked_at and now-self.checked_at<5 then return false end
    self.checked_at=now
    local ok,s=pcall(self.load,"FootworkCoach/update_status.json")
    if not ok or type(s)~="table"or s.schema~="footwork-coach.update.v1"then return false end
    self.update=s
    if s.phase=="success"and type(s.generation)=="string"and #s.generation==64 and s.generation~=self.generation then
        if self:reload()then self.generation=s.generation;return true end
    end
    return false
end
function K:update_text()
    local s=self.update
    if not s then return"使用内置离线资料"end
    if s.phase=="idle"then return"使用内置离线资料；尚未后台更新"end
    if s.phase=="updating"then return"后台更新资料中；继续使用离线资料"end
    if s.phase=="error"then return"后台更新失败；继续使用离线资料"end
    if s.phase=="success"and self.generation==s.generation then return"后台资料更新已加载"end
    return"新资料未通过检查；继续使用已有资料"
end
function K:summary()
    local p=self:ensure();if not p then return self.status end
    local c=p.coverage
    return tostring(c.moves).." 条招式 / "..tostring(c.commands).." 条指令 / "..tostring(c.routes).." 条路线参考"
end
function K:times()
    local p=self:ensure();if not p then return self.status end
    local function short(v)return v and tostring(v):sub(1,19):gsub("T"," ")or"未知"end
    return "下载 "..short(p.downloaded_at).." | 前次 "..short(p.previous_downloaded_at).." UTC"
end
function K:candidates(character,topic)
    local p=self:ensure();if not p then return{}end
    local c=self.reference and self.reference:character(character)or p.commands.characters[tostring(character)];if not c then return{}end
    local out={}
    for _,r in ipairs(p.routes)do if name(r.character)==name(c.name)then out[#out+1]=r end end
    -- Topic keywords only prioritize display. They do not establish a response
    -- window, cancelability, range or runtime compatibility.
    local keys=({punish={"punish"},whiff_punish={"whiff","punish"},anti_air={"anti.air"},
        confirm={"confirm","light"},corner={"corner"},resource={"meterless"}})[topic]or{}
    local function score(r)
        local s=string.lower(r.category.." "..r.notes);local value=0
        for _,k in ipairs(keys)do if s:find(k)then value=value+1 end end
        return value
    end
    table.sort(out,function(a,b)local x,y=score(a),score(b);if x~=y then return x>y end;return a.id<b.id end)
    return out
end
function K:select(delta,character,topic)
    local rows=self:candidates(character,topic)
    self.index=math.max(1,math.min(#rows,self.index+delta));return self.index
end
function K:route(character,topic)
    local rows=self:candidates(character,topic)
    self.index=math.max(1,math.min(#rows,self.index))
    return rows[self.index],#rows,self.index
end
function K:text(character,topic)
    local r,count,index=self:route(character,topic)
    if not r then return"当前角色暂无路线参考；保留手工录制方案"end
    return index.."/"..count.." | "..r.character.." / "..r.category.." | "..r.input
end
function K:details(character,topic)
    local r=self:route(character,topic);if not r then return"无匹配资料"end
    return "条件原文："..r.notes.." | 来源伤害 "..tostring(r.damage or"未知").." / Drive "..tostring(r.drive or"未知")..
        " / Super "..tostring(r.super or"未知").." | FAT "..r.source_revision.." | 经典指令参考；本机未验证，需本人录制演示"
end
function K:reference_choices()
    self:ensure();local out={"跟随当前玩家"}
    if self.reference then for _,v in ipairs(self.reference.names)do out[#out+1]=v end end
    return out
end
function K:select_character(role,index)
    if role~="own"and role~="opponent"then return false end
    self:ensure();local max=self.reference and #self.reference.names or 0
    if type(index)~="number"or index%1~=0 or index<1 or index>max+1 then return false end
    self.reference_selection[role]=index-1;self.index=1;self.move_index=1
    if role=="opponent"then self.follow_action=index==1 end
    return true
end
function K:reference_character(role,s,side)
    self:ensure();if not self.reference then return nil,nil,"资料包没有全角色索引"end
    local selected=self.reference_selection[role]or 0
    if selected>0 then
        local key=self.reference.data.order[selected]
        return self.reference:character(key)
    end
    local p=s and s.players and s.players[role=="own"and side or 3-side]
    if not p then return nil,nil,"等待玩家资料"end
    local c,key=self.reference:character(p.character)
    if not c then return nil,nil,"当前角色 ID 尚未对应；可手动浏览角色资料"end
    return c,key
end
function K:reference_move(s,side)
    local c,key,why=self:reference_character("opponent",s,side)
    if not c then return nil,why end
    if self.follow_action then
        local p=s and s.players and s.players[3-side]
        local live=p and self.reference:character(p.character)
        if not p or live~=c then return nil,"所选资料角色与当前对方不同；请手动选择招式"end
        local rows,reason=self.reference:recognize(p.character,p.action_id,p.style)
        if #rows==1 then return rows[1],"按指令连接的识别候选；本机未核对"end
        return nil,reason=="ambiguous_variants"and"同一动作存在多状态或变体；请手动选择"or"当前动作未连接帧表；可手动浏览招式"
    end
    self.move_index=math.max(1,math.min(#c.moves,self.move_index))
    return c.moves[self.move_index],"资料浏览；不是当前动作的确认识别"
end
function K:select_move(delta,s,side)
    local c=self:reference_character("opponent",s,side);if not c then return end
    if self.follow_action then
        local current=self:reference_move(s,side)
        if current then for i,row in ipairs(c.moves)do if current.id==row.id then self.move_index=i;break end end end
    end
    self.follow_action=false;self.move_index=math.max(1,math.min(#c.moves,self.move_index+delta))
end
function K:move_text(s,side)
    local row,why=self:reference_move(s,side)
    return row and self.reference:describe(row)or why
end
function K:move_details(s,side)
    local row,why=self:reference_move(s,side);if not row then return why end
    local notes=type(row.notes)=="table"and table.concat(row.notes,"; ")or tostring(row.notes or"")
    return why.." | 收招 "..tostring(row.raw_recovery or"未知").." / 来源距离 "..tostring(row.raw_range or"未知")..
        "（未换算游戏单位） | "..notes:sub(1,1200)
end
function K:response_text(s,side)
    local own,key,why=self:reference_character("own",s,side);if not own then return why end
    local row,reason=self:reference_move(s,side);if not row then return reason end
    local style=s and s.players and s.players[side]and s.players[side].style
    local result=self.reference:responses(key,row,style)
    local out={result.reason}
    for i=1,math.min(3,#result.rows)do
        local r=result.rows[i];out[#out+1]=(style=="modern"and(r.modern or table.concat(r.modern_routes or{}," / "))or r.notation or r.name).."："..r.startup.."F"
    end
    return table.concat(out," | ")
end
function K:response_details()
    return"按来源基础帧差筛选普通技；距离、接触帧、取消、状态、绿冲和 Burnout 修正均需核对。缺少或冲突的现代路线不进入快捷候选。候选不生成输入；演示仍用本人录制。"
end
function K:source_text()
    local p=self:ensure();if not p then return self.status end
    local s=p.sources or{};local fat=s.fat or{};local cmd=s.sf6_tools or{}
    return"帧表更新 "..tostring(fat.updated_at or"未知"):sub(1,10).." / 动作目录更新 "..tostring(cmd.updated_at or"未知"):sub(1,10).."；本机版本未核对"
end
return M
