"""Guarded offline SF6 training-menu navigation using local screenshot evidence.

The caller owns the device, focus, and native training/identity probes before
and after each operation. Coordinates describe the observed 850x478 menu.
Unknown layouts stop without confirmation. No game images are packaged here.
"""
from collections import deque
from pathlib import Path
import time

from PIL import Image, ImageChops, ImageStat


class MenuError(RuntimeError):
    """The next menu operation is not supported by the observed screen."""


SIZE=(850,478)
GRID_X=(307,369,430,492)
GRID_Y=(86,125,165,204,243,283,322,361,400)
TAB_DOTS=(391,400,410,420,429,439,449,459)
BASIC_ROWS=(79,106,133,159,186,212,239,291,318,345)
ENVIRONMENT_ROWS=(79,106,133,159,186,239,265,318,345,372)
GUARD_ROWS=(79,106,133,159,186,212,239,265,291,318,345,372)
OPTION_ROWS=(325,350,374,398)


def require(condition, reason):
    if not condition:
        raise MenuError(reason)


def references(directory, *names):
    result={}
    for name in names:
        path=Path(directory)/(name+'.png')
        try:
            with Image.open(path) as im:
                require(abs(im.width/im.height-SIZE[0]/SIZE[1])<.02, f'reference aspect differs: {path}')
                result[name]=im.convert('RGB').resize(SIZE)
        except (OSError,ValueError) as error:
            raise MenuError(f'cannot read reference {path}: {error}') from error
    return result


def shot(driver, name):
    im=driver.shot(name)
    require(isinstance(im,Image.Image) and im.size==SIZE, f'{name}: expected {SIZE} screenshot')
    return im.convert('RGB')


def wait_screen(driver, name, check, *, initial=None, timeout=4):
    """Read until the expected visual state is present; never retry an input."""
    deadline=time.monotonic()+timeout
    im=initial
    while True:
        try:
            if im is None:
                im=shot(driver,name)
            check(im)
            return im
        except MenuError:
            if time.monotonic()>=deadline:
                raise
            im=None
            time.sleep(.05)


def navigation_step(driver,name,button,check_before,check_after):
    """A directional input may be swallowed while a menu opens. Retry it once
    only after two fresh frames verify the original selection has not moved.
    Confirmations are never retried here.
    """
    driver.key(button)
    try:
        return wait_screen(driver,name,check_after)
    except MenuError:
        for suffix in ('-unchanged','-unchanged-verified'):
            im=shot(driver,name+suffix)
            try:
                check_after(im)
            except MenuError:
                check_before(im)
            else:
                return im
        driver.key(button)
        return wait_screen(driver,name,check_after)


def difference(im, reference, box):
    return sum(ImageStat.Stat(ImageChops.difference(im.crop(box),reference.crop(box))).mean)/3


def match(im, refs, name, box, threshold):
    delta=difference(im,refs[name],box)
    require(delta<threshold, f'{name} region {box} differs: {delta:.2f} >= {threshold}')


def tab(im, refs):
    for box in ((48,42,90,70),(759,42,802,70),(48,410,90,435),(759,410,802,435)):
        match(im,refs,'basic-menu',box,12)
    active=[i for i,x in enumerate(TAB_DOTS) if im.getpixel((x,18))[1]>180]
    require(len(active)==1, f'ambiguous training tab: {active}')
    return active[0]


def enter_tab(driver, refs, target, reference, prefix):
    # The moving backdrop leaks into RGB. This title crop is stable across
    # the three supported tabs in the recorded menu transitions.
    def check_target(im):
        require(tab(im,refs)==target, f'{prefix}: wrong menu tab')
        box=(398,24,452,39)
        diff=ImageChops.difference(im.crop(box).getchannel('G'),refs[reference].crop(box).getchannel('G'))
        require(ImageStat.Stat(diff).mean[0]<8, f'{prefix}: unexpected menu title')

    driver.key('ESC')
    im=wait_screen(driver,prefix+'-entry',lambda im:tab(im,refs))
    current=tab(im,refs)
    while current!=target:
        next_tab=current+(-1 if current>target else 1)
        def check_before(im):
            require(tab(im,refs)==current, f'{prefix}: wrong previous menu tab')
        def check_next(im):
            require(tab(im,refs)==next_tab, f'{prefix}: wrong menu tab')
            if next_tab==target:
                check_target(im)
        im=navigation_step(driver,prefix+'-tab','Q' if current>target else 'E',check_before,check_next)
        current=next_tab
    return wait_screen(driver,prefix+'-entry',check_target,initial=im)


