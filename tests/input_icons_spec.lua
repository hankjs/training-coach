package.path='./reframework/autorun/?.lua;'..package.path
local Icons=require('FootworkCoach/input_icons')
local UI=require('FootworkCoach/lesson_ui')
local count=0
local function test(name,fn)
    fn();count=count+1;print('ok '..count..' - '..name)
end
local function glyphs(label,right)
    local out,depth={},0
    local g={same_line=function()end,get_cursor_pos=function()return{x=10,y=20}end,set_cursor_pos=function()end,
        push_font=function()depth=depth+1 end,pop_font=function()depth=depth-1 end,
        text_colored=function(v,c)if v~='B'then out[#out+1]=v end end}
    local ui={gui=g,hud_text=function(_,v)out[#out+1]=v end}
    Icons.paint(ui,Icons.command(label,right))
    assert(depth==0)
    return table.concat(out)
end
test('modern directions follow facing and leave unknown bindings alone',function()
    assert(glyphs('236 + 弱 / 6 + SP',true)=='236 + L / 6 + S')
    assert(glyphs('236 + 弱 / 6 + SP',false)=='214 + L / 4 + S')
    assert(Icons.command('236 + 弱',nil)=='236 + 弱')
    assert(glyphs('松开方向',true)=='松开方向')
end)
test('classic attack sequences and guard notation',function()
    assert(glyphs('2LP > 6HPHK',false)=='2P > 4PK')
    assert(glyphs('后 / 下后',false)=='6 / 3')
    assert(glyphs('DI（按游戏内绑定）',true)=='D（按游戏内绑定）')
end)
test('only replace commands, preserve measured damage and input plans',function()
    local o={command='6 + 强',steps={{}},feasibility={summary='实测 400+400'}}
    local l=UI.option_lines({options={o}},nil,true)
    assert(l[1]:find('实测 400+400',1,true) and not l[1]:find('强',1,true))
    assert(o.command=='6 + 强')
end)
print('input icons: '..count..' passed')
