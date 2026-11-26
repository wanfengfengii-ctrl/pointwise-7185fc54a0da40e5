import json
import unittest

from settlement.office_http import SAMPLE_PATH
from tests.support import ProjectTest


class WorkdayTests(ProjectTest):
    sample = False

    def test_workday(self):
        seed = json.loads(SAMPLE_PATH.read_text(encoding='utf-8'))
        for station in seed['stations']:
            self.assertEqual(station, self.expect(200, self.site.office('POST', '/stations', station)))
        for program in seed['programs']:
            self.assertEqual(program, self.expect(201, self.site.office('POST', '/programs', program)))
        for route in seed['routes']:
            preview = self.expect(200, self.site.office('POST', '/routes/preview', route))
            published = self.expect(201, self.site.office('POST', '/routes', route))
            self.assertEqual(preview['stops'], published['stops'])
        self.open_round('evening')
        old = self.issue('lantern', round_id='evening')
        later = self.issue('crate', 'move-crate', round_id='evening')
        old_handoff = self.relay(old, ['A', 'B'])
        later_handoff = self.relay(later, ['A', 'B', 'C'])
        pending = self.status_of(old)
        measured = {'prefix': [item['station'] for item in pending['receipts']],
                    'next': pending['next_station'], 'state': pending['state']}
        expected = {'prefix': ['A', 'B'], 'next': 'C', 'state': 'missing'}
        self.assertEqual(expected, measured)
        self.assertEqual('settled', self.status_of(later)['state'])
        self.assertEqual([pending], self.close_round('evening', status=202)['unsettled'])
        old_last = self.receive('C', old, old_handoff[-1]['receipt'])
        self.assertEqual([1, 2], [later_handoff[-1]['receipt']['sequence'], old_last['receipt']['sequence']])
        signed = self.close_round('evening')
        manifest = self.manifest(signed['manifest_id'])
        actual_manifest = [{'issue': item['issue']['issue_id'], 'body': item['issue']['body'],
                            'version': item['issue']['version'],
                            'stations': [receipt['station'] for receipt in item['receipts']]}
                           for item in manifest['issues']]
        expected_manifest = [
            {'issue': 'evening:1', 'body': '  摆好纸灯\n', 'version': 'v1', 'stations': ['A', 'B', 'C']},
            {'issue': 'evening:2', 'body': '移走木箱', 'version': 'v1', 'stations': ['A', 'B', 'C']},
        ]
        self.assertEqual(expected_manifest, actual_manifest)
        report = {
            'case_id': 'v7.acceptance_order',
            'input': {'route': old['stations'], 'first_issue_initially_delivered_to': [
                result['receipt']['station'] for result in old_handoff],
                'terminal_completion_order': [later_handoff[-1]['receipt']['issue_id'],
                                              old_last['receipt']['issue_id']]},
            'expected': expected,
            'actual': measured,
            'downstream_expected': expected_manifest,
            'downstream_actual': actual_manifest,
            'code_paths': ['dispatch/issues.py', 'stations/receive.py', 'settlement/progress.py',
                           'settlement/close_round.py', 'settlement/export.py'],
            'oracle': '从三岗输入手推 A、B 后欠 C；从两次发单顺序手推清单先纸灯后木箱。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(report, ensure_ascii=False, separators=(',', ':')), flush=True)

    def test_bootstrap_preserves_edits(self):
        self.site.restart_office(sample=True)
        self.open_round()
        old = self.issue('o')
        first = self.receive('A', old)
        edit = {'station': 'B', 'categories': ['lights']}
        self.assertEqual(edit, self.expect(200, self.site.office('POST', '/stations', edit)))
        self.site.restart_office(sample=True)
        self.assertEqual(edit, self.expect(200, self.site.office('GET', '/stations/B')))
        rule = {'category': 'props', 'terminal': 'C', 'stations': ['A', 'B', 'C']}
        refused = self.expect(422, self.site.office('POST', '/routes/preview', rule))
        self.assertEqual([{'code': 'unqualified_station', 'position': 2, 'station': 'B'}], refused['problems'])
        saved_route = self.expect(200, self.site.office('GET', '/routes/props-line/v1'))
        self.assertEqual(['A', 'B', 'C'], saved_route['stations'])
        self.assertEqual(old, self.issue('o'))
        self.site.restart_station('A')
        self.assertEqual(first, self.receive('A', old))
        middle = self.receive('B', old, first['receipt'])
        self.receive('C', old, middle['receipt'])
        signed = self.close_round()
        snapshot = self.manifest(signed['manifest_id'])
        self.site.restart_office(sample=True)
        self.assertEqual(snapshot, self.manifest(signed['manifest_id']))
        self.assertEqual(edit, self.expect(200, self.site.office('GET', '/stations/B')))
        self.assertEqual(old, self.issue('o'))


if __name__ == '__main__':
    unittest.main(defaultTest='WorkdayTests.test_workday')