def selected_row(im, rows, green=False, basic=False):
    selected=[i for i,y in enumerate(rows) if im.getpixel((110,y))[0]>115 and im.getpixel((735,y))[0]>115]
    if green:
        selected=sorted(set(selected)|{i for i,y in enumerate(rows)
                     if im.getpixel((110,y))[1]>50 and im.getpixel((735,y))[1]>50})
    if basic and not selected and im.getpixel((110,79))[1]>50 and im.getpixel((735,79))[1]>50:
        selected=[0]
    require(len(selected)==1, f'ambiguous training row: {selected}')
    return selected[0]


def move_row(driver, im, refs, tab_index, rows, target, prefix, green=False, basic=False):
    def check_current(im):
        require(tab(im,refs)==tab_index, f'{prefix}: wrong menu tab')
        return selected_row(im,rows,green,basic)

    def check_target(im):
        require(check_current(im)==target, f'{prefix}: wrong selected row')
        y=rows[target]
        require(im.getpixel((110,y))[0]>115 and im.getpixel((735,y))[0]>115, f'{prefix}: selected row is disabled')

    im=wait_screen(driver,prefix+'-row',check_current,initial=im)
    current=check_current(im)
    while current!=target:
        # The game skips disabled rows, including three adjacent rows when
        # guard is None. Advance by one key and observe the actual selection
        # before deciding whether any further key is needed.
        def check_before(im):
            require(check_current(im)==current, f'{prefix}: wrong previous selected row')
        def check_progress(im):
            observed=check_current(im)
            require(observed!=current and min(current,target)<=observed<=max(current,target),
                    f'{prefix}: wrong selected row')
            if observed==target:
                check_target(im)
        im=navigation_step(driver,prefix+'-highlight','S' if current<target else 'W',check_before,check_progress)
        current=check_current(im)
    return wait_screen(driver,prefix+'-highlight',check_target,initial=im)


def guard_menu(driver, refs):
    images=references(refs,'basic-menu','guard-none','guard-random-reference')
    im=enter_tab(driver,images,2,'guard-none','guard-menu')
    im=move_row(driver,im,images,2,GUARD_ROWS,3,'guard-menu',green=True)
    def check_guard(im):
        require(tab(im,images)==2 and selected_row(im,GUARD_ROWS,green=True)==3, 'guard setting row changed')
        match(im,images,'guard-none',(160,149,195,170),12)
        random_guard_setting(im,images)
    im=wait_screen(driver,'guard-menu-value',check_guard,initial=im)
    return im,images


def random_guard_setting(im, images):
    box=(530,149,578,170)
    candidates=[name for name in ('guard-none','guard-random-reference') if difference(im,images[name],box)<8]
    require(len(candidates)==1, f'unknown or ambiguous guard setting (guard-none/guard-random-reference): {candidates}')
    return candidates[0]=='guard-random-reference'


def read_guard(driver, refs):
    """Read the observed Random/None guard setting and close the menu."""
    im,images=guard_menu(driver,refs)
    random=random_guard_setting(im,images)
    driver.key('ESC')
    return random


def restore_guard(driver, refs, random_guard):
    """Restore one of the two verified adjacent guard values; return the prior value."""
    require(type(random_guard) is bool, 'expected a Boolean prior guard setting')
    im,images=guard_menu(driver,refs)
    previous=random_guard_setting(im,images)
    if previous!=random_guard:
        def check_guard(im,value):
            require(tab(im,images)==2 and selected_row(im,GUARD_ROWS,green=True)==3, 'guard setting row changed')
            require(random_guard_setting(im,images)==value, 'guard value did not change to requested setting')
        navigation_step(driver,'guard-random' if random_guard else 'guard-none','A' if random_guard else 'D',
                        lambda im:check_guard(im,previous),lambda im:check_guard(im,random_guard))
    driver.key('ESC')
    return previous


def clear_guard(driver, refs):
    """Set guard to None, returning whether the prior value was Random."""
    return restore_guard(driver,refs,False)


def reset_training(driver, refs):
    """Restart the current training matchup with the observed environment row."""
    images=references(refs,'basic-menu','chun-reset-highlight')
    im=enter_tab(driver,images,1,'chun-reset-highlight','restart-menu')
    im=move_row(driver,im,images,1,ENVIRONMENT_ROWS,0,'restart-menu')
    def check_restart(im):
        require(tab(im,images)==1 and selected_row(im,ENVIRONMENT_ROWS)==0, 'restart row changed')
        match(im,images,'chun-reset-highlight',(98,69,752,90),30)
    wait_screen(driver,'restart-menu-confirmable',check_restart,initial=im)
    driver.key('F')


def grid_cells(grid):
    cells={}
    require(isinstance(grid,dict), 'invalid character grid')
    for character,position in grid.items():
        require(type(character) is int and character>0 and isinstance(position,(list,tuple)) and len(position)==2
                and all(type(n) is int for n in position), f'invalid grid entry: {character}')
        row,col=position
        require(0<=row<len(GRID_Y) and 0<=col<len(GRID_X), f'grid entry outside visible menu: {character}')
        cells[character]=(row,col)
    require(len(set(cells.values()))==len(cells), 'duplicate grid coordinates')
    return cells


