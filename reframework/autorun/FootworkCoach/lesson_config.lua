-- Live-coach preferences are separate from the rejected 0.3 workflow.
local M={}
function M.environment(value)
    if type(value)=='table'and value.schema=='footwork-coach.install-environment.v1'
        and type(value.steam_build_id)=='string'and value.steam_build_id:match('^%d+$')
        and #value.steam_build_id<=32 then return'steam-build:'..value.steam_build_id end
end
function M.defaults()
    return{schema=2,mode='practice',side=0,device=1,live_lessons=true,enabled=false,
        topics={whiff=true,punish=true,spacing=true,air=true,impact=true,dash=true,confirm=true,pressure=true,resource=true,projectile=true},
        p1_style='unknown',p2_style='unknown',build_label='unverified',ranges={},drive_max={},lessons={}}
end
function M.load(value)
    local out=M.defaults()
    if type(value)~='table'or value.schema~=2 then return out end
    if value.mode=='coach'or value.mode=='practice'then out.mode=value.mode end
    if value.side==0 or value.side==1 or value.side==2 then out.side=value.side end
    if type(value.device)=='number'and value.device%1==0 and value.device>=1 and value.device<=4 then out.device=value.device end
    if type(value.topics)=='table'then for k in pairs(out.topics)do out.topics[k]=value.topics[k]==true end end
    for _,k in ipairs({'p1_style','p2_style'})do
        if value[k]=='classic'or value[k]=='modern'then out[k]=value[k]end
    end
    if type(value.build_label)=='string'and #value.build_label<=128 then out.build_label=value.build_label end
    -- Calibration is deliberately imported only by a separate, validated data
    -- path; arbitrary saved tables must not grant verified execution capability.
    return out
end
return M
