-- Explicit, one-side FAB reference capture. No callbacks or retained native pointers.
local Core=require('FootworkCoach/core')
local Export={}
local Job={}
Job.__index=Job

local function integer(x,limit)
    assert(type(x)=='number' and x>=0 and x<=limit and x%1==0,'invalid index or collection size '..tostring(x))
    return x
end
local function count(list)
    return integer(list:call('get_Count()'),4096)
end
local function dictionary(dict,visit)
    local n=count(dict)
    if n==0 then return end
    local entries=dict._entries
    local used=integer(dict._count,16384)
    assert(used<=entries:get_size(),'bad dictionary capacity')
    local seen={}
    for i=0,used-1 do
        local entry=entries[i]
        if entry and entry.value and entry.hashCode>=0 then
            local id=integer(entry.key,1000000)
            assert(not seen[id],'duplicate dictionary key')
            seen[id]=true
            visit(id,entry.value)
            n=n-1
        end
    end
    assert(n==0,'dictionary count mismatch')
end
local function scalar(v,label)
    if type(v)=='boolean' then return v end
    if type(v)=='number' and math.abs(v)<math.huge then return v end
    error('non-scalar FAB value '..tostring(label)..' '..tostring(v))
end
local function fields(obj,names)
    local out={}
    for name in names:gmatch('%S+') do
        local v=obj[name]
        if v~=nil then out[name]=scalar(v,name) end
    end
    return out
end
local function frames(k,name)
    local v=k['_'..name] or k[name]
    if v==nil then v=k:call('get_'..name..'()') end
    return scalar(v,name)
end
local function boxes(list)
    local ids={}
    for i=0,integer(list:get_size(),256)-1 do
        local v=list[i]
        if type(v)~='number' then
            local kind=v:get_type_definition():get_name()
            assert(kind=='Int32' or kind=='UInt32','unexpected box type '..kind)
            v=tonumber(v:call('ToString()'))
        end
        assert(v and v%1==0 and v>=-2147483648 and v<=4294967295,'invalid raw box value'); ids[i+1]=v
    end
    return ids
end
local function key_data(k,name)
    local f=fields(k,'Condition CollisionType HitID GuardBit KindFlag SteerFG PlaceFG AttackDataListIndex TypeFlag Immune AtemiDataListIndex _RectHurtId _RectHurtThrowId TriggerGroup ConditionFlag Action ActionId')
    for _,field in ipairs({'RootOffset'}) do
        local v=k[field]
        if type(v)=='number' then f[field]=scalar(v) elseif v then f[field]={X=scalar(v.X,field..'X'),Y=scalar(v.Y,field..'Y')} end
    end
    for _,field in ipairs({'_ValidStyle','BoxList','HeadList','BodyList','LegList','ThrowList'}) do
        local list=k[field]
        if list then f[field]=boxes(list) end
    end
    if name=='AttackCollisionKey' then
        assert(f.CollisionType and f.AttackDataListIndex and f.RootOffset and f.BoxList,'missing attack fields')
    elseif name=='DamageCollisionKey' then
        assert(f.RootOffset and (f.BodyList or f.HeadList or f.LegList or f.ThrowList),'missing hurt fields')
    end
    return f
end
local function action(job,act,id)
    assert(act.ActionID==id,'action id mismatch')
    local a={action_id=id,keys={},action_frame=fields(act.ActionFrame,'MainFrame FollowFrame MarginFrame')}
    assert(a.action_frame.MainFrame,'missing MainFrame')
    local groups=act.Keys
    for i=0,integer(count(groups),256)-1 do
        local list=groups[i]
        if list then
            for j=0,count(list)-1 do
                job:consume()
                local k=list[j]
                local name=k:get_type_definition():get_name()
                if name:match('CollisionKey$') or name=='TriggerKey' or name=='BranchKey' or name=='ShotKey' then
                    a.keys[#a.keys+1]={type=name,group_index=i,source_index=j,
                        start_frame=frames(k,'StartFrame'),end_frame=frames(k,'EndFrame'),
                        fields_raw=key_data(k,name)}
                else
                    local skipped=job.data.unread_keys
                    skipped[name]=(skipped[name] or 0)+1
                end
            end
        end
    end
    return a
end
function Job:consume()
    self.remaining=self.remaining-1
    assert(self.remaining>=0,'item budget exceeded')
end
local function address(obj)
    local v=obj:get_address()
    assert(type(v)=='number' and v>0,'missing identity')
    return tostring(v)