def grid_path(cells, old, new):
    """Navigate only configured cells, avoiding holes and locked characters."""
    start,target=cells[old],cells[new]
    occupied=set(cells.values())
    queue=deque([(start,[])])
    visited={start}
    while queue:
        (row,col),path=queue.popleft()
        if (row,col)==target:
            return path
        for key,position in (('W',(row-1,col)),('S',(row+1,col)),('A',(row,col-1)),('D',(row,col+1))):
            if position in occupied and position not in visited:
                visited.add(position)
                queue.append((position,path+[key]))
    raise MenuError(f'no configured grid path from {old} to {new}')


def pixels_in(im, box):
    crop=im.crop(box)
    if hasattr(crop,'get_flattened_data'):
        return crop.get_flattened_data()
    return crop.getdata()


def marker(im, cells, target, cpu=False):
    found=[]
    for character,(row,col) in cells.items():
        x,y=GRID_X[col],GRID_Y[row]
        if cpu:
            pixels=pixels_in(im,(x+38,y+20,x+56,y+33))
            white=sum(1 for r,g,b in pixels if min(r,g,b)>180)
            color=sum(1 for r,g,b in pixels if b>155 and b>r+35 and g>r+15)
            marked=white>=15 and color>=30
        else:
            pixels=pixels_in(im,(x,y-8,x+25,y+12))
            # The 1P glyph has white strokes below the top edge of the cell.
            # Bright costume edges above it can resemble a pink marker.
            glyph=pixels_in(im,(x,y-3,x+14,y+5))
            white=sum(1 for r,g,b in glyph if r>210 and g>180 and b>180)
            color=sum(1 for r,g,b in pixels if r>150 and r>g+65 and b>g+35)
            marked=white>=10 and color>=10
        if marked:
            found.append(character)
    require(found==[target], f'expected {"CPU" if cpu else "1P"} marker {target}, observed {found}')


def title(im, refs):
    match(im,refs,'char-grid-confirmed',(374,22,477,57),30)


def option_highlights(im, cpu=False):
    left,right=(561,837) if cpu else (12,288)
    return [i for i,y in enumerate(OPTION_ROWS) if all(
        min(im.getpixel((x,y)))>145 for x in (left,right))]


def option_row(im, cpu=False):
    selected=option_highlights(im,cpu)
    require(len(selected)==1, f'ambiguous {"CPU" if cpu else "1P"} option highlight: {selected}')
    return selected[0]


def selected_style(im):
    """Identify the unselected control row's orange or lavender native icon.

    The icon thresholds were measured on D5's Modern options and D4's Classic
    training option. Unknown colors or conflicting icons are rejected.
    """
    pixels=pixels_in(im,(186,367,200,381))
    orange=sum(1 for r,g,b in pixels if r>=g+18 and g>=b+15 and r>=130 and g>=70)
    purple=sum(1 for r,g,b in pixels if b>=r+12 and b>=g+30 and r>=75 and b>=115)
    if orange>=40 and purple<=5:
        return 'modern'
    if purple>=45 and orange<=5:
        return 'classic'
    raise MenuError(f'unknown control-style icon (orange={orange}, purple={purple})')


def check_p1_option(im, refs, cells, target):
    title(im,refs)
    marker(im,cells,target)
    require(option_row(im)==0, 'expected 1P outfit option')
    match(im,refs,'first-alex-option',(12,315,290,337),40)


def check_grid(im, refs, cells, target):
    title(im,refs)
    marker(im,cells,target)
    require(not option_highlights(im) and not option_highlights(im,cpu=True), 'expected character grid without options')


def check_cpu(im, refs, cells, target, opponent):
    title(im,refs)
    marker(im,cells,target)
    marker(im,cells,opponent,cpu=True)
    match(im,refs,'first-ken-option',(775,56,815,85),25)


