import contextlib
import csv
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import official_command_check as check


URL = check.URL.format(slug='ryu')
FRAME_URL = URL.replace('/movelist', '/frame')


def sha(value):
    return hashlib.sha256(value).hexdigest()


def branch(command, icons, conditions=()):
    return dict(command=command, tokens=[dict(kind='text', value=t) if not t.endswith('.png')
                                        else dict(kind='button', value=t, file=t)
                                        for t in icons],
                conditions=list(conditions), has_input=bool(icons))


def move(name, icons, section='Special Moves', note=''):
    return dict(name=name, section=section, input=icons, note=note)


def frame(name, command, icons, category='Special Moves', conditions=(), alternate=None, uncertain=False):
    return dict(name=name, category=category, **branch(command, icons, conditions),
                alternate=alternate, command_uncertain=uncertain,
                raw=dict(command=command, notes='Frame table footnote', startup='5'))


class OfficialCommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.commands = self.root/'commands'
        for style in check.STYLES:
            (self.commands/style).mkdir(parents=True)

    def save_commands(self, classic, modern):
        receipt = dict(url=URL, started=123, format=2)
        for style, rows in (('classic', classic), ('modern', modern)):
            raw = json.dumps(dict(url=URL, style=style, rows=rows)).encode()
            (self.commands/style/'ryu.json').write_bytes(raw)
            receipt[style] = sha(raw)
        (self.commands/'ryu.json').write_text(json.dumps(receipt))

    def frames(self, classic, modern):
        pages, rows = [], []
        for style, items in (('classic',classic),('modern',modern)):
            if not items:
                continue
            source = sha(style.encode())
            pages.append(dict(slug='ryu', character_id=1, style=style, source_sha256=source,
                              source_url=FRAME_URL, row_count=len(items)))
            rows.extend(dict(**r, slug='ryu', character_id=1, style=style,
                             source_sha256=source, row=i) for i,r in enumerate(items,1))
        return dict(schema='footwork.official-frames.v1', pages=pages, rows=rows)

    def test_exact_row_and_bidirectional_unmatched_preserve_source_and_notes(self):
        self.save_commands([move('Wave','[key-d.png] [icon_punch_l.png]L', note='(Cancel with [key-u.png])'),
                            move('Single-name mismatch','[icon_kick_l.png]L'),
                            move('Assisted Combo','[modern_auto.png]', 'Assisted Combos')],
                           [move('Wave','[modern_sp.png]')])
        data = self.frames([frame('Wave','2LP',['key-d.png','icon_punch_l.png']),
                            frame('M Single-name mismatch','MK',['icon_kick_m.png']),
                            frame('Crouching Light Punch','2+LP',['key-d.png','icon_punch_l.png'],'Normal Moves'),
                            frame('Another name','LK',['icon_kick_l.png'])],
                           [frame('Wave','SP',['modern_sp.png'])])
        result = check.audit(data,self.commands)
        exact,family,missing,modern = result['movelist_rows']
        self.assertEqual(exact['status'],'same_name_icon_sequence_text_differs')
        self.assertEqual(exact['note'],'(Cancel with [key-u.png])')
        self.assertEqual(exact['input_display']['icons'],['key-d.png','icon_punch_l.png'])
        self.assertEqual(exact['note_display']['icons'],['key-u.png'])
        self.assertEqual(family['status'],'frame_variant_candidates')
        self.assertEqual({c['name_comparison'] for c in family['candidates']},
                         {'frame_variant_name','same_input_other_name'})
        self.assertEqual(missing['status'],'no_candidate')
        self.assertEqual(modern['status'],'same_name_icon_sequence')
        self.assertEqual(result['frame_rows'][2]['status'],'no_candidate')
        self.assertEqual(result['frame_rows'][2]['raw']['notes'],'Frame table footnote')
        self.assertFalse(result['complete'])

    def test_exact_conditional_alternate_without_flattening(self):
        self.save_commands([move('Wait','[key-r.png]',note='(During stance)')],
                           [move('Wave','[key-d.png][key-dr.png][key-r.png][key-plus.png][modern_l.png]L')])
        data = self.frames([frame('Wait','(During stance) 6',['(During stance)','key-r.png'],conditions=['(During stance)'])],
                           [frame('Wave','SP',['modern_sp.png'],alternate=branch(
                               '236+L',['key-d.png','key-dr.png','key-r.png','key-plus.png','modern_l.png']))])
        result = check.audit(data,self.commands)
        self.assertEqual([r['status'] for r in result['movelist_rows']],['same_name_icon_sequence']*2)
        branches = result['movelist_rows'][1]['candidates'][0]['branches']
        self.assertEqual([(b['field'], b['input_comparison']) for b in branches],
                         [('primary','different_input'),('alternate','exact_icon_sequence')])

    def test_generic_unknown_grouping_and_duplicate_rows_not_exact(self):
        self.save_commands([move('Kick','[icon_kick.png]'),
                            move('Grouped','([key-r.png][key-or.png][key-d.png])'),
                            move('Unknown','[unknown.png]'),
                            move('Two','[icon_punch_h.png]H')],
                           [move('Other','[modern_sp.png]')])
        data = self.frames([frame('L Kick','LK',['icon_kick_l.png']),
                            frame('Grouped','6 / 2',['key-r.png','key-or.png','key-d.png']),
                            frame('Unknown','?',['unknown.png'],uncertain=True),
                            frame('Two','HP',['icon_punch_h.png']),
                            frame('Two','HP',['icon_punch_h.png'],conditions=['(When near opponent)'])],
                           [frame('Other','SP',['modern_sp.png'])])
        rows = check.audit(data,self.commands)['movelist_rows']
        self.assertEqual(rows[0]['status'],'frame_variant_candidates')
        self.assertEqual(rows[0]['candidates'][0]['branches'][0]['input_comparison'],'generic_strength_pattern')
        self.assertEqual(rows[1]['status'],'same_name_input_differs_or_unparsed')
        self.assertEqual(rows[1]['candidates'][0]['branches'][0]['input_comparison'],'same_icons_different_grouping')
        self.assertEqual(rows[2]['candidates'][0]['branches'][0]['input_comparison'],'unparsed_input')
        self.assertEqual(rows[3]['status'],'multiple_same_name_icon_candidates')

    def test_strength_level_and_direction_variants_are_candidates_only(self):
        variants = [
            ('Yoga Inferno','SA1 L Yoga Inferno','Super Arts'),
            ('Psycho Knuckle','Psycho Knuckle(Lv2)','Unique Attacks'),
            ('Vanishing Sun','Vanishing Sun (Backward)','Special Moves'),
        ]
        for name, variant, section in variants:
            with self.subTest(name=name):
                command = move(name,'[icon_punch_l.png]L',section)
                self.save_commands([command],[move('Other','[modern_sp.png]')])
                data = self.frames([frame(variant,'LP',['icon_punch_l.png'],section)],
                                   [frame('Other','SP',['modern_sp.png'])])
                row = check.audit(data,self.commands)['movelist_rows'][0]
                self.assertEqual(row['status'],'frame_variant_candidates')
                self.assertEqual(row['candidates'][0]['name_comparison'],'frame_variant_name')
                self.assertEqual(row['candidates'][0]['branches'][0]['input_comparison'],'exact_icon_sequence')

    def test_wrong_page_or_uncommitted_pair_not_used(self):
        self.save_commands([move('Wave','[icon_punch_l.png]L')],
                           [move('Wave','[modern_sp.png]')])
        data = self.frames([frame('Wave','LP',['icon_punch_l.png'])],
                           [frame('Wave','SP',['modern_sp.png'])])
        path = self.commands/'modern/ryu.json'
        raw = json.loads(path.read_bytes())
        raw['style'] = 'classic'
        changed = json.dumps(raw).encode()
        path.write_bytes(changed)
        result = check.audit(data,self.commands)
        self.assertIn('SHA mismatch',result['source_errors'][0]['error'])
        self.assertEqual(result['movelist_rows'],[])
        self.assertEqual([r['status'] for r in result['frame_rows']],['movelist_page_missing']*2)
        receipt_path = self.commands/'ryu.json'
        receipt = json.loads(receipt_path.read_bytes())
        receipt['modern'] = sha(changed)
        receipt_path.write_text(json.dumps(receipt))
        result = check.audit(data,self.commands)
        self.assertIn('identity mismatch',result['source_errors'][0]['error'])
        receipt_path.unlink()
        result = check.audit(data,self.commands)
        self.assertEqual(result['source_errors'],[])
        self.assertEqual(result['movelist_rows'],[])
        self.assertFalse(result['complete'])

    def test_legacy_receipt_and_empty_input_rejected(self):
        classic = [move('Wave','[icon_punch_l.png]L')]
        modern = [move('Wave','[modern_sp.png]')]
        data = self.frames([frame('Wave','LP',['icon_punch_l.png'])],
                           [frame('Wave','SP',['modern_sp.png'])])
        receipt_path = self.commands/'ryu.json'
        for version in (None, 1, '2', True):
            self.save_commands(classic, modern)
            receipt = json.loads(receipt_path.read_bytes())
            if version is None:
                receipt.pop('format')
            else:
                receipt['format'] = version
            receipt_path.write_text(json.dumps(receipt))
            result = check.audit(data,self.commands)
            self.assertIn('requires format 2',result['source_errors'][0]['error'])
            self.assertEqual(result['movelist_rows'],[])
        self.save_commands(classic, [move('Wave','  ')])
        result = check.audit(data,self.commands)
        self.assertIn('empty input',result['source_errors'][0]['error'])
        self.assertEqual(result['movelist_rows'],[])

    def test_cli_complete_refers_to_source_pages_not_row_agreement(self):
        self.save_commands([move('Only movelist','[icon_punch_l.png]L')],
                           [move('No match','[modern_sp.png]')])
        data = self.frames([frame('Frame only','LK',['icon_kick_l.png'])],
                           [frame('Wave','M',['modern_m.png'])])
        file = self.root/'frames.json'
        file.write_text(json.dumps(data))
        output = self.root/'output'
        with patch.object(check,'ROSTER',{'ryu':1}), patch('sys.argv',[
                'official_command_check',str(file),str(self.commands),'--out',str(output),'--require-complete']):
            with contextlib.redirect_stdout(io.StringIO()):
                check.main()
            result = json.loads((output/'official-command-check.json').read_bytes())
            self.assertTrue(result['complete'])
            self.assertEqual(result['frame_export_sha256'],sha(file.read_bytes()))
            with (output/'frame-command-check.csv').open(encoding='utf-8-sig') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[0]['status'],'no_candidate')
            data['pages'].pop()
            data['rows'].pop()
            file.write_text(json.dumps(data))
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                check.main()
            self.assertFalse(json.loads((output/'official-command-check.json').read_bytes())['complete'])

    def test_frame_identity_and_missing_row_rejected(self):
        data = self.frames([frame('Wave','LP',['icon_punch_l.png'])],[])
        data['rows'][0]['row'] = 2
        with self.assertRaisesRegex(ValueError,'row count/indices'):
            check.audit(data,self.commands)
        data['rows'][0]['row'] = 1
        data['rows'][0]['character_id'] = 2
        with self.assertRaisesRegex(ValueError,'row disagrees'):
            check.audit(data,self.commands)


if __name__ == '__main__':
    unittest.main()
