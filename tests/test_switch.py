import json
import unittest
from http.client import RemoteDisconnected

from tests.support import ProjectTest, resource


SWITCH_BODY = {'round': 'show', 'route': 'props-line', 'from_version': 'v1',
               'to_version': 'v2', 'request': 'change-props'}


class SwitchDrillTests(ProjectTest):
    def post_switch(self, body=None):
        return self.site.office('POST', '/switches', dict(SWITCH_BODY if body is None else body))

    def get_switch(self, request='change-props', status=200):
        return self.expect(status, self.site.office('GET', resource('switches', request)))

    def issue_version(self, request, cue='move-crate', version='v2', route='props-line',
                      round_id='show', status=200):
        body = {'round': round_id, 'cue': cue, 'route': route, 'request': request}
        if version is not None:
            body['version'] = version
        return self.expect(status, self.site.office('POST', '/issues', body))

    def request_pending_switch(self):
        # 让新版上的一个工位暂不可达，申请保持待启用
        self.site.stop_station('B')
        pending = self.expect(202, self.post_switch())
        self.site.restart_station('B')
        self.assertEqual('pending', pending['state'])
        return pending

    def activate_switch(self):
        status, body = self.post_switch()
        self.assertIn(status, (200, 202))
        if status == 202:
            self.assertEqual('pending', body['state'])
            body = self.expect(200, self.post_switch())
        self.assertEqual('active', body['state'])
        return body

    def test_switch_drill(self):
        self.open_round()
        old = self.issue('lantern')
        old_handoff = self.relay(old, ['A', 'B'])
        missing = self.status_of(old)
        self.assertEqual(('missing', 'C'), (missing['state'], missing['next_station']))

        # 新版工位暂不可达：申请保持待启用，灯光线照常首发并在 D 结清
        self.site.stop_station('B')
        pending = self.expect(202, self.post_switch())
        self.assertEqual({**SWITCH_BODY, 'state': 'pending'}, pending)
        self.assertEqual(pending, self.get_switch(status=202))
        light = self.issue('warm', 'warm-light', route='lights-line')
        self.receive('D', light)
        self.assertEqual('settled', self.status_of(light)['state'])

        # 工位恢复后按原号续办，核实各岗依据后启用
        self.site.restart_station('B')
        active = self.expect(200, self.post_switch())
        self.assertEqual({**SWITCH_BODY, 'state': 'active'}, active)
        self.assertEqual(active, self.get_switch())
        # 同号同参复领原结果
        self.assertEqual(active, self.expect(200, self.post_switch()))

        # 旧单 O 仍欠 C 时即可发新版 N
        new = self.issue_version('crate')
        self.assertEqual(('v2', ['A', 'C', 'B']), (new['version'], new['stations']))
        self.assertEqual(3, new['sequence'])

        # 停舞监，离线凭原单和紧邻前站接力；C 收尾 O
        self.site.stop_office()
        old_last = self.receive('C', old, old_handoff[-1]['receipt'])
        self.assertIsNone(old_last['next_station'])
        # 丢弃 C 的回包并按原目录重开，仍领同一首执
        self.site.restart_office()

        # N 在 A 实收后应交 C；B 缺前证等待，拿 O 的乙首执来办 N 冲突
        n_a = self.receive('A', new)
        self.assertEqual('C', n_a['next_station'])
        waiting = self.receive('B', new, status=202)
        self.assertEqual({'state': 'waiting_predecessor', 'previous_station': 'C'}, waiting)
        self.receive('B', new, old_handoff[-1]['receipt'], status=409)
        # 启用以后舞监离线，工位凭已取得的本地依据继续接力
        self.site.stop_office()
        n_c = self.receive('C', new, n_a['receipt'])
        self.assertEqual('B', n_c['next_station'])
        n_b = self.receive('B', new, n_c['receipt'])
        self.assertIsNone(n_b['next_station'])
        self.site.restart_office()

        # 启用后首次旧版请求冲突；重投 O 原发单请求仍得 v1 首执
        self.issue_version('late-old', cue='set-lantern', version='v1', status=409)
        self.issue_version('lantern', cue='set-lantern', version=None, status=200)
        self.assertEqual(old, self.issue('lantern'))

        # 结轮：按实际发单顺序 O、灯光单、N，单内按各自站序
        signed = self.close_round()
        manifest = self.manifest(signed['manifest_id'])
        actual = [{'issue': item['issue']['issue_id'], 'version': item['issue']['version'],
                   'stations': [receipt['station'] for receipt in item['receipts']]}
                  for item in manifest['issues']]
        expected = [
            {'issue': 'show:1', 'version': 'v1', 'stations': ['A', 'B', 'C']},
            {'issue': 'show:2', 'version': 'v1', 'stations': ['D']},
            {'issue': 'show:3', 'version': 'v2', 'stations': ['A', 'C', 'B']},
        ]
        self.assertEqual(expected, actual)
        # 结轮后申请仍可复领，查单沿用签存内容
        self.assertEqual(active, self.expect(200, self.post_switch()))
        self.assertEqual(manifest['issues'][2], self.status_of(new))

        report = {
            'case_id': 'v8.switch_drill',
            'input': {'from': old['stations'], 'to': new['stations'],
                      'issued': ['lantern', 'warm', 'crate']},
            'expected': expected,
            'actual': actual,
            'code_paths': ['dispatch/switches.py', 'dispatch/issues.py',
                           'stations/switch_basis.py', 'stations/round_manifest.py',
                           'settlement/switch_delivery.py', 'settlement/progress.py'],
            'oracle': '同轮 v1→v2 换线一次；O 按 A→B→C 收尾，N 按 A→C→B 接力，清单按发单顺序。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(report, ensure_ascii=False, separators=(',', ':')),
              flush=True)

    def test_pending_holds_target_issue_until_settled(self):
        self.open_round()
        old = self.issue('lantern')
        self.request_pending_switch()
        # 候换目标版暂缓，不签原单、不占首发序次
        self.assertEqual({'state': 'pending'}, self.issue_version('crate', status=202))
        # 旧版仍可照常受理
        second = self.issue('second', cue='move-crate')
        self.assertEqual(('v1', 2), (second['version'], second['sequence']))
        self.relay(old, ['A', 'B', 'C'])
        self.relay(second, ['A', 'B', 'C'])
        # 旧单实收齐后续办启用，再发 N，序次接续
        active = self.expect(200, self.post_switch())
        self.assertEqual('active', active['state'])
        new = self.issue_version('crate')
        self.assertEqual(3, new['sequence'])
        self.relay(new, ['A', 'C', 'B'])
        self.assertEqual('settled', self.status_of(new)['state'])
        self.close_round()

    def test_hold_does_not_consume_sequence(self):
        self.open_round()
        self.request_pending_switch()
        self.issue_version('crate', status=202)
        light = self.issue('warm', 'warm-light', route='lights-line')
        self.assertEqual(1, light['sequence'])

    def test_switch_conflicts(self):
        self.open_round()
        self.site.stop_station('B')
        self.expect(202, self.post_switch())
        self.site.restart_station('B')
        # 同轮同线路第二份申请
        other = {**SWITCH_BODY, 'request': 'second-change'}
        self.assertEqual(409, self.post_switch(other)[0])
        # 同号异参
        changed = {**SWITCH_BODY, 'to_version': 'v9'}
        self.assertEqual(409, self.post_switch(changed)[0])
        # 起版不符
        wrong_from = {**SWITCH_BODY, 'request': 'x1', 'from_version': 'v2'}
        self.assertEqual(409, self.post_switch(wrong_from)[0])
        # 目标版不存在 / 类别不同
        missing = {**SWITCH_BODY, 'request': 'x2', 'to_version': 'nope'}
        self.assertEqual(409, self.post_switch(missing)[0])
        lights = {**SWITCH_BODY, 'request': 'x3', 'route': 'lights-line'}
        self.assertEqual(409, self.post_switch(lights)[0])
        # 未知轮
        unknown = {**SWITCH_BODY, 'round': 'matinee', 'request': 'x4'}
        self.assertEqual(404, self.post_switch(unknown)[0])
        # 形态错误沿用 400
        malformed = {**SWITCH_BODY, 'request': 'bad id!'}
        self.assertEqual(400, self.post_switch(malformed)[0])
        # GET 只读，未知申请 404
        self.expect(404, self.site.office('GET', resource('switches', 'absent')))
        # 申请号在舞监服务内唯一：跨轮重号也冲突
        self.open_round('matinee')
        cross_round = {**SWITCH_BODY, 'round': 'matinee'}
        self.assertEqual(409, self.post_switch(cross_round)[0])

    def test_issue_version_rules_while_pending(self):
        self.open_round()
        self.request_pending_switch()
        # 候换目标与有资格版以外的版号
        self.issue_version('strange', version='v9', status=409)
        # 显式旧版在候换期间仍可受理
        old = self.issue_version('old-explicit', cue='set-lantern', version='v1')
        self.assertEqual('v1', old['version'])
        # 省略 version 等同开轮版 v1
        implicit = self.issue('implicit', cue='move-crate')
        self.assertEqual('v1', implicit['version'])
        # 同号异参冲突
        self.issue_version('old-explicit', cue='move-crate', version='v1', status=409)
        self.issue_version('old-explicit', cue='set-lantern', version='v2', status=409)

    def test_switch_blocked_after_stop_and_reclaim_after_close(self):
        self.open_round()
        old = self.issue('lantern')
        handoff = self.relay(old, ['A', 'B'])
        self.close_round(status=202)
        # 尚未启用但轮已停发：申请 409
        self.assertEqual(409, self.post_switch()[0])
        # 已受理原单仍可复领并接力，结轮后申请复领仍被拒（从未生效）
        self.assertEqual(old, self.issue('lantern'))
        last = self.receive('C', old, handoff[-1]['receipt'])
        self.assertIsNone(last['next_station'])
        self.close_round()
        self.assertEqual(409, self.post_switch()[0])

    def test_restart_keeps_switch_state(self):
        self.open_round()
        self.request_pending_switch()
        self.site.restart_office()
        self.assertEqual('pending', self.get_switch(status=202)['state'])
        active = self.expect(200, self.post_switch())
        self.site.restart_office()
        self.assertEqual(active, self.get_switch())
        new = self.issue_version('crate')
        self.assertEqual('v2', new['version'])

    def test_station_basis_persistence_and_conflict(self):
        self.open_round()
        active = self.activate_switch()
        new = self.issue_version('crate')
        # 重开工位后本地依据仍在，离线接力可继续
        self.site.restart_station('A')
        self.site.restart_station('C')
        first = self.receive('A', new)
        self.site.stop_office()
        second = self.receive('C', new, first['receipt'])
        third = self.receive('B', new, second['receipt'])
        self.assertIsNone(third['next_station'])
        self.site.restart_office()
        self.assertEqual('settled', self.status_of(new)['state'])
        self.assertEqual(active, self.get_switch())

    def test_lost_activation_response_is_idempotent(self):
        self.open_round()
        self.request_pending_switch()
        gate = self.site.office_gate.arm('drop', 'POST', '/switches')
        with self.assertRaises(RemoteDisconnected):
            self.post_switch()
        self.assertTrue(gate.seen.is_set())
        self.assertEqual(200, gate.result[0])
        self.site.restart_office()
        self.assertEqual(gate.result[1], self.expect(200, self.post_switch()))


if __name__ == '__main__':
    unittest.main()
