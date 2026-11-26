from dataclasses import dataclass, field
from http.client import HTTPException
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from typing import Optional
import unittest
from urllib.parse import quote

from relay_core import JsonHandler, json_request
from settlement.office_http import serve_office
from stations.http_service import serve_station


TEST_KEY = b'workday-test-key-only-for-isolated-local-tests'
STATIONS = ('A', 'B', 'C', 'D')


def resource(collection, identifier):
    return f'/{collection}/' + quote(identifier, safe='')


class Listener:
    def __init__(self, server):
        self.server = server
        self.url = f'http://127.0.0.1:{server.server_port}'
        self.thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        if self.thread.is_alive():
            raise RuntimeError('HTTP listener did not stop')


@dataclass
class Interception:
    action: str
    method: str
    path: str
    predicate: object = None
    seen: Event = field(default_factory=Event)
    resume: Event = field(default_factory=Event)
    result: Optional[tuple] = None

    def matches(self, method, path, body):
        return (self.method == method and self.path == path
                and (self.predicate is None or self.predicate(body)))


class ProxyHandler(JsonHandler):
    def dispatch(self, method, parts, body):
        return self.server.gate.forward(method, self.path, body)


class HttpGate:
    def __init__(self):
        self.target = None
        self._lock = Lock()
        self._rule = None
        server = ThreadingHTTPServer(('127.0.0.1', 0), ProxyHandler)
        server.gate = self
        self.listener = Listener(server)
        self.url = self.listener.url

    def arm(self, action, method, path, predicate=None):
        if action not in ('hold', 'drop'):
            raise ValueError('unknown interception action')
        rule = Interception(action, method, path, predicate)
        with self._lock:
            if self._rule is not None:
                raise RuntimeError('proxy already has an armed interception')
            self._rule = rule
        return rule

    def forward(self, method, path, body):
        with self._lock:
            rule = self._rule
            if rule is not None and rule.matches(method, path, body):
                self._rule = None
            else:
                rule = None
        if rule is not None and rule.action == 'hold':
            rule.seen.set()
            if not rule.resume.wait(8):
                return 504, {'error': 'fixture_hold_expired'}
        target = self.target
        if target is None:
            return 503, {'error': 'upstream_unavailable'}
        try:
            result = json_request(target, method, path, body if method == 'POST' else None, timeout=20)
        except (OSError, HTTPException, ValueError):
            return 503, {'error': 'upstream_unavailable'}
        if rule is not None:
            rule.result = result
            if rule.action == 'drop':
                rule.seen.set()
                return None
        return result

    def close(self):
        self.listener.close()


class Site:
    def __init__(self, root):
        self.root = root
        self.station_gates = {}
        self.station_servers = {}
        self.office_gate = None
        self.office_server = None

    def start(self, sample):
        self.office_gate = HttpGate()
        for station in STATIONS:
            self.station_gates[station] = HttpGate()
            self.restart_station(station, key=TEST_KEY)
        self.restart_office(key=TEST_KEY, sample=sample)

    def stop_station(self, station):
        self.station_gates[station].target = None
        listener = self.station_servers.pop(station, None)
        if listener is not None:
            listener.close()

    def restart_station(self, station, *, key=None):
        self.stop_station(station)
        listener = Listener(serve_station(self.root / station, station, key=key))
        self.station_servers[station] = listener
        self.station_gates[station].target = listener.url

    def stop_office(self):
        if self.office_gate is not None:
            self.office_gate.target = None
        if self.office_server is not None:
            self.office_server.close()
            self.office_server = None

    def restart_office(self, *, key=None, sample=False):
        self.stop_office()
        peers = {name: gate.url for name, gate in self.station_gates.items()}
        self.office_server = Listener(serve_office(self.root / 'office', peers, key=key, sample=sample))
        self.office_gate.target = self.office_server.url

    def office(self, method, path, body=None):
        return json_request(self.office_gate.url, method, path, body, timeout=25)

    def station(self, station, method, path, body=None):
        return json_request(self.station_gates[station].url, method, path, body, timeout=25)

    def close(self):
        self.stop_office()
        for name, gate in self.station_gates.items():
            self.stop_station(name)
            gate.close()
        if self.office_gate is not None:
            self.office_gate.close()


class ProjectTest(unittest.TestCase):
    sample = True

    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.site = Site(Path(scratch.name))
        self.addCleanup(self.site.close)
        self.site.start(self.sample)

    def expect(self, status, response):
        actual, body = response
        self.assertEqual(status, actual, body)
        return body

    def open_round(self, round_id='show', version='v1', *, load=True,
                   program='paper-lantern-1', routes=None):
        if routes is None:
            routes = [{'route': 'props-line', 'version': version}, {'route': 'lights-line', 'version': 'v1'}]
        response = self.site.office('POST', '/rounds', {'round': round_id, 'program': program, 'routes': routes})
        view = self.expect(201, response)
        if load:
            for station in STATIONS:
                self.load_view(station, view)
        return view

    def load_view(self, station, view, status=200):
        return self.expect(status, self.site.station(station, 'POST', '/station-rounds',
                                                     {'station': station, 'view': view}))

    def issue_body(self, request, cue='set-lantern', round_id='show', route='props-line'):
        return {'round': round_id, 'cue': cue, 'route': route, 'request': request}

    def issue(self, request, cue='set-lantern', round_id='show', route='props-line', status=200):
        body = self.issue_body(request, cue, round_id, route)
        return self.expect(status, self.site.office('POST', '/issues', body))

    def receipt_body(self, station, issue, previous=None, request=None):
        if request is None:
            request = 'receive-' + str(issue['sequence'])
        return {'station': station, 'issue': issue, 'request': request, 'previous': previous}

    def receive(self, station, issue, previous=None, request=None, status=200):
        body = self.receipt_body(station, issue, previous, request)
        return self.expect(status, self.site.station(station, 'POST', '/receipts', body))

    def fact(self, station, issue, status=200):
        return self.expect(status, self.site.station(station, 'GET', resource('facts', issue['issue_id'])))

    def status_of(self, issue):
        return self.expect(200, self.site.office('GET', resource('issues', issue['issue_id'])))

    def close_round(self, round_id='show', status=200):
        return self.expect(status, self.site.office('POST', resource('rounds', round_id) + '/close', {}))

    def manifest(self, manifest_id):
        return self.expect(200, self.site.office('GET', resource('manifests', manifest_id)))

    def relay(self, issue, order):
        results = []
        previous = None
        for station in order:
            result = self.receive(station, issue, previous)
            results.append(result)
            previous = result['receipt']
        return results
