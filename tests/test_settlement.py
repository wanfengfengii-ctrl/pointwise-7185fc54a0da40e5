from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected

from tests.support import ProjectTest, resource


class SettlementTests(ProjectTest):
    def test_two_issues_distinct_progress(self):
        self.open_round()
        old = self.issue('o')
        other = self.issue('p', 'move-crate')
        partial = self.relay(old, ['A', 'B'])
        complete = self.relay(other, ['A', 'B', 'C'])
        status = self.status_of(old)
        self.assertEqual(('missing', 'C'), (status['state'], status['next_station']))
        self.assertEqual([reply['receipt'] for reply in partial], status['receipts'])
        self.fact('C', old, status=404)
        status = self.status_of(other)
        self.assertEqual(('settled', None), (status['state'], status['next_station']))
        self.assertEqual([reply['receipt'] for reply in complete], status['receipts'])

    def test_finish_waits_for_last_station(self):
        self.open_round()
        old = self.issue('o')
        partial = self.relay(old, ['A', 'B'])
        waiting = self.close_round(status=202)
        self.assertEqual('stopped', waiting['state'])
        self.assertEqual([('show:1', 'missing', 'C')], [
            (item['issue']['issue_id'], item['state'], item['next_station']) for item in waiting['unsettled']])
        self.expect(404, self.site.office('GET', '/manifests/show:manifest'))
        self.issue('new', status=409)
        self.assertEqual(old, self.issue('o'))
        last = self.receive('C', old, partial[-1]['receipt'])
        signed = self.close_round()
        self.assertEqual(signed, self.close_round())
        saved = self.manifest(signed['manifest_id'])
        self.assertEqual([old], [entry['issue'] for entry in saved['issues']])
        self.assertEqual([reply['receipt'] for reply in [*partial, last]], saved['issues'][0]['receipts'])

    def test_evidence_gap(self):
        self.open_round()
        old = self.issue('o')
        actual = self.relay(old, ['A', 'B', 'C'])
        self.site.stop_station('B')
        self.assertEqual(actual[-1]['receipt'], self.fact('C', old)['receipt'])
        pending = self.status_of(old)
        self.assertEqual(('pending', 'B'), (pending['state'], pending['next_station']))
        self.assertEqual([actual[0]['receipt']], pending['receipts'])
        waiting = self.close_round(status=202)
        self.assertEqual([pending], waiting['unsettled'])
        self.expect(404, self.site.office('GET', '/manifests/show:manifest'))
        self.site.restart_station('B')
        signed = self.close_round()
        self.assertEqual([item['receipt'] for item in actual],
                         self.manifest(signed['manifest_id'])['issues'][0]['receipts'])

    def test_stop_replay(self):
        self.open_round()
        lost = self.site.office_gate.arm('drop', 'POST', '/issues')
        with self.assertRaises(RemoteDisconnected):
            self.issue('lost')
        self.assertTrue(lost.seen.is_set())
        self.assertEqual(200, lost.result[0])
        self.assertEqual(1, len(self.close_round(status=202)['unsettled']))
        self.site.restart_office()
        old = self.issue('lost')
        self.assertEqual(lost.result[1], old)
        self.issue('lost', 'move-crate', status=409)
        self.issue('fresh', status=409)
        self.relay(old, ['A', 'B', 'C'])
        signed = self.close_round()
        self.assertEqual([old], [item['issue'] for item in self.manifest(signed['manifest_id'])['issues']])

    def test_stop_fence(self):
        self.open_round()
        old = self.issue('o')
        gate = self.site.station_gates['A'].arm('hold', 'GET', resource('facts', old['issue_id']))
        with ThreadPoolExecutor(max_workers=1) as pool:
            closing = pool.submit(self.close_round)
            try:
                self.assertTrue(gate.seen.wait(5))
                self.issue('new', status=409)
                self.relay(old, ['A', 'B', 'C'])
            finally:
                gate.resume.set()
            signed = closing.result(timeout=10)
        self.assertEqual([old], [item['issue'] for item in self.manifest(signed['manifest_id'])['issues']])

    def test_empty_round(self):
        self.open_round(load=False)
        signed = self.close_round()
        self.assertEqual({'manifest_id': 'show:manifest', 'round_id': 'show', 'issues': []},
                         self.manifest(signed['manifest_id']))
        self.assertEqual(signed, self.close_round())
        self.issue('late', status=409)

    def test_acceptance_order(self):
        self.open_round()
        old = self.issue('o')
        other = self.issue('p', 'move-crate')
        late_issue_first = self.relay(other, ['A', 'B', 'C'])
        first_issue_last = self.relay(old, ['A', 'B', 'C'])
        self.assertEqual((1, 2), (late_issue_first[-1]['receipt']['sequence'],
                                  first_issue_last[-1]['receipt']['sequence']))
        signed = self.close_round()
        entries = self.manifest(signed['manifest_id'])['issues']
        self.assertEqual([old, other], [item['issue'] for item in entries])
        self.assertEqual([[1, 2, 3], [1, 2, 3]],
                         [[receipt['position'] for receipt in item['receipts']] for item in entries])

    def test_manifest_is_frozen_across_rounds(self):
        self.open_round()
        old = self.issue('o')
        self.relay(old, ['A', 'B', 'C'])
        signed = self.close_round()
        snapshot = self.manifest(signed['manifest_id'])
        revised = {'revision': 'paper-lantern-2', 'segments': [
            {'segment': 'opening', 'cues': [{'cue': 'set-lantern', 'category': 'props', 'body': '换用暖色纸灯'}]},
        ]}
        self.expect(201, self.site.office('POST', '/programs', revised))
        self.open_round('next', 'v2', program='paper-lantern-2')
        new = self.issue('new', round_id='next')
        self.assertEqual(('v2', '换用暖色纸灯'), (new['version'], new['body']))
        new_receipts = self.relay(new, ['A', 'C', 'B'])
        self.assertEqual(['C', 'B', None], [result['next_station'] for result in new_receipts])
        self.close_round('next')
        self.site.stop_station('C')
        self.site.restart_office()
        self.assertEqual(snapshot, self.manifest(signed['manifest_id']))
        self.assertEqual(signed, self.close_round())
        self.assertEqual(snapshot['issues'][0], self.status_of(old))
        entry = snapshot['issues'][0]
        self.assertEqual(('v1', '  摆好纸灯\n'), (entry['issue']['version'], entry['issue']['body']))
        self.assertEqual(['A', 'B', 'C'], [receipt['station'] for receipt in entry['receipts']])
        self.expect(404, self.site.office('GET', '/manifests/no-such-manifest'))

    def test_closed_manifest_replay(self):
        self.open_round()
        old = self.issue('o')
        self.relay(old, ['A', 'B', 'C'])
        gate = self.site.office_gate.arm('drop', 'POST', '/rounds/show/close')
        with self.assertRaises(RemoteDisconnected):
            self.close_round()
        self.assertEqual(200, gate.result[0])
        for station in ('A', 'B', 'C'):
            self.site.stop_station(station)
        self.site.restart_office()
        result = self.close_round()
        self.assertEqual(gate.result[1], result)
        self.assertEqual(old, self.manifest(result['manifest_id'])['issues'][0]['issue'])
