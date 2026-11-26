from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http.client import RemoteDisconnected

from tests.support import ProjectTest


class RelayTests(ProjectTest):
    def test_fixed_round_relay(self):
        self.open_round()
        old = self.issue('o')
        self.assertEqual(old, self.issue('o'))
        self.assertEqual((1, 'v1', '  摆好纸灯\n'), (old['sequence'], old['version'], old['body']))
        replies = self.relay(old, ['A', 'B', 'C'])
        self.assertEqual(['B', 'C', None], [result['next_station'] for result in replies])
        receipts = [result['receipt'] for result in replies]
        self.assertEqual(['A', 'B', 'C'], [receipt['station'] for receipt in receipts])
        self.assertEqual([1, 2, 3], [receipt['position'] for receipt in receipts])
        self.assertEqual([None, receipts[0]['receipt_id'], receipts[1]['receipt_id']],
                         [receipt['previous_id'] for receipt in receipts])
        self.assertEqual('settled', self.status_of(old)['state'])
        single = self.issue('light', 'warm-light', route='lights-line')
        light = self.receive('D', single)
        self.assertIsNone(light['next_station'])
        self.assertEqual(1, light['receipt']['position'])

    def test_issue_retries(self):
        self.open_round()
        old = self.issue('same')
        self.site.restart_office()
        self.assertEqual(old, self.issue('same'))
        self.issue('same', 'move-crate', status=409)
        self.issue('same', route='lights-line', status=409)
        self.assertEqual(2, self.issue('new', 'move-crate')['sequence'])
        self.open_round('matinee')
        self.assertEqual(1, self.issue('same', round_id='matinee')['sequence'])

    def test_unknown_issue_inputs(self):
        self.open_round()
        self.issue('unknown', 'not-a-cue', status=404)
        self.issue('unknown', route='absent', status=404)
        self.issue('unknown', route='lights-line', status=404)
        self.assertEqual(1, self.issue('unknown')['sequence'])
        self.expect(404, self.site.office('GET', '/issues/no-record'))

    def test_open_conflicts(self):
        body = {'round': 'show', 'program': 'missing', 'routes': []}
        self.expect(409, self.site.office('POST', '/rounds', body))
        body['program'] = 'paper-lantern-1'
        body['routes'] = [{'route': 'props-line', 'version': 'missing'}]
        self.expect(409, self.site.office('POST', '/rounds', body))
        self.expect(404, self.site.office('GET', '/rounds/show'))
        view = self.open_round()
        body['routes'] = [{'route': 'props-line', 'version': 'v2'}]
        self.expect(409, self.site.office('POST', '/rounds', body))
        saved = self.expect(200, self.site.office('GET', '/rounds/show'))
        self.assertEqual({'state': 'open', 'view': view}, saved)

    def test_fixed_release(self):
        newer = self.expect(200, self.site.office('GET', '/routes/props-line/v2'))
        self.assertEqual(['A', 'C', 'B'], newer['stations'])
        self.open_round(version='v1')
        old = self.issue('o')
        self.assertEqual(('v1', ['A', 'B', 'C']), (old['version'], old['stations']))
        first = self.receive('A', old)
        middle = self.receive('B', old, first['receipt'])
        self.assertEqual('C', middle['next_station'])
        self.assertIsNone(self.receive('C', old, middle['receipt'])['next_station'])

    def test_station_view_conflict(self):
        first = self.open_round(version='v1')
        other = self.open_round('next', 'v2', load=False)
        changed = deepcopy(first)
        changed['routes'][0] = other['routes'][0]
        before = self.load_view('B', first)
        self.site.restart_station('B')
        self.assertEqual('fixed_view_conflict', self.load_view('B', changed, status=409)['error'])
        self.assertEqual(before, self.load_view('B', first))
        old = self.issue('o')
        self.assertEqual('C', self.relay(old, ['A', 'B'])[-1]['next_station'])

    def test_offline_handoff(self):
        self.open_round()
        old = self.issue('o')
        self.site.stop_office()
        self.expect(503, self.site.office('GET', '/rounds/show'))
        self.site.restart_station('B')
        replies = self.relay(old, ['A', 'B', 'C'])
        self.assertEqual(['B', 'C', None], [reply['next_station'] for reply in replies])
        self.site.restart_office()
        verified = self.status_of(old)
        self.assertEqual('settled', verified['state'])
        self.assertEqual([reply['receipt'] for reply in replies], verified['receipts'])

    def test_missing_or_cross_issue_predecessor(self):
        self.open_round()
        old = self.issue('o')
        other = self.issue('p', 'move-crate')
        unrelated = self.receive('A', other)['receipt']
        waiting = self.receive('B', old, request='retry', status=202)
        self.assertEqual('A', waiting['previous_station'])
        self.receive('B', old, unrelated, request='retry', status=409)
        self.receive('D', old, status=409)
        self.receive('A', old, unrelated, status=409)
        self.fact('B', old, status=404)
        correct = self.receive('A', old)['receipt']
        self.receive('C', old, correct, status=409)
        accepted = self.receive('B', old, correct, request='retry')
        self.assertEqual(correct['receipt_id'], accepted['receipt']['previous_id'])
        self.assertEqual(1, accepted['receipt']['sequence'])

    def test_receipt_retry_after_restart(self):
        self.open_round()
        old = self.issue('o')
        first = self.receive('A', old)['receipt']
        gate = self.site.station_gates['B'].arm('drop', 'POST', '/receipts')
        with self.assertRaises(RemoteDisconnected):
            self.receive('B', old, first, request='lost')
        self.assertTrue(gate.seen.is_set())
        self.assertEqual(200, gate.result[0])
        self.site.restart_station('B')
        replay = self.receive('B', old, first, request='lost')
        self.assertEqual(gate.result[1], replay)
        self.receive('B', old, request='lost', status=409)
        self.assertEqual({'receipt': replay['receipt']}, self.fact('B', old))
        next_issue = self.issue('p')
        second = self.relay(next_issue, ['A', 'B'])[-1]['receipt']
        self.assertEqual(2, second['sequence'])

    def test_same_receipt_new_request(self):
        self.open_round()
        old = self.issue('o')
        first = self.receive('A', old)['receipt']
        gate = self.site.station_gates['B'].arm('drop', 'POST', '/receipts')
        with self.assertRaises(RemoteDisconnected):
            self.receive('B', old, first, request='first')
        self.assertEqual(200, gate.result[0])
        self.site.restart_station('B')
        duplicate = self.receive('B', old, first, request='another')
        self.assertEqual(gate.result[1], duplicate)
        self.assertEqual(duplicate, self.receive('B', old, first, request='first'))
        self.assertEqual(duplicate, self.receive('B', old, first, request='another'))
        self.receive('B', old, request='another', status=409)
        self.assertEqual({'receipt': duplicate['receipt']}, self.fact('B', old))
        other = self.issue('p', 'move-crate')
        self.assertEqual(2, self.relay(other, ['A', 'B'])[-1]['receipt']['sequence'])

    def test_held_handoff_allows_independent_route(self):
        self.open_round()
        old = self.issue('o')
        previous = self.relay(old, ['A', 'B'])[-1]['receipt']
        gate = self.site.station_gates['C'].arm(
            'hold', 'POST', '/receipts', lambda body: body['issue']['issue_id'] == old['issue_id'])
        with ThreadPoolExecutor(max_workers=1) as pool:
            work = pool.submit(self.receive, 'C', old, previous)
            try:
                self.assertTrue(gate.seen.wait(5))
                self.assertEqual('C', self.status_of(old)['next_station'])
                light = self.issue('light', 'warm-light', route='lights-line')
                self.relay(light, ['D'])
                self.assertEqual('settled', self.status_of(light)['state'])
            finally:
                gate.resume.set()
            self.assertIsNone(work.result(timeout=10)['next_station'])
        self.assertEqual('settled', self.status_of(old)['state'])
