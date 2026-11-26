import argparse
from http.server import ThreadingHTTPServer

from relay_core import ApiError, JsonHandler, bind_service, data_path, database, read_key_file, require_id
from stations.receipt_proofs import encode_receipt
from stations.receipt_store import ReceiptStore
from stations.receive import receive_issue
from stations.round_manifest import initialize_station_rounds, load_station_round
from stations.switch_basis import (initialize_switch_bases, read_switch_basis,
                                   save_switch_basis)


class StationRequestHandler(JsonHandler):
    def dispatch(self, method, parts, body):
        station = self.server.station
        key = self.server.site_key
        with database(self.server.db_path) as db:
            store = ReceiptStore(db, station)
            if method == 'POST' and parts == ('station-rounds',):
                if require_id(body.get('station'), 'station') != station:
                    raise ApiError(409, 'wrong_station', station=station)
                with store.write_transaction():
                    return 200, load_station_round(db, key, station, body.get('view'))
            if method == 'POST' and parts == ('switch-bases',):
                if require_id(body.get('station'), 'station') != station:
                    raise ApiError(409, 'wrong_station', station=station)
                return 200, save_switch_basis(db, station, body.get('basis'), key)
            if method == 'GET' and len(parts) == 3 and parts[0] == 'switch-bases':
                record = read_switch_basis(db, station, parts[1], parts[2])
                if record is None:
                    raise ApiError(404, 'switch_basis_not_found',
                                   station=station, round_id=parts[1], route=parts[2])
                return 200, record
            if method == 'POST' and parts == ('receipts',):
                return receive_issue(store, key, body)
            if method == 'GET' and len(parts) == 2 and parts[0] == 'facts':
                issue_id = parts[1]
                result = store.find_receipt(issue_id)
                if result is None:
                    raise ApiError(404, 'receipt_not_found', station=station, issue_id=issue_id)
                return 200, {'receipt': encode_receipt(result.receipt)}
        raise ApiError(404, 'endpoint_not_found')


def initialize_station(directory, station, *, key=None):
    require_id(station, 'station')
    path = data_path(directory, 'station.sqlite3')
    with database(path) as db:
        stored_key = bind_service(db, f'station:{station}', key)
        initialize_station_rounds(db)
        initialize_switch_bases(db)
        ReceiptStore(db, station).initialize()
    return path, stored_key


def serve_station(directory, station, *, key=None, port=0):
    path, stored_key = initialize_station(directory, station, key=key)
    server = ThreadingHTTPServer(('127.0.0.1', port), StationRequestHandler)
    server.station = station
    server.db_path = path
    server.site_key = stored_key
    return server


def main():
    parser = argparse.ArgumentParser(description='运行一个剧场工位服务')
    parser.add_argument('--directory', required=True)
    parser.add_argument('--station', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--key-file')
    args = parser.parse_args()
    try:
        server = serve_station(args.directory, args.station, key=read_key_file(args.key_file), port=args.port)
    except (ApiError, OSError, ValueError) as exc:
        parser.error(str(exc))
    with server:
        print(f'工位 {args.station} http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
