-- Conservative notation compiler. Input recipes are attempts, never proof of a
-- match-up counter. Unsupported holds, alternatives and follow-ups stay absent.
local M={}
local directions={['1']=10,['2']=2,['3']=6,['4']=8,['5']=0,['6']=4,['7']=9,['8']=1,['9']=5}
local buttons={LP=16,MP=32,HP=64,LK=128,MK=256,HK=512,PP=48,KK=384,PPP=112,KKK=896}
local function recipe(steps,notation,source)
    return{steps=steps,source=source or'notation_reference',runtime_verified=false,expected_notation=notation}
end
function M.classic(notation)
    if type(notation)~='string'then return end
    local v=notation:upper():gsub('[%s+]','')
    if v=='DI'then v='HPHK'elseif v=='THROW'then v='LPLK'elseif v=='DP'then v='MPMK'end
    -- Direction taps require a neutral edge between them. Holding forward for
    -- two frames is not the same input as 66. Never guess charge durations.
    if v=='66'or v=='44'then
        local d=directions[v:sub(1,1)]
        return recipe({{relative_mask=d,frames=1},{relative_mask=0,frames=1},
            {relative_mask=d,frames=1},{relative_mask=0,frames=1}},notation)
    end
    local direction,pair=v:match('^([1-9]?)([LMH]P[LMH]K)$')
    if pair then
        local p,k=pair:match('^([LMH]P)([LMH]K)$')
        if p and k and buttons[p]and buttons[k]then
            return recipe({{relative_mask=(directions[direction]or 0)+buttons[p]+buttons[k],frames=2},
                {relative_mask=0,frames=1}},notation)
        end
    end
    local motion,button=v:match('^([1-9]*)([LMH][PK])$')
    if not motion then motion,button=v:match('^([1-9]*)(PP)$')end
    if not motion then motion,button=v:match('^([1-9]*)(KK)$')end
    if not motion then motion,button=v:match('^([1-9]*)(PPP)$')end
    if not motion then motion,button=v:match('^([1-9]*)(KKK)$')end
    local representative
    if not motion then
        motion,button=v:match('^([1-9]*)([PK])$')
        if motion then representative='L'..button;button=representative end
    end
    if not motion or #motion>12 or not buttons[button]then return end
    if motion==''then motion='5'end
    local steps={}
    for i=1,#motion do
        if i>1 and motion:sub(i,i)==motion:sub(i-1,i-1)then steps[#steps+1]={relative_mask=0,frames=1}end
        steps[#steps+1]={relative_mask=directions[motion:sub(i,i)],frames=1}
    end
    steps[#steps].relative_mask=steps[#steps].relative_mask+buttons[button]
    steps[#steps].frames=2;steps[#steps+1]={relative_mask=0,frames=1}
    local out=recipe(steps,notation);out.representative_button=representative;return out
end
-- A display label is insufficient for Modern input synthesis. Only a direct
-- single-button structural route with no motion/hold/rebind ambiguity is
-- accepted. Assist recipes and unknown raw direction encodings stay absent.
function M.modern(routes)
    if type(routes)~='table'or #routes>64 then return end
    local candidate,key
    for _,r in ipairs(routes)do
        if type(r)=='table'and r.profile=='sprt'and r.direct_evidence==true
            and r.confidence=='direct_structural'and type(r.raw_direction_inputs)=='table'
            and next(r.raw_direction_inputs)==nil and r.inherited~=true and r.rebound~=true
            and r.source=='bcm_profile'and r.raw_button_condition==16416
            and(r.raw_dc_exc_flags==0 or r.raw_dc_exc_flags==2)and r.raw_ng_key_flags==512
            and r.inheritance_evidence~=true and r.rebind_evidence~=true and r.assist_combo_evidence~=true
            and r.inherited_evidence~=true and r.rebind~=true and r.community~=true and r.community_evidence~=true
            and r.community_semantic_evidence~=true and r.runtime_common_evidence~=true and r.official_semantic_evidence~=true
            and r.charge_context_evidence~=true and r.super_shortcut_direction_evidence~=true then
            local b=r.raw_button_mask;local d=r.visible_direction
            if b==16 or b==32 or b==64 or b==128 or b==256 or b==512 then
                if d==nil or d==''then d='5'end
                -- These are the inspected neutral/crouch single-press forms.
                -- Other direction-exception flag combinations are unknown.
                if(d=='5'and r.raw_dc_exc_flags==0)or(d=='2'and r.raw_dc_exc_flags==2)then
                    local nextkey=tostring(d)..':'..b
                    if key and key~=nextkey then return end
                    key=nextkey;candidate=recipe({{relative_mask=directions[d]+b,frames=2},
                        {relative_mask=0,frames=1}},r.visible_button,'direct_structural_reference')
                end
            end
        end
    end
    return candidate
end
function M.direction(name,frames)
    local dir=({guard='back',crouch_guard='down_back',stop='neutral',forward='forward',back='back'})[name]
    if dir then return{steps={{dir=dir,frames=frames or 1}},source='basic_movement',runtime_verified=false}end
end
return M
