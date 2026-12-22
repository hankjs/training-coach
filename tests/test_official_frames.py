import contextlib
import csv
from email.message import EmailMessage
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools import official_frames as frames


URL = 'https://www.streetfighter.com/6/zh-hans/character/ryu/frame'


def icon(name, label=''):
    return f'<img src="/6/assets/images/common/controller/{name}.png" alt=""/>{label}'


def move(style='classic', name='Crouching Light Punch', command=None, **changes):
    if command is None:
        command = icon('key-d') + icon('key-plus') + icon('icon_punch_l', 'L')
    fields = dict(startup_frame='4', active_frame='<p>4-5</p>', recovery_frame='9',
                  hit_frame='4', block_frame='-1', cancel='<span>C</span>', damage='300 <span></span>',
                  combo_correct='<ul><li>Starter scaling 20%</li><li>Combo 10%</li></ul>',
                  drive_gauge_gain_hit='250', drive_gauge_lose_dguard='-500', drive_gauge_lose_punish='-2000',
                  sa_gauge_gain='300', attribute='High', note='<p>First line<br />Second line</p>')
    fields.update(changes)
    values = ''.join(f'<td class="frame_{k}__hash">{v}</td>' for k, v in fields.items())
    return (f'<tr><td class="frame_fixed_m__a frame_skill__b"><span class="frame_arts__c">{name}</span>'
            f'<p class="frame_{style}___hash">{command}</p></td>{values}</tr>')


def page(rows=None, style='classic', slug='ryu', name='RYU'):
    url = URL.replace('/ryu/', f'/{slug}/')
    return (f'<!DOCTYPE html><html><head><title>{name} FRAME DATA | STREET FIGHTER 6 | CAPCOM</title>'
            f'<meta property="og:url" content="{url}"/><link rel="canonical" href="{url.replace("zh-hans", "ja-jp")}"/>'
            f'<script type="application/json">{{"game_build": "steam-build:123", "rows": ["hidden"]}}</script>'
            f'</head><body><li class="frame_movelist_active__abc"><noscript><img src="/logo-{style}.png"/></noscript></li>'
            '<p class="frame_attention__a">Vitality<span>10000</span></p>'
            '<table><tbody><tr class="frame_heading__x"><td colspan="15">Normal Moves</td></tr>'
            + (move(style) if rows is None else rows) + '</tbody></table></body></html>')


def archive(html, url=URL):
    msg = EmailMessage()
    msg['Snapshot-Content-Location'] = url
    msg['Date'] = 'Tue, 22 Dec 2026 12:00:00 +0800'
    msg.make_related()
    main = EmailMessage()
    main.set_content(html, subtype='html', charset='utf-8', cte='quoted-printable')
    main['Content-Location'] = url
    msg.attach(main)
    msg.add_related(b'not an HTML page', maintype='image', subtype='png')
    return msg.as_bytes()


class OfficialFramesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'26450656'/'official'

    def save(self, html, filename='classic/ryu.html'):
        path = self.root/filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(html.encode() if isinstance(html, str) else html)
        return path

    def test_html_table_only_provenance_missing_modern_and_build_never_inferred(self):
        path = self.save(page())
        data = frames.collect(self.root)
        self.assertEqual(len(data['rows']), 1)
        self.assertEqual(len(data['missing']), 59)
        self.assertIn(dict(slug='ryu', character_id=1, style='modern'), data['missing'])
        self.assertIsNone(data['game_build'])
        p = data['pages'][0]
        self.assertEqual((p['source_url'], p['character'], p['vitality'], p['style']), (URL, 'RYU', 10000, 'classic'))
        self.assertIsNone(p['game_build'])
        self.assertEqual(p['source_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
        r = data['rows'][0]
        self.assertEqual((r['source_sha256'], r['slug'], r['character_id']), (p['source_sha256'], 'ryu', 1))
        self.assertEqual((r['category'], r['command'], r['active_segments']), ('Normal Moves', '2+LP', [[4, 5]]))
        self.assertEqual([t['value'] for t in r['tokens']], ['2', '+', 'LP'])
        self.assertEqual(r['tokens'][-1]['label'], 'L')
        self.assertEqual(r['tokens'][-1]['file'], 'icon_punch_l.png')
        self.assertEqual((r['startup'], r['recovery'], r['hit_advantage'], r['block_advantage']), (4, 9, 4, -1))
        self.assertEqual((r['drive_gain_hit'], r['drive_loss_block'], r['drive_loss_punish'], r['super_gain']),
                         (250, -500, -2000, 300))
        self.assertEqual((r['attribute'], r['damage'], r['cancel']), ('High', 300, 'C'))
        self.assertEqual(r['notes'], 'First line\nSecond line')
        self.assertEqual(r['combo_scaling'], 'Starter scaling 20%\nCombo 10%')

    def test_modern_mhtml_is_independent_and_retains_uncertain_tokens(self):
        self.save(page())
        cmd = icon('modern_auto') + icon('key-plus') + icon('modern_l', 'L')
        rows = move('modern', '脚', cmd) + move('modern', '未标输入', '') + move('modern', '未知', icon('other'))
        path = self.save(archive(page(rows, 'modern')), 'modern/ryu.mhtml')
        data = frames.collect(self.root)
        self.assertEqual([r['command'] for r in data['rows']], ['2+LP', 'AUTO+L', '', '[other.png]'])
        self.assertEqual([r['has_input'] for r in data['rows']], [True, True, False, False])
        self.assertTrue(data['rows'][3]['command_uncertain'])
        self.assertEqual(data['unknown_icons'], ['other.png'])
        self.assertEqual(data['rows'][1]['name'], '脚')
        self.assertEqual(data['rows'][1]['style'], 'modern')
        self.assertEqual(data['pages'][1]['source_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertIn('2026', data['pages'][1]['saved_at'])
        self.assertEqual(len(data['missing']), 58)

    def test_motion_condition_followup_and_multiple_active_windows(self):
        active = ('<input type="checkbox"/><label>6-15</label>'
                  '<div class="frame_ex___xyz"><div class="frame_inner__x">6-7, 10-15</div></div>')
        cmd = ('(During a jump)' + ''.join(icon(k) for k in ['key-r', 'key-d', 'key-dr', 'key-plus',
                                                             'icon_punch', 'icon_punch', 'arrow_3'])
               + icon('icon_kick_h', 'H'))
        first = move(name='[Charge] Example', command=cmd, active_frame=active, damage='&#42;1100',
                     recovery_frame='21+12 frame(s) after landing', hit_frame='D', block_frame='0')
        second = move(name='Projectile', active_frame='', recovery_frame='47 total frames', damage='0', hit_frame='')
        third = move(name='Other', active_frame='30-34.35', hit_frame='4 / 7', damage='700 / 800')
        data = frames.parse_page(self.save(page(first + second + third)))
        a, b, c = data['rows']
        self.assertEqual(a['command'], '(During a jump) 623+P+P > HK')
        self.assertEqual(a['conditions'], ['[Charge]', '(During a jump)'])
        self.assertEqual((a['raw']['active'], a['raw']['active_detail']), ('6-15', '6-7, 10-15'))
        self.assertEqual(a['active_segments'], [[6, 7], [10, 15]])
        self.assertEqual((a['damage'], a['raw']['damage']), (1100, '*1100'))
        self.assertEqual((a['recovery'], a['pre_landing_recovery'], a['landing_recovery']), (None, 21, 12))
        self.assertEqual((a['hit_advantage'], a['raw']['hit_advantage'], a['block_advantage']), (None, 'D', 0))
        self.assertEqual((b['total_frames'], b['recovery'], b['active_segments'], b['damage']), (47, None, [], 0))
        self.assertIsNone(b['hit_advantage'])
        self.assertEqual((c['active_segments'], c['raw']['active']), (None, '30-34.35'))
        self.assertIsNone(c['damage'])
        self.assertIsNone(c['hit_advantage'])

    def test_mismatched_tab_folder_actor_url_or_duplicate_file_fails_closed(self):
        for html in (page(style='modern'), page(move('modern')), page(move() + move('modern')),
                     page(name='KEN'), page(slug='ken', name='KEN'), page().replace('www.streetfighter.com', 'fake.test'),
                     page().replace('ja-jp/character/ryu', 'ja-jp/character/ken'),
                     archive(page(), URL.replace('ryu', 'ken'))):
            with self.subTest(source=str(html)[:100]), self.assertRaises(ValueError):
                self.save(html)
                frames.collect(self.root)
        self.save(page())
        self.save(archive(page()), 'classic/ryu.mhtml')
        with self.assertRaisesRegex(ValueError, '重复'):
            frames.collect(self.root)

    def test_missing_truncated_or_rearranged_tables_are_rejected(self):
        for data in (page(''), page()[:-40], page().replace('frame_startup_frame', 'frame_block_frame'),
                     page().replace('frame_classic', 'frame_unknown'), page().replace('frame_arts', 'frame_other'),
                     '<html><body>Access denied</body></html>', b'not a page'):
            with self.subTest(source=str(data)[:100]), self.assertRaises(ValueError):
                frames.parse_page(self.save(data))

    def test_official_aliases_and_unmapped_characters_do_not_get_guessed_ids(self):
        for slug, name, expected in (('gouki_akuma', 'AKUMA', 22), ('vega_mbison', 'M. BISON', 26),
                                     ('cviper', 'C. VIPER', 30), ('newcomer', 'NEWCOMER', None),
                                     ('aki', '阿鬼', 13), ('ed', '爱德 ＥＤ', 19), ('ryu', 'ＲＹＵ', 1)):
            data = frames.parse_page(self.save(page(slug=slug, name=name)), expected_slug=slug)
            self.assertEqual(data['rows'][0]['character_id'], expected)

    def test_rendered_modern_primary_and_parenthesized_commands_and_damage_are_independent(self):
        main = icon('key-d') + icon('key-plus') + icon('modern_auto') + icon('key-plus') + icon('modern_sp')
        motion = icon('key-d') + icon('key-dr') + icon('key-r') + icon('key-plus')
        alt = '<span>(' + motion + icon('key-all') + icon('key-all') + ')</span>'
        rows = (move('modern', 'OD Psycho Flicker', main+alt, damage='NaN<span>(*800)</span>')
                + move('modern', 'Example', main + '<span>(' + motion + icon('modern_h', 'H') + ')</span>',
                       damage='*560<span>(*700)</span>', hit_frame='※-3', block_frame='*-4')
                + move('modern', 'Motion only', motion + icon('modern_l', 'L'), damage='480<span>(600)</span>')
                + move('modern', 'Charge', icon('key-lc') + icon('key-r') + icon('key-plus') + icon('modern_h', 'H'),
                       active_frame='13-until landing', recovery_frame='9 frames of recovery upon landing')
                + move('modern', 'Choices', icon('modern_m', 'M/ ') + icon('modern_dl') + icon('key-or') + icon('modern_dp')))
        path = self.save(page(rows, 'modern', 'ed', '爱德'), 'modern/ed.html')
        a, b, c, d, e = frames.collect(path)['rows']
        self.assertEqual((a['command'], a['alternate']['command']), ('2+AUTO+SP', '236+ATK+ATK'))
        self.assertEqual((a['raw']['damage'], a['damage'], a['alternate_damage']), ('NaN(*800)', None, 800))
        self.assertEqual((b['alternate']['command'], b['damage'], b['alternate_damage']), ('236+H', 560, 700))
        self.assertEqual((b['hit_advantage'], b['block_advantage']), (-3, -4))
        self.assertEqual((c['alternate'], c['damage'], c['alternate_damage']), (None, 480, 600))
        self.assertEqual((d['command'], d['active_until_landing_from'], d['landing_recovery']), ('[4]6+H', 13, 9))
        self.assertEqual(e['command'], 'M / DI / DP')

    def test_script_capture_requires_both_file_hashes_and_the_same_official_url(self):
        first = self.save(page())
        (self.root/'.next').write_text('100')
        with self.assertRaises(ValueError):
            frames.collect(self.root)
        other = self.save(page(style='modern'), 'modern/ryu.html')
        self.save(page(slug='ed', name='爱德'), 'classic/ed.html')
        info = dict(url=URL, started=123, classic=hashlib.sha256(first.read_bytes()).hexdigest(),
                    modern=hashlib.sha256(other.read_bytes()).hexdigest())
        marker = self.root/'ryu.json'
        marker.write_text(json.dumps(info))
        report = frames.collect(self.root)
        self.assertEqual(report['pending'], ['classic/ed.html'])
        self.assertEqual([p['capture_started_ms'] for p in report['pages']], [123, 123])
        for changed in [dict(url=URL.replace('ryu', 'ed')), dict(modern='missing'), dict(classic='missing')]:
            marker.write_text(json.dumps({**info, **changed}))
            with self.assertRaises(ValueError):
                frames.collect(self.root)
        marker.write_text(json.dumps(info))
        other.unlink()
        with self.assertRaises(ValueError):
            frames.collect(first)

    def test_ingrid_multiple_parenthesized_inputs_are_preserved_for_review(self):
        first = icon('key-d') + icon('key-plus') + icon('modern_sp')
        second = icon('key-dr') + icon('key-plus') + icon('modern_sp')
        group = first + '<span>(' + icon('modern_m', 'M') + ')</span>/(No Sun Crests)'
        group += second + '<span>(' + icon('modern_h', 'H') + ')</span>'
        rows = move('modern', 'Sun Flare(Lv1)', group) + move('modern', 'Example', first, startup_frame='6+0')
        report = frames.collect(self.save(page(rows, 'modern', 'ingrid', '英格丽德'), 'modern/ingrid.html'))
        self.assertEqual(report['uncertain_command_count'], 1)
        a, b = report['rows']
        self.assertTrue(a['command_uncertain'])
        self.assertIsNone(a['alternate'])
        self.assertEqual(a['command'], a['raw']['command'])
        self.assertIn('M)/(No Sun Crests)[key-dr.png]', a['command'])
        self.assertEqual((b['command'], b['startup'], b['startup_parts']), ('2+SP', None, [6, 0]))

    def test_jamie_landing_gap_and_footnoted_super_values_remain_separate(self):
        active = '<label>11-until landing</label><div class="frame_ex___xyz">11,14-until landing</div>'
        rows = move('modern', 'Dive', icon('modern_sp'), active_frame=active)
        rows += move('modern', 'Super', icon('modern_h'), block_frame='-60*-93', recovery_frame='74*107',
                     damage='1760*1480<span>(2200*1850)</span>')
        a, b = frames.parse_page(self.save(page(rows, 'modern', 'jamie', 'JAMIE')))['rows']
        self.assertEqual((a['active_segments'], a['active_until_landing_from']), ([[11, 11]], 14))
        self.assertIsNone(b['damage'])
        self.assertIsNone(b['block_advantage'])
        self.assertEqual(b['conditional_values'], dict(damage=[1760, 1480], alternate_damage=[2200, 1850],
                                                        block_advantage=[-60, -93], recovery=[74, 107]))

    def test_rotations_and_mash_symbols_remain_explicit_without_inventing_direction_steps(self):
        cmd = '(When near opponent)' + icon('key-circle') + icon('key-plus') + icon('icon_punch_l', 'L')
        row = frames.parse_page(self.save(page(move(command=cmd))))['rows'][0]
        self.assertEqual(row['command'], '(When near opponent) 360+LP')
        self.assertEqual(row['tokens'][1]['kind'], 'motion')
        cmd = icon('modern_sp') + icon('key-barrage')
        row = frames.parse_page(self.save(page(move('modern', command=cmd), 'modern')))['rows'][0]
        self.assertEqual(row['command'], 'SP[连打]')

    def test_starred_ranges_keep_their_markers_and_projectile_overlap(self):
        rows = move(active_frame='122-131、128-137*') + move(active_frame='6-9 10-19')
        rows += move(active_frame='<label>24- 45*</label><div class="frame_ex___x">24-25, 45*</div>')
        first, second, third = frames.parse_page(self.save(page(rows)))['rows']
        self.assertEqual(first['active_segments'], [[122, 131], [128, 137]])
        self.assertEqual(first['active_footnotes'], [2])
        self.assertEqual(second['active_segments'], [[6, 9], [10, 19]])
        self.assertEqual(third['active_segments'], [[24, 25], [45, 45]])
        self.assertEqual(third['active_footnotes'], [2])

    def test_complete_roster_uses_both_styles_without_copying_or_merging_commands(self):
        self.assertEqual(len(frames.ROSTER), 30)
        for slug in frames.ROSTER:
            for style in frames.STYLES:
                html = page(move(style, command=icon('modern_l' if style == 'modern' else 'icon_punch_l')),
                            style, slug, slug.split('_')[-1].upper())
                self.save(html, f'{style}/{slug}.html')
        out = self.root/'derived'
        with contextlib.redirect_stdout(io.StringIO()):
            frames.main([str(self.root), '--out', str(out), '--require-complete'])
        data = json.loads((out/'official-frames.json').read_text(encoding='utf-8'))
        self.assertFalse(data['missing'])
        self.assertEqual(len(data['pages']), 60)
        self.assertEqual(len({r['character_id'] for r in data['rows']}), 30)
        self.assertEqual({(r['style'], r['command']) for r in data['rows']}, {('classic', 'LP'), ('modern', 'L')})

    def test_cli_reports_gaps_and_exports_chinese_csv_with_raw_values_and_safe_text(self):
        path = self.save(page(move(name='=1+1', hit_frame='D')))
        out = self.root/'derived'
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            frames.main([str(self.root), '--out', str(out), '--require-complete'])
        self.assertFalse(out.exists())
        with contextlib.redirect_stdout(io.StringIO()) as summary:
            frames.main([str(path), '--out', str(out)])
        self.assertEqual(json.loads(summary.getvalue())['rows'], 1)
        data = json.loads((out/'official-frames.json').read_text(encoding='utf-8'))
        self.assertEqual(data['rows'][0]['name'], '=1+1')
        with (out/'official-frames.csv').open(encoding='utf-8-sig', newline='') as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertNotIn(None, row)
        self.assertEqual((row['角色'], row['操作方式'], row['分类'], row['招式名']), ('RYU', '经典', '普通技', "'=1+1"))
        self.assertEqual((row['命中帧差'], row['防御帧差'], row['备注']), ('D', '-1', 'First line\nSecond line'))
        self.assertEqual(row['原件SHA256'], data['pages'][0]['source_sha256'])


if __name__ == '__main__':
    unittest.main()
