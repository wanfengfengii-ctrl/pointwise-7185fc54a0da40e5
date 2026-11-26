from copy import deepcopy

from tests.support import ProjectTest


VALID = {'category': 'props', 'stations': ['A', 'B', 'C'], 'terminal': 'C'}


class RouteTests(ProjectTest):
    def test_publish_and_preview(self):
        preview = self.expect(200, self.site.office('POST', '/routes/preview', VALID))
        self.assertEqual([{'station': 'A', 'position': 1}, {'station': 'B', 'position': 2},
                          {'station': 'C', 'position': 3}], preview['stops'])
        self.assertEqual('C', preview['terminal'])
        self.expect(404, self.site.office('GET', '/routes/matinee/v1'))
        published = self.expect(201, self.site.office('POST', '/routes',
                                                     {**VALID, 'route': 'matinee', 'version': 'v1'}))
        self.assertEqual('v1', published['version'])
        self.assertEqual(preview['stops'], published['stops'])
        self.assertEqual(published, self.expect(200, self.site.office('GET', '/routes/matinee/v1')))
        other = {**VALID, 'route': 'matinee', 'version': 'v1', 'stations': ['C', 'B', 'A'], 'terminal': 'A'}
        self.expect(409, self.site.office('POST', '/routes', other))
        self.assertEqual(published, self.expect(200, self.site.office('GET', '/routes/matinee/v1')))

    def test_reject_unqualified_route(self):
        draft = {**VALID, 'stations': ['A', 'A', 'D']}
        problems = self.expect(422, self.site.office('POST', '/routes/preview', draft))['problems']
        self.assertEqual([
            {'code': 'duplicate_station', 'position': 2, 'station': 'A'},
            {'code': 'unqualified_station', 'position': 3, 'station': 'D'},
            {'code': 'wrong_terminal', 'position': 3, 'station': 'D'},
        ], problems)
        body = {**draft, 'route': 'illegal', 'version': 'v1'}
        self.assertEqual(problems, self.expect(422, self.site.office('POST', '/routes', body))['problems'])
        self.expect(404, self.site.office('GET', '/routes/illegal/v1'))
        empty = self.expect(422, self.site.office('POST', '/routes/preview', {**VALID, 'stations': []}))
        self.assertEqual([{'code': 'empty_route', 'position': None, 'station': None}], empty['problems'])

    def test_publish_revalidates(self):
        self.expect(200, self.site.office('POST', '/routes/preview', VALID))
        altered = {**VALID, 'route': 'checked', 'version': 'v1', 'stations': ['A', 'A', 'D']}
        refused = self.expect(422, self.site.office('POST', '/routes', altered))
        self.assertEqual({'duplicate_station', 'unqualified_station', 'wrong_terminal'},
                         {problem['code'] for problem in refused['problems']})
        self.expect(404, self.site.office('GET', '/routes/checked/v1'))
        self.expect(201, self.site.office('POST', '/routes', {**VALID, 'route': 'checked', 'version': 'v1'}))
        self.expect(200, self.site.office('POST', '/stations', {'station': 'B', 'categories': ['lights']}))
        stale = {**VALID, 'route': 'checked', 'version': 'v2'}
        problem = self.expect(422, self.site.office('POST', '/routes', stale))['problems']
        self.assertEqual([{'code': 'unqualified_station', 'position': 2, 'station': 'B'}], problem)
        self.expect(404, self.site.office('GET', '/routes/checked/v2'))
        released = self.expect(200, self.site.office('GET', '/routes/checked/v1'))
        self.assertEqual(['A', 'B', 'C'], released['stations'])

    def test_program_roundtrip(self):
        draft = {'revision': 'paper-test', 'segments': [
            {'segment': 'opening', 'cues': [{'cue': 'set-lantern', 'category': 'props', 'body': '\n纸灯  '}]},
            {'segment': 'change', 'cues': [{'cue': 'move-crate', 'category': 'props', 'body': '木箱'}]},
        ]}
        self.assertEqual(draft, self.expect(201, self.site.office('POST', '/programs', draft)))
        self.assertEqual(draft, self.expect(200, self.site.office('GET', '/programs/paper-test')))
        changed = deepcopy(draft)
        changed['segments'][0]['cues'][0]['body'] = '改稿'
        self.expect(409, self.site.office('POST', '/programs', changed))
        self.open_round(program='paper-test')
        self.assertEqual('\n纸灯  ', self.issue('original')['body'])

    def test_invalid_program(self):
        original = self.expect(200, self.site.office('GET', '/programs/paper-lantern-1'))
        blank = deepcopy(original)
        blank['revision'] = 'blank'
        blank['segments'][1]['cues'][0]['body'] = '  \n'
        failure = self.expect(400, self.site.office('POST', '/programs', blank))
        self.assertEqual('blank_cue_body', failure['error'])
        self.expect(404, self.site.office('GET', '/programs/blank'))
        unknown = deepcopy(original)
        unknown['revision'] = 'unknown-category'
        unknown['segments'][0]['cues'][0]['category'] = 'unregistered'
        failure = self.expect(400, self.site.office('POST', '/programs', unknown))
        self.assertEqual('unknown_category', failure['error'])
        self.expect(404, self.site.office('GET', '/programs/unknown-category'))
        self.assertEqual(original, self.expect(200, self.site.office('GET', '/programs/paper-lantern-1')))
