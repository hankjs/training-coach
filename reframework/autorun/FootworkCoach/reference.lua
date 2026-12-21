-- All-character reference queries. No SDK, network, input synthesis or profile
-- promotion. Frame arithmetic only filters candidates under stated conditions.
local U=require("FootworkCoach/util")
local M={};local R={};R.__index=R
local function count(t)local n=0;for _ in pairs(t)do n=n+1 end;return n end
local function text(v,limit)return type(v)=="string"and #v>0 and #v<=(limit or 768)end
function M.new(data)
    if type(data)~="table"or data.schema~="footwork-coach.curriculum.v1"or data.runtime_verified~=false
        or data.executable~=false or type(data.characters)~="table"or type(data.by_id)~="table"
        or type(data.order)~="table"or #data.order>256 then return nil,"invalid_curriculum"end
    local self=setmetatable({data=data,moves={},unique_actions={},names={}},R);local total,seen=0,{}
    for _,key in ipairs(data.order)do
        local c=data.characters[key]
        if not text(key,128)or seen[key]or type(c)~="table"or not text(c.name,128)
            or type(c.moves)~="table"or #c.moves>2000 or type(c.action_links)~="table"
            or count(c.action_links)>10000 then return nil,"invalid_character"end
        seen[key]=true;self.names[#self.names+1]=c.name;self.moves[key]={};self.unique_actions[key]={}
        for _,row in ipairs(c.moves)do
            total=total+1
            if total>30000 or type(row)~="table"or not text(row.id,128)or not text(row.name)
                or self.moves[key][row.id]or row.runtime_verified~=false or row.executable~=false
                or (row.startup~=nil and not U.finite(row.startup))
                or (row.on_block~=nil and not U.finite(row.on_block))then return nil,"invalid_move_reference"end
            self.moves[key][row.id]=row
        end
        for aid,link in pairs(c.action_links)do
            if not tostring(aid):match("^%d+$")or type(link)~="table"or type(link.moves)~="table"
                or #link.moves<1 or #link.moves>2000 or link.runtime_verified~=false then return nil,"invalid_action_link"end
            for _,id in ipairs(link.moves)do if not self.moves[key][id]then return nil,"unresolved_move_link"end end
            if #link.moves==1 then self.unique_actions[key][tostring(aid)]=self.moves[key][link.moves[1]]end
        end
    end
    if count(data.characters)~=#data.order then return nil,"unindexed_character"end
    for cid,key in pairs(data.by_id)do
        local c=data.characters[key]
        if not tostring(cid):match("^%d+$")or not c or tostring(c.character_id)~=tostring(cid)then return nil,"invalid_character_id"end
    end
    return self
end
function R:character(value)
    local key=type(value)=="string"and self.data.characters[value]and value or self.data.by_id[tostring(value)]
    return key and self.data.characters[key],key
end
-- A simulation-frame query must not allocate a recognition result array. This
-- shares the immutable source row and preserves ambiguity/unknown controls.
function R:unique(character,action,style)
    if style~="classic"and style~="modern"then return end
    local _,key=self:character(character)
    return key and self.unique_actions[key][tostring(action)]or nil
end
function R:recognize(character,action,style)
    local c,key=self:character(character);if not c then return{},"character_unmapped"end
    if style~="classic"and style~="modern"then return{},"control_style_unknown"end
    local link=c.action_links[tostring(action)];if not link then return{},"action_unmapped"end
    local out={};for _,id in ipairs(link.moves)do out[#out+1]=self.moves[key][id]end
    return out,#out==1 and"source_candidate"or"ambiguous_variants"
end
function R:responses(character,blocked,style)
    local c=self:character(character)
    local result={rows={},executable=false,runtime_verified=false,basis="source_base_on_block",
        conditions={"来源与本机版本相符","已选对角色状态和招式变体","不是绿冲或 Burnout 等修正后的帧差",
                    "对方未取消或派生","我方可行动且招式够得着","站蹲、空中与无敌条件适用"}}
    if not c then result.reason="我方资料角色未对应";return result end
    if style~="classic"and style~="modern"then result.reason="控制方式未知";return result end
    if type(blocked)~="table"or not U.finite(blocked.on_block)or blocked.on_block%1~=0 then
        result.reason="被防帧差有条件或未知；先在本机测量";return result
    end
    if blocked.on_block>=0 then result.reason="来源基准帧差不提供防后确反窗口；先比较防守与走位";return result end
    result.window=-blocked.on_block
    for _,r in ipairs(c.moves)do
        if r.group=="normal"and r.ground_normal==true and U.finite(r.startup)and r.startup%1==0
            and r.startup>0 and r.startup<=result.window
            and(style=="classic"or r.modern_status=="listed")then
            result.rows[#result.rows+1]=r
        end
    end
    table.sort(result.rows,function(a,b)if a.startup~=b.startup then return a.startup<b.startup end;return a.id<b.id end)
    result.reason=#result.rows>0 and"仅发生帧满足来源基准窗口，需逐项复测"or"未列出满足条件的基础地面普通技；查看其他本机方案"
    return result
end
function R:describe(row)
    if not row then return"尚未选择招式参考"end
    local modern=({listed="来源有现代路线",unlisted="来源未列现代路线",conflict="现代路线来源冲突",unknown="现代路线未知"})[row.modern_status]or"现代路线未知"
    return row.name.." ["..tostring(row.group).."] "..tostring(row.notation or"指令未知")..
        " | 发生 "..tostring(row.raw_startup or"未知").." / 被防 "..tostring(row.raw_on_block or"未知").." | "..modern
end
return M
