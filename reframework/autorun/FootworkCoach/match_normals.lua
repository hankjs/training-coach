-- Single ordinary-attack candidates for the purchased roster outside Ingrid.
-- Classic data describes a measured training onset and first strike shape.
-- Prefer the native Modern first strike over the source-reference fallback.
local U=require('FootworkCoach/util')
local Data=require('FootworkCoach/match_normal_data')
local Ranked=require('FootworkCoach/match_ranked_data')
local M={}
local classic={[16]='LP',[32]='MP',[64]='HP',[128]='LK',[256]='MK',[512]='HK'}
local modern={[16]='弱',[128]='中',[256]='强'}
local function command(mask,names)
    local button=mask-mask%16
    return {mask,(mask%16==2 and '2+' or '')..names[button]}
end
-- Build the immutable command tables once, not during the input callback.
for _,rows in pairs(Data.characters)do
    for _,row in ipairs(rows)do
        row.classic=command(row[1],classic)
        if row[4]~=0 then
            row.modern=command(row[4],modern)
            row.modern.measured=row[6]~=nil
        end
        row.crouch=row[1]%16==2
    end
end
function M.rows(me,build)
    if me.style=='classic' or me.style=='modern' then
        return Data.characters[me.character]
    end
end
function M.known(character)
    return character==32 or Data.characters[character]~=nil
end
local function overlaps(box,hurt,me)
    local left,right=me.x+box[1],me.x+box[2]
    if not me.facing_right then left,right=me.x-box[2],me.x-box[1]end
    return left<hurt.right and hurt.left<right and me.y+box[3]<hurt.top and hurt.bottom<me.y+box[4]
end
function M.gap(me,other)
    local boxes=other.boxes
    if not boxes or boxes.complete~=true or boxes.errors~=0 or type(boxes.hurt)~='table' or #boxes.hurt==0 then return nil end
    local gap=math.huge
    for _,hurt in ipairs(boxes.hurt)do
        if type(hurt)~='table' or not U.finite(hurt.left) or not U.finite(hurt.right) or not U.finite(hurt.bottom)
            or not U.finite(hurt.top) or hurt.left>=hurt.right or hurt.bottom>=hurt.top then return nil end
        gap=math.min(gap,me.facing_right and hurt.left-me.x or me.x-hurt.right)
    end
    return gap
end
-- Compare the archived first-active rectangles with the present hurt boxes.
-- The target's future position, hurt shape and the real input delay can differ.
-- Frequency only resolves ties between already reachable, equally fast normals.
-- Drop stale priors when training mappings are regenerated for another build.
function M.reachable(row,me,other,window)
    if row.crouch~=(me.state_name=='SIT' or me.state_name=='DUCK_WALK') then return end
    local modern=me.style=='modern'
    local native=modern and row[6]
    if modern and not native then return end
    local startup=native and native[2] or row[3]
    if startup>window then return end
    for _,box in ipairs(native and native[3] or row[5])do
        for _,hurt in ipairs(other.boxes.hurt)do
            if overlaps(box,hurt,me)then return startup end
        end
    end
end
function M.select(rows,me,other,window,scene)
    local gap=M.gap(me,other)
    if not gap then return nil end
    local boxes,furthest=other.boxes,0
    local crouch=me.state_name=='SIT' or me.state_name=='DUCK_WALK'
    local priors=Ranked.build==Data.build and Ranked.characters[me.character]
    local weights=priors and priors[me.style] and priors[me.style][scene]
    local best,chosen,score,tied
    score=0
    for _,row in ipairs(rows)do
        local candidate=row[me.style]
        local native=me.style=='modern' and row[6]
        local startup=native and native[2] or row[3]
        if candidate and row.crouch==crouch and (not window or startup<=window)then
            for _,box in ipairs(native and native[3] or row[5])do
                furthest=math.max(furthest,box[2])
                if not best or startup<=best then
                    for _,hurt in ipairs(boxes.hurt)do
                        if overlaps(box,hurt,me)then
                            local count=(weights and (me.style=='classic' or native) and weights[candidate[1]]) or 0
                            if not best or startup<best then
                                best,chosen,score,tied=startup,candidate,count,false
                            elseif count>score then
                                chosen,score,tied=candidate,count,true
                            end
                            break
                        end
                    end
                end
            end
        end
    end
    return chosen,best,gap>furthest and furthest>0,tied
end
return M
