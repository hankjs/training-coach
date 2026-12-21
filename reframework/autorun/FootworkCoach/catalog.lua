-- Display evidence only. A command ID/name is not a validated counter or input plan.
local M={}
function M.lookup(data,character,action,style)
    local c=data and data.characters and data.characters[tostring(character)]
    local a=c and c.actions[tostring(action)]
    if not a then return nil end
    if style~="classic"and style~="modern"then return nil end
    local v=style=="modern"and(a.modern or a.motion)or a.classic
    if style=="modern"and a.support=="classic_only"then v=nil end
    return {character=c.name,command=v or "来源未列此控制方式指令",motion=a.motion,
        simple=a.modern,support=a.support,status="source_candidate",
        source_revision=data.source_revision,runtime_verified=false}
end
return M