def change(driver, old, new, style, grid, refs, *, opponent=10):
    """Select the requested 1P fighter and style; retain the verified Ken CPU.

    Character-grid navigation and Modern options follow the D5 captures.
    Classic icon recognition uses D4 evidence. Verify the resulting style
    through the native character probe before sending a trial.
    The caller must verify the actual resulting training pairing and context.
    """
    cells=grid_cells(grid)
    require(type(old) is int and type(new) is int and type(opponent) is int
            and old in cells and new in cells and opponent in cells, 'fighter missing from configured grid')
    require(opponent==10, 'CPU option references cover Ken only')
    require(style in ('classic','modern'), f'unsupported control style: {style}')
    moves=grid_path(cells,old,new)
    images=references(refs,'basic-menu','basic-return-char','char-grid-first','char-grid-confirmed',
                      'first-alex-option','first-ken-option')
    prefix=f'char-{new:02d}'
    im=enter_tab(driver,images,0,'basic-menu',prefix+'-return-menu')
    im=move_row(driver,im,images,0,BASIC_ROWS,8,prefix+'-return-menu',basic=True)
    def check_return(im):
        require(tab(im,images)==0 and selected_row(im,BASIC_ROWS,basic=True)==8, 'return row changed')
        match(im,images,'basic-return-char',(98,307,752,329),32)
    wait_screen(driver,prefix+'-return-menu-confirmable',check_return,initial=im)
    driver.key('F')
    def check_confirm(im):
        match(im,images,'char-grid-first',(362,194,482,232),22)
        match(im,images,'char-grid-first',(300,262,423,282),25)
    wait_screen(driver,prefix+'-return-confirm',check_confirm)
    # The dialog can look recognizable while its opening animation still
    # consumes the confirmation key. Check another complete frame before F.
    wait_screen(driver,prefix+'-return-confirm-ready',check_confirm)
    driver.key('F')
    wait_screen(driver,prefix+'-grid',lambda im:check_grid(im,images,cells,old),timeout=12)
    cursor=old
    grid_ids={cell:character for character,cell in cells.items()}
    offsets={'W':(-1,0),'S':(1,0),'A':(0,-1),'D':(0,1)}
    for button in moves:
        row,col=cells[cursor]
        dr,dc=offsets[button]
        next_character=grid_ids[row+dr,col+dc]
        navigation_step(driver,prefix+'-grid-target',button,
                        lambda im:check_grid(im,images,cells,cursor),lambda im:check_grid(im,images,cells,next_character))
        cursor=next_character
    driver.key('F')
    def check_style_option(im):
        check_p1_option(im,images,cells,new)
        return selected_style(im)
    im=wait_screen(driver,prefix+'-p1-option',check_style_option)
    previous_style=selected_style(im)
    if previous_style!=style:
        def check_style_row(im,row,expected):
            title(im,images)
            marker(im,cells,new)
            require(option_row(im)==row, 'expected 1P control-style highlight')
            require(selected_style(im)==expected, f'1P style did not become {expected}')
        for row in (1,2):
            navigation_step(driver,prefix+'-style-highlight','S',
                            lambda im:check_style_row(im,row-1,previous_style),lambda im:check_style_row(im,row,previous_style))
        navigation_step(driver,prefix+'-style-changed','D',
                        lambda im:check_style_row(im,2,previous_style),lambda im:check_style_row(im,2,style))
        navigation_step(driver,prefix+'-style-verified','W',
                        lambda im:check_style_row(im,2,style),lambda im:check_style_row(im,1,style))
        def check_verified_style(im):
            require(check_style_option(im)==style, f'1P style did not become {style}')
        navigation_step(driver,prefix+'-style-verified','W',lambda im:check_style_row(im,1,style),check_verified_style)
    driver.key('F')
    def check_cpu_grid(im):
        check_cpu(im,images,cells,new,opponent)
        require(not option_highlights(im) and not option_highlights(im,cpu=True), 'expected CPU grid without options')
    wait_screen(driver,prefix+'-p2-grid',check_cpu_grid)
    driver.key('F')
    def check_cpu_option(im):
        check_cpu(im,images,cells,new,opponent)
        require(option_row(im,cpu=True)==0, 'expected CPU outfit option')
        match(im,images,'first-ken-option',(560,315,841,337),40)
    im=wait_screen(driver,prefix+'-p2-option',check_cpu_option)
    # Interior color swatches have the same RGB values on selected and
    # unselected rows, unlike the animated text/highlight surrounding them.
    box=(751,347,771,353)
    if difference(im,images['first-ken-option'],box)>18:
        previous_color=im
        def check_cpu_color(im):
            check_cpu(im,images,cells,new,opponent)
            require(option_row(im,cpu=True)==1, 'expected CPU color option')
        def check_previous_color(im):
            check_cpu_color(im)
            require(difference(im,previous_color,box)<=18, 'CPU color changed unexpectedly')
        def check_target_color(im):
            check_cpu_color(im)
            match(im,images,'first-ken-option',box,18)
        def check_cpu_color_restored(im):
            check_cpu_option(im)
            match(im,images,'first-ken-option',box,18)
        navigation_step(driver,prefix+'-p2-color-highlight','S',check_cpu_option,check_previous_color)
        navigation_step(driver,prefix+'-p2-color-changed','A',check_previous_color,check_target_color)
        navigation_step(driver,prefix+'-p2-color-restored','W',check_target_color,check_cpu_color_restored)
    driver.key('F')
