from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from tools import training_menu as menu


GRID={1:[3,0],10:[4,0],17:[3,1],21:[2,1],32:[4,1]}


def screen():
    return Image.new('RGB',menu.SIZE,(20,15,35))


def pause_screen(tab=0, y=79, guard=None):
    im=screen()
    draw=ImageDraw.Draw(im)
    draw.rectangle((48,42,801,435),fill=(30,10,60))
    draw.point((menu.TAB_DOTS[tab],18),fill=(240,235,255))
    draw.rectangle((98,y-8,752,y+8),fill=(165,75,150))
    if guard is not None:
        draw.rectangle((530,149,577,169),fill=guard)
    return im


def add_marker(im, character, cpu=False):
    row,col=GRID[character]
    x,y=menu.GRID_X[col],menu.GRID_Y[row]
    draw=ImageDraw.Draw(im)
    if cpu:
        draw.rectangle((x+38,y+20,x+55,y+32),fill=(35,130,240))
        draw.rectangle((x+46,y+23,x+53,y+28),fill='white')
    else:
        draw.rectangle((x,y-8,x+24,y+11),fill=(230,35,145))
        draw.rectangle((x+2,y-4,x+9,y+3),fill='white')


def grid_screen(character, cpu=False, option=None, style='modern', color=(20,15,35), cpu_option=None):
    im=screen()
    add_marker(im,character)
    if cpu:
        add_marker(im,10,cpu=True)
    draw=ImageDraw.Draw(im)
    if option is not None:
        y=menu.OPTION_ROWS[option]
        draw.rectangle((12,y-7,288,y+7),fill=(180,160,170))
        icon=(220,130,50) if style=='modern' else (140,60,190) if style=='classic' else (20,15,35)
        draw.rectangle((186,367,199,380),fill=icon)
    if cpu_option is not None:
        y=menu.OPTION_ROWS[cpu_option]
        draw.rectangle((561,y-7,837,y+7),fill=(190,205,225))
        draw.rectangle((725,342,774,356),fill=color)
    return im


class Driver:
    def __init__(self, images):
        self.images=dict(images)
        self.keys=[]
        self.shots=[]
        self.last=None

    def key(self,*buttons):
        self.keys.append(buttons)

    def shot(self,name):
        self.shots.append(name)
        if name in self.images:
            images=self.images[name]
            if isinstance(images,list):
                self.last=images.pop(0)
                if not images:
                    del self.images[name]
            else:
                self.last=self.images.pop(name)
        if self.last is None:
            raise KeyError(name)
        return self.last


class TrainingMenuTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.refs=Path(self.temp.name)
        self.refs_images={
            'basic-menu':pause_screen(y=159),
            'basic-return-char':pause_screen(y=318),
            'char-grid-first':screen(),
            'char-grid-confirmed':grid_screen(1),
            'first-alex-option':grid_screen(17,option=0),
            'first-ken-option':grid_screen(17,cpu=True,cpu_option=0),
            'guard-none':pause_screen(tab=2,y=159,guard=(30,80,130)),
            'guard-random-reference':pause_screen(tab=2,y=159,guard=(180,10,15)),
            'chun-reset-highlight':pause_screen(tab=1,y=79),
        }
        for name,image in self.refs_images.items():
            image.save(self.refs/(name+'.png'))
        patcher=patch('tools.training_menu.time.sleep')
        self.sleep=patcher.start()
        self.addCleanup(patcher.stop)
        elapsed=iter(range(10000))
        patcher=patch('tools.training_menu.time.monotonic',side_effect=lambda:next(elapsed)*.5)
        patcher.start()
        self.addCleanup(patcher.stop)

    def change_images(self,style='modern'):
        return {
            'char-17-return-menu-entry':pause_screen(y=318),
            'char-17-return-confirm':screen(),
            'char-17-grid':grid_screen(1),
            'char-17-grid-target':grid_screen(17),
            'char-17-p1-option':grid_screen(17,option=0,style=style),
            'char-17-p2-grid':grid_screen(17,cpu=True),
            'char-17-p2-option':grid_screen(17,cpu=True,cpu_option=0),
        }

    def test_guarded_character_change_and_confirmed_style(self):
        driver=Driver(self.change_images())
        menu.change(driver,1,17,'modern',GRID,self.refs)
        self.assertEqual([('ESC',),('F',),('F',),('D',),('F',),('F',),('F',),('F',)],driver.keys)
        self.assertEqual({},driver.images)
        self.sleep.assert_not_called()

    def test_style_toggle_is_verified_before_p1_confirmation(self):
        for before,after in (('modern','classic'),('classic','modern')):
            with self.subTest(before=before,after=after):
                images=self.change_images(before)
                images.update({'char-17-style-highlight':[grid_screen(17,option=1,style=before),grid_screen(17,option=2,style=before)],
                               'char-17-style-changed':grid_screen(17,option=2,style=after),
                               'char-17-style-verified':[grid_screen(17,option=1,style=after),grid_screen(17,option=0,style=after)]})
                driver=Driver(images)
                menu.change(driver,1,17,after,GRID,self.refs)
                self.assertEqual([('S',),('S',),('D',),('W',),('W',)],driver.keys[5:10])
                self.assertEqual({},driver.images)

    def test_unknown_style_and_wrong_grid_stop_before_confirmation(self):
        images=self.change_images()
        images['char-17-grid-target']=grid_screen(21)
        driver=Driver(images)
        with self.assertRaisesRegex(menu.MenuError,'expected 1P marker'):
            menu.change(driver,1,17,'modern',GRID,self.refs)
        self.assertEqual(('D',),driver.keys[-1])
        images=self.change_images('unknown')
        driver=Driver(images)
        with self.assertRaisesRegex(menu.MenuError,'unknown control-style'):
            menu.change(driver,1,17,'modern',GRID,self.refs)
        self.assertEqual('char-17-p1-option',driver.shots[-1])
        self.assertEqual(5,len(driver.keys))

    def test_wrong_style_after_toggle_and_options_on_cpu_grid_stop(self):
        images=self.change_images()
        images.update({'char-17-style-highlight':[grid_screen(17,option=1),grid_screen(17,option=2)],
                       'char-17-style-changed':grid_screen(17,option=2),
                       'char-17-style-verified':grid_screen(17,option=0)})
        driver=Driver(images)
        with self.assertRaisesRegex(menu.MenuError,'style did not become classic'):
            menu.change(driver,1,17,'classic',GRID,self.refs)
        self.assertEqual(('D',),driver.keys[-1])
        images=self.change_images()
        images['char-17-p2-grid']=grid_screen(17,cpu=True,cpu_option=0)
        driver=Driver(images)
        with self.assertRaisesRegex(menu.MenuError,'expected CPU grid without options'):
            menu.change(driver,1,17,'modern',GRID,self.refs)
        self.assertEqual(6,len(driver.keys))

    def test_cpu_color_is_checked_before_returning_to_outfit_and_confirming(self):
        changed=(180,160,170)
        previous=grid_screen(17,cpu=True,cpu_option=1,color=changed)
        desired=grid_screen(17,cpu=True,cpu_option=1)
        # Selecting the color row changes the surrounding UI without
        # changing the actual swatches.
        for frame in (previous,desired):
            ImageDraw.Draw(frame).rectangle((725,342,750,356),fill='white')
        for actual in (desired,previous):
            with self.subTest(changed=actual is desired):
                images=self.change_images()
                images.update({'char-17-p2-option':grid_screen(17,cpu=True,cpu_option=0,color=changed),
                               'char-17-p2-color-highlight':previous,
                               'char-17-p2-color-changed':actual,
                               'char-17-p2-color-restored':grid_screen(17,cpu=True,cpu_option=0)})
                driver=Driver(images)
                if actual is desired:
                    menu.change(driver,1,17,'modern',GRID,self.refs)
                    self.assertEqual([('S',),('A',),('W',),('F',)],driver.keys[-4:])
                    self.assertEqual({},driver.images)
                else:
                    with self.assertRaises(menu.MenuError):
                        menu.change(driver,1,17,'modern',GRID,self.refs)
                    self.assertEqual([('S',),('A',),('A',)],driver.keys[-3:])

    def test_transition_frames_are_reobserved_without_repeating_inputs(self):
        images=self.change_images('modern')
        a=images['char-17-return-menu-entry']
        images['char-17-return-menu-entry']=[screen(),a]
        images['char-17-grid']=[screen(),grid_screen(1)]
        images['char-17-grid-target']=[grid_screen(1),grid_screen(17)]
        images['char-17-p1-option']=[grid_screen(17),images['char-17-p1-option']]
        images['char-17-style-highlight']=[grid_screen(17,option=0),grid_screen(17,option=1),grid_screen(17,option=1),grid_screen(17,option=2)]
        images['char-17-style-changed']=[grid_screen(17,option=2),grid_screen(17,option=2,style='classic')]
        images['char-17-style-verified']=[grid_screen(17,option=2,style='classic'),grid_screen(17,option=1,style='classic'),grid_screen(17,option=1,style='classic'),grid_screen(17,option=0,style='classic')]
        images['char-17-p2-grid']=[grid_screen(17,option=0,style='classic'),images['char-17-p2-grid']]
        images['char-17-p2-option']=[grid_screen(17,cpu=True),images['char-17-p2-option']]
        driver=Driver(images)
        menu.change(driver,1,17,'classic',GRID,self.refs)
        self.assertEqual([('ESC',),('F',),('F',),('D',),('F',),('S',),('S',),('D',),('W',),('W',),('F',),('F',),('F',)],driver.keys)
        self.assertEqual({},driver.images)
        for name in ('return-menu-entry','grid','grid-target','p1-option','style-highlight','style-changed','style-verified','p2-grid','p2-option'):
            self.assertEqual(4 if name in ('style-highlight','style-verified') else 2,driver.shots.count('char-17-'+name))
        self.assertTrue(all(call.args==(.05,) for call in self.sleep.call_args_list))

    def test_return_confirmation_requires_a_second_matching_frame(self):
        images=self.change_images()
        wrong=screen()
        ImageDraw.Draw(wrong).rectangle((362,194,481,231),fill='white')
        images['char-17-return-confirm-ready']=wrong
        driver=Driver(images)
        with self.assertRaises(menu.MenuError):
            menu.change(driver,1,17,'modern',GRID,self.refs)
        self.assertEqual([('ESC',),('F',)],driver.keys)

    def test_guard_transition_waits_for_target_row_and_value(self):
        random=self.refs_images['guard-random-reference']
        none=self.refs_images['guard-none']
        driver=Driver({'guard-menu-entry':pause_screen(tab=0,y=79),
                       'guard-menu-tab':[pause_screen(tab=1,y=79),pause_screen(tab=2,y=106)],
                       'guard-menu-highlight':[pause_screen(tab=2,y=133),random],
                       'guard-none':[random,none]})
        self.assertTrue(menu.clear_guard(driver,self.refs))
        self.assertEqual([('ESC',),('E',),('E',),('S',),('S',),('D',),('ESC',)],driver.keys)
        self.assertEqual({},driver.images)
        self.assertEqual(2,driver.shots.count('guard-menu-tab'))
        self.assertEqual(2,driver.shots.count('guard-menu-highlight'))
        self.assertEqual(2,driver.shots.count('guard-none'))

    def test_swallowed_tab_key_is_retried_only_after_two_unchanged_frames(self):
        before=pause_screen(tab=0,y=79)
        after=pause_screen(tab=1,y=79)
        none=self.refs_images['guard-none']
        driver=Driver({'guard-menu-entry':before,
                       'guard-menu-tab':[before,after,none],
                       'guard-menu-tab-unchanged':before,
                       'guard-menu-tab-unchanged-verified':before})
        clock=iter(range(10000))
        with patch('tools.training_menu.time.monotonic',side_effect=lambda:next(clock)*20):
            self.assertFalse(menu.clear_guard(driver,self.refs))
        self.assertEqual([('ESC',),('E',),('E',),('E',),('ESC',)],driver.keys)
        self.assertEqual(['guard-menu-entry','guard-menu-tab','guard-menu-tab-unchanged',
                          'guard-menu-tab-unchanged-verified','guard-menu-tab','guard-menu-tab'],driver.shots)

    def test_each_menu_row_is_observed_before_the_next_navigation_key(self):
        prefix='char-17-return-menu'
        images=self.change_images()
        images[prefix+'-entry']=pause_screen(y=159)
        images[prefix+'-highlight']=[pause_screen(y=y) for y in (159,186,212,239,291,318)]
        driver=Driver(images)
        menu.change(driver,1,17,'modern',GRID,self.refs)
        self.assertEqual([('ESC',),('S',),('S',),('S',),('S',),('S',),('F',),('F',),('D',),('F',),('F',),('F',),('F',)],driver.keys)
        self.assertEqual({},driver.images)

    def test_guard_navigation_skips_disabled_rows_by_observed_selection(self):
        none=self.refs_images['guard-none']
        driver=Driver({'guard-menu-entry':pause_screen(tab=2,y=265),
                       'guard-menu-highlight':none})
        self.assertFalse(menu.clear_guard(driver,self.refs))
        self.assertEqual([('ESC',),('W',),('ESC',)],driver.keys)

    def test_unprogressed_or_out_of_path_row_stops_without_additional_keys(self):
        prefix='char-17-return-menu'
        for observed in (159,106,345):
            with self.subTest(observed=observed):
                images=self.change_images()
                images[prefix+'-entry']=pause_screen(y=159)
                images[prefix+'-highlight']=pause_screen(y=observed)
                driver=Driver(images)
                clock=iter(range(10000))
                with patch('tools.training_menu.time.monotonic',side_effect=lambda:next(clock)*20):
                    with self.assertRaises(menu.MenuError):
                        menu.change(driver,1,17,'modern',GRID,self.refs)
                self.assertEqual([('ESC',),('S',)]+([('S',)] if observed==159 else []),driver.keys)

    def test_same_character_style_change_with_ken_mirror_grid(self):
        images={
            'char-10-return-menu-entry':pause_screen(y=318),
            'char-10-return-confirm':screen(),
            'char-10-grid':grid_screen(10),
            'char-10-p1-option':grid_screen(10,option=0,style='modern'),
            'char-10-style-highlight':[grid_screen(10,option=1,style='modern'),grid_screen(10,option=2,style='modern')],
            'char-10-style-changed':grid_screen(10,option=2,style='classic'),
            'char-10-style-verified':[grid_screen(10,option=1,style='classic'),grid_screen(10,option=0,style='classic')],
            'char-10-p2-grid':grid_screen(10,cpu=True),
            'char-10-p2-option':grid_screen(10,cpu=True,cpu_option=0),
        }
        driver=Driver(images)
        menu.change(driver,10,10,'classic',GRID,self.refs)
        self.assertEqual([('ESC',),('F',),('F',),('F',),('S',),('S',),('D',),('W',),('W',),('F',),('F',),('F',)],driver.keys)
        self.assertEqual({},driver.images)

    def test_p1_marker_ignores_non_glyph_pink_costume_at_cell_top(self):
        im=grid_screen(17,cpu=True,cpu_option=0)
        x,y=menu.GRID_X[0],menu.GRID_Y[3]
        draw=ImageDraw.Draw(im)
        draw.rectangle((x,y-8,x+24,y-4),fill=(230,35,145))
        draw.rectangle((x,y-8,x+9,y-4),fill='white')
        menu.marker(im,GRID,17)
        add_marker(im,1)
        with self.assertRaisesRegex(menu.MenuError,'expected 1P marker'):
            menu.marker(im,GRID,17)

    def test_random_guard_and_restart_have_distinct_confirmations(self):
        random=self.refs_images['guard-random-reference']
        none=self.refs_images['guard-none']
        driver=Driver({'guard-menu-entry':random,'guard-none':none})
        self.assertTrue(menu.clear_guard(driver,self.refs))
        self.assertEqual([('ESC',),('D',),('ESC',)],driver.keys)
        driver=Driver({'guard-menu-entry':none})
        self.assertFalse(menu.clear_guard(driver,self.refs))
        self.assertEqual([('ESC',),('ESC',)],driver.keys)
        driver=Driver({'restart-menu-entry':pause_screen(tab=1,y=133),
                       'restart-menu-highlight':[pause_screen(tab=1,y=106),self.refs_images['chun-reset-highlight']]})
        menu.reset_training(driver,self.refs)
        self.assertEqual([('ESC',),('W',),('W',),('F',)],driver.keys)
        driver=Driver({'guard-menu-entry':pause_screen(tab=2,y=159,guard=(20,180,30))})
        with self.assertRaisesRegex(menu.MenuError,'guard-random-reference'):
            menu.clear_guard(driver,self.refs)
        self.assertEqual([('ESC',)],driver.keys)

    def test_read_and_restore_guard_settings_with_checked_readback(self):
        random=self.refs_images['guard-random-reference']
        none=self.refs_images['guard-none']
        for value,im in ((False,none),(True,random)):
            driver=Driver({'guard-menu-entry':im})
            self.assertIs(value,menu.read_guard(driver,self.refs))
            self.assertEqual([('ESC',),('ESC',)],driver.keys)
            driver=Driver({'guard-menu-entry':im})
            self.assertIs(value,menu.restore_guard(driver,self.refs,value))
            self.assertEqual([('ESC',),('ESC',)],driver.keys)
        driver=Driver({'guard-menu-entry':none,'guard-random':random})
        self.assertFalse(menu.restore_guard(driver,self.refs,True))
        self.assertEqual([('ESC',),('A',),('ESC',)],driver.keys)
        driver=Driver({'guard-menu-entry':none,'guard-random':none})
        with self.assertRaisesRegex(menu.MenuError,'did not change'):
            menu.restore_guard(driver,self.refs,True)
        self.assertEqual([('ESC',),('A',),('A',)],driver.keys)

    def test_grid_path_only_uses_configured_cells_and_validates_before_keys(self):
        grid={1:[2,0],2:[2,1],3:[1,1],4:[0,1]}
        self.assertEqual(['D','W','W'],menu.grid_path(menu.grid_cells(grid),1,4))
        self.assertEqual([],menu.grid_path(menu.grid_cells(grid),1,1))
        driver=Driver({})
        with self.assertRaises(menu.MenuError):
            menu.change(driver,1,17,'modern',{1:[0,0],10:[4,0],17:[0,3]},self.refs)
        self.assertEqual([],driver.keys)
        with self.assertRaisesRegex(menu.MenuError,'duplicate grid'):
            menu.grid_cells({1:[0,0],2:[0,0]})
        with self.assertRaisesRegex(menu.MenuError,'outside visible menu'):
            menu.grid_cells({1:[10,0]})


if __name__=='__main__':
    unittest.main()
