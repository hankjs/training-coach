-- Render only. Private-use characters keep icons atomic during UTF-8 line wrapping.
local M={}
local icons,keys={},{}
local function register(name,glyph,color)
    local token=string.char(238,128,128+#keys)
    keys[#keys+1]=name;icons[token]={glyph=glyph,color=color};icons[name]=token
end
local blue,yellow,red=0xfff2bc51,0xff51d8ff,0xff7264ff
for i=1,9 do register(tostring(i),tostring(i))end
register('弱','L',blue);register('中','M',yellow);register('强','H',red)
register('SP','S',0xffff9ee6);register('DI','D',0xff6c99ff);register('AUTO','A',0xffabeb66)
for _,kind in ipairs({'P','K'})do
    for strength,color in pairs({L=blue,M=yellow,H=red,['']=0xfff4f4f4})do register(strength..kind,kind,color)end
end
local mirror={['1']='3',['3']='1',['4']='6',['6']='4',['7']='9',['9']='7'}
local notation={['后']='4',['下后']='1',['前']='6',['下']='2',['上']='8',['上前']='9',['上后']='7'}
local function atom(s,right)
    local out={}
    while #s>0 do
        local key=s:match('^[1-9]')or s:match('^[LMH]?[PK]')or s:match('^AUTO')or s:match('^SP')or s:match('^DI')
        if not key then return nil end
        out[#out+1]=icons[(not right and mirror[key])or key]
        s=s:sub(#key+1)
    end
    return table.concat(out)
end
function M.command(label,right)
    if type(right)~='boolean' then return label end
    return (label:gsub('[^%s+/>]+',function(word)
        local base,suffix=word:match('^(.-)(（.*)$')
        base=base or word
        local token=icons[base] and not base:match('^%d$') and icons[base]or atom(notation[base]or base,right)
        return token and token..(suffix or'')or word
    end))
end
function M.paint(ui,line)
    local g=ui.gui
    local pos=1
    local function next_item()
        if pos==1 then return end
        g.same_line()
        local p=g.get_cursor_pos()
        g.set_cursor_pos({(p.x or p[1])-7,p.y or p[2]})
    end
    while pos<=#line do
        local first,last=line:find('\238\128[\128-\191]',pos)
        if not first or first>pos then
            next_item()
            ui:hud_text(line:sub(pos,first and first-1 or -1))
            if not first then break end
            pos=first
        end
        next_item()
        local icon=icons[line:sub(first,last)]
        local p=g.get_cursor_pos()
        local x,y=p.x or p[1],p.y or p[2]
        g.push_font(ui.icon_font)
        local ok,err=pcall(function()
            if icon.color then
                for _,d in ipairs({{-1,-1},{1,-1},{-1,1},{1,1}}) do
                    g.set_cursor_pos({x+d[1],y+d[2]});g.text_colored('B',0xff17111a)
                end
                g.set_cursor_pos({x,y});g.text_colored('B',icon.color)
                g.set_cursor_pos({x,y});g.text_colored(icon.glyph,0xff17111a)
            else
                ui:hud_text(icon.glyph)
            end
        end)
        g.pop_font()
        if not ok then error(err)end
        pos=last+1
    end
end
return M
