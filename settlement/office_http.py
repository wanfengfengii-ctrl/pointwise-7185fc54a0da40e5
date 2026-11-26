import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path

from catalog.releases import (get_program_revision, initialize_program_releases,
                              publish_program, seed_program_revision)
from catalog.stations import StationRegistry
from dispatch.issues import issue_cue
from dispatch.round_store import RoundStore
from dispatch.rounds import get_round_view, open_round
from dispatch.switches import get_switch, submit_switch
from relay_core import (ApiError, JsonHandler, bind_service, data_path, database,
                        read_key_file, require_id, write_transaction)
from routes.drafts import parse_route_draft
from routes.preview import build_route_preview
from routes.releases import (get_route_revision, initialize_route_releases,
                             publish_route, seed_route_revision)
from settlement.close_round import close_round
from settlement.evidence import StationEvidenceReader
from settlement.export import get_manifest, initialize_manifests
from settlement.progress import get_issue_status
from settlement.switch_delivery import SwitchBasisDeliverer


SAMPLE_PATH = Path(__file__).resolve().parents[1] / 'samples' / 'workday.json'


def _require_found(value, code):
    if value is None:
        raise ApiError(404, code)
    return value


class OfficeRequestHandler(JsonHandler):
    def dispatch(self, method, parts, body):
        with database(self.server.db_path) as db:
            if method == 'POST':
                return self._post(db, parts, body)
            return self._get(db, parts)

    def _post(self, db, parts, body):
        store = RoundStore(db)
        key = self.server.site_key
        if parts == ('stations',):
            with write_transaction(db):
                saved = StationRegistry(db).set_station_categories(body.get('station'), body.get('categories'))
                return 200, saved
        if parts == ('programs',):
            with write_transaction(db):
                return 201, publish_program(db, body)
        if parts == ('routes', 'preview'):
            db.execute('BEGIN')
            try:
                preview = build_route_preview(parse_route_draft(body), StationRegistry(db))
                return 200, preview.as_record()
            finally:
                db.rollback()
        if parts == ('routes',):
            with write_transaction(db):
                return 201, publish_route(db, body)
        if parts == ('rounds',):
            return 201, open_round(store, key, body)
        if parts == ('issues',):
            status, payload = issue_cue(store, key, body)
            return status, payload
        if parts == ('switches',):
            status, payload = submit_switch(store, body, self.server.switch_deliverer)
            return status, payload
        if len(parts) == 3 and parts[0] == 'rounds' and parts[2] == 'close':
            result = close_round(store, key, self.server.evidence_reader, parts[1])
            return result.status, result.payload
        raise ApiError(404, 'endpoint_not_found')

    def _get(self, db, parts):
        if len(parts) == 3 and parts[0] == 'routes':
            return 200, _require_found(get_route_revision(db, parts[1], parts[2]), 'route_not_found')
        if len(parts) != 2:
            raise ApiError(404, 'endpoint_not_found')
        resource, identifier = parts
        if resource == 'stations':
            categories = _require_found(StationRegistry(db).get_capabilities(identifier), 'station_not_found')
            return 200, {'station': identifier, 'categories': categories}
        if resource == 'programs':
            return 200, _require_found(get_program_revision(db, identifier), 'program_not_found')
        if resource == 'rounds':
            return 200, get_round_view(RoundStore(db), identifier)
        if resource == 'switches':
            return get_switch(RoundStore(db), identifier)
        if resource == 'issues':
            return 200, get_issue_status(RoundStore(db), self.server.site_key,
                                         self.server.evidence_reader, identifier)
        if resource == 'manifests':
            return 200, _require_found(get_manifest(db, identifier), 'manifest_not_found')
        raise ApiError(404, 'endpoint_not_found')


def initialize_office(directory, *, key=None, sample=False):
    path = data_path(directory, 'office.sqlite3')
    with database(path) as db:
        stored_key = bind_service(db, 'office', key)
        registry = StationRegistry(db)
        registry.initialize()
        initialize_program_releases(db)
        initialize_route_releases(db)
        RoundStore(db).initialize()
        initialize_manifests(db)
        if sample:
            seed = json.loads(SAMPLE_PATH.read_text(encoding='utf-8'))
            with write_transaction(db):
                registry.seed_missing(seed['stations'])
                for program in seed['programs']:
                    seed_program_revision(db, program)
                for route in seed['routes']:
                    seed_route_revision(db, route)
    return path, stored_key


def serve_office(directory, peers, *, key=None, port=0, sample=False):
    reader = StationEvidenceReader(peers)
    path, stored_key = initialize_office(directory, key=key, sample=sample)
    server = ThreadingHTTPServer(('127.0.0.1', port), OfficeRequestHandler)
    server.db_path = path
    server.site_key = stored_key
    server.evidence_reader = reader
    server.switch_deliverer = SwitchBasisDeliverer(peers)
    return server


def _parse_peers(entries):
    peers = {}
    for entry in entries:
        station, separator, endpoint = entry.partition('=')
        if not separator:
            raise ValueError('--peer 需要 STATION=URL')
        require_id(station, 'station')
        if station in peers:
            raise ValueError(f'重复配置工位 {station}')
        peers[station] = endpoint
    return peers


def main():
    parser = argparse.ArgumentParser(description='运行剧场舞监服务')
    parser.add_argument('--directory', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--key-file')
    parser.add_argument('--sample', action='store_true')
    parser.add_argument('--peer', action='append', default=[])
    args = parser.parse_args()
    try:
        server = serve_office(args.directory, _parse_peers(args.peer), key=read_key_file(args.key_file),
                              port=args.port, sample=args.sample)
    except (ApiError, OSError, ValueError) as exc:
        parser.error(str(exc))
    with server:
        print(f'舞监 http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
