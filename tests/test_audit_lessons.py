import unittest

from tools.audit_lessons import check_replay


class AuditTests(unittest.TestCase):
    def test_stale_or_unbacked_replay(self):
        row=dict(expected='a',actual='a',sha256='s')
        data=dict(pack_sha256='new',rows=[row])
        self.assertEqual(check_replay('whiff',data,'new',{'a'},{'s'}),1)
        for digest,ids,raw in [('old',{'a'},{'s'}),('new',set(),{'s'}),('new',{'a'},set())]:
            with self.assertRaises(ValueError):
                check_replay('whiff',data,digest,ids,raw)
        data['rows'].append(row)
        with self.assertRaises(ValueError):
            check_replay('whiff',data,'new',{'a'},{'s'})
        data['rows']=[dict(row,actual='-')]
        with self.assertRaises(ValueError):
            check_replay('block',data,'new',{'a'},{'s'})

    def test_spacing_miss_cannot_be_offered(self):
        data=dict(pack_sha256='p',records=[dict(sha256='s',hit=False,profile='a',offered=True)])
        with self.assertRaises(ValueError):
            check_replay('adviser',data,'p',{'a'},{'s'})
        data['records'][0]['offered']=False
        self.assertEqual(check_replay('adviser',data,'p',{'a'},{'s'}),1)