end
function Job:check()
    local o=self.options
    assert(type(o.build_label)=='string' and o.build_label:match('^steam%-build:%d+$'),'unverified build')
    local s=o.adapter:input_snapshot()
    assert(Core.allowed(s.context) and s.context.mode==2,'local training required')
    assert(s.build_label==o.build_label and tonumber(s.battle_instance) and s.battle_instance>0,'build or battle missing')
    local td=o.sdk.find_type_definition('gBattle')
    local player=td:get_field('Player'):get_data(nil)
    local resources=td:get_field('Resource'):get_data(nil).Data
    local d=resources[o.side-1]
    if o.common then
        assert(resources:get_size()==7 and resources[6] and resources[6].FAB,'unsupported common layout')
        d=resources[6]
        assert(address(d)~=address(resources[0]) and address(d)~=address(resources[1]),'common alias')
    end
    local fab=d.FAB
    local styles={}
    dictionary(fab.StyleDict,function(id) styles[#styles+1]=id end)
    table.sort(styles)
    local selected=styles[o.style_index]
    assert(selected,'missing FAB style')
    local actions=fab.StyleDict[selected].ActionList
    local rects=d.Rect.RectList
    local ids={o.build_label,s.battle_instance,address(d),address(fab),address(actions),address(rects),count(actions),o.side,table.concat(styles,','),selected}
    local players={}
    for i=1,2 do
        local p=s.players[i]
        local style=o.adapter:control_style(i-1)
        assert((style=='classic' or style=='modern') and p.style==style and
            player.mPlayerType[i-1].mValue==integer(p.character,999),'player mismatch')
        players[i]={character=p.character,style=style}
        ids[#ids+1]=table.concat({address(player.mcPlayer[i-1]),p.character,style},'/')
    end
    local target=players[o.side]
    assert(target.character==o.character_id and target.style==o.control_style,'target mismatch')
    local identity=table.concat(ids,'|')
    assert(not self.identity or self.identity==identity,'resource or battle changed')
    if not self.identity then
        self.identity=identity
        local r=self.data
        r.players,r.battle_instance,r.identity=players,s.battle_instance,identity
        r.native_capture_observed=true
        r.mode,r.source_frame,r.sample_time=s.context.mode,s.source_frame,os.time()
        r.action_count=count(actions)
        r.style_count=#styles
        r.fab_style_id=selected
        r.style_ids=styles
        r.resource_index=o.common and 6 or o.side-1
        r.source=('gBattle.Resource.Data[%d].FAB.StyleDict[%d].ActionList'):format(r.resource_index,selected)
    end
    return actions,rects
end
function Job:index(actions,rects)
    local r=self.data
    local ids={}
    dictionary(actions,function(id)
        if id>=self.options.first and id<=self.options.last then ids[#ids+1]=id end
    end)
    assert(#ids>0 or r.action_count==0,'no matching actions')
    table.sort(ids)
    self.ids=ids
    r.selected_count=#ids
    for i=0,integer(rects:get_size(),128)-1 do
        dictionary(rects[i],function(id,v)
            self:consume()
            r.rects[#r.rects+1]={rect_list_id=i,rect_id=id,OffsetX=scalar(v.OffsetX),
                OffsetY=scalar(v.OffsetY),SizeX=scalar(v.SizeX),SizeY=scalar(v.SizeY)}
        end)
    end
    r.rect_list_count=rects:get_size()
    r.rect_count=#r.rects
    assert(#r.rects>0 or r.common or r.fab_style_id~=0,'empty rect table')
end
function Job:step(limit)
    local r=self.data
    if r.complete or #r.errors>0 then return r.complete end
    local ok,err=pcall(function()
        assert(integer(limit or 8,32)>0,'empty batch')
        local actions,rects=self:check()
        if not self.ids then self:index(actions,rects) end
        for i=#r.actions+1,math.min(#r.actions+(limit or 8),#self.ids) do
            local id=self.ids[i]
            r.actions[i]=action(self,actions[id],id)
        end
        r.complete=#r.actions==#self.ids
    end)
    if not ok then r.errors[1]=tostring(err) end
    return r.complete
end
function Job:report() return self.data end
function Export.new(o)
    assert(o.side==1 or o.side==2,'invalid side')
    local first,last=integer(o.first or 0,1000000),integer(o.last or 1000000,1000000)
    local opts={style_index=integer(o.style_index or 1,128),common=o.common==true,adapter=o.adapter,sdk=o.sdk,side=o.side,build_label=o.build_label,
        character_id=o.character_id,control_style=o.control_style,first=first,last=last}
    return setmetatable({options=opts,remaining=200000,data={
        schema='footwork.move_geometry.v1',exporter_version=2,build_label=o.build_label,
        side=o.side,common=opts.common,first=first,last=last,
        evidence_level='reference',native_capture_observed=false,runtime_verified=false,counter_verified=false,
        complete=false,errors={},actions={},rects={},unread_keys={},end_semantics='unknown',
        warnings={'selected actions only','no trajectory, hit data or trigger resolution','HitOffset omitted; rect mapping unverified'}
    }},Job)
end
function Export.write(job)
    local r=job.data
    local ok,result=pcall(function()
        assert(r.complete and not job.written,'incomplete or already written')
        job:check()
        local path=('FootworkCoach/native_moves/%s-p%d-%d-%s-r%d-s%d-%d-%d-%d.json'):format(
            r.build_label:match('%d+$'),r.side,job.options.character_id,job.options.control_style,r.resource_index,r.fab_style_id,r.first,r.last,r.sample_time)
        assert(#json.dump_string(r)<=33554432,'byte budget exceeded')
        for _,existing in ipairs(fs.glob('.*native_moves.*json')) do
            assert(existing:gsub('\\','/'):lower()~=path:lower(),'file exists')
        end
        job:check()
        assert(json.dump_file(path,r)~=false and json.load_file(path).identity==r.identity,'write failed')
        job.written=true
        return path
    end)
    if ok then return result end
    return nil,tostring(result)
end
return Export
