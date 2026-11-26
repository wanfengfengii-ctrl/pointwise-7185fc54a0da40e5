import json

from relay_core import ApiError, authentic, canonical, require_id, require_object, write_transaction


def initialize_switch_bases(db):
    db.execute('''CREATE TABLE IF NOT EXISTS switch_bases (
        round_id TEXT NOT NULL,
        station TEXT NOT NULL,
        route TEXT NOT NULL,
        version TEXT NOT NULL,
        category TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        PRIMARY KEY (round_id, station, route)
    )''')


def get_switch_basis(db, station, round_id, route):
    row = db.execute('''SELECT version, category, snapshot FROM switch_bases
                        WHERE round_id = ? AND station = ? AND route = ?''',
                     (round_id, station, route)).fetchone()
    if row is None:
        return None
    return {'version': row['version'], 'category': row['category'], 'route_record': json.loads(row['snapshot'])}


def read_switch_basis(db, station, round_id, route):
    saved = get_switch_basis(db, station, round_id, route)
    if saved is None:
        return None
    return {'round_id': round_id, 'station': station, **saved['route_record']}


def save_switch_basis(db, station, data, key):
    data = require_object(data, 'basis')
    round_id = require_id(data.get('round_id'), 'round_id')
    view = require_object(data.get('view'), 'view')
    route_record = require_object(data.get('route'), 'route')
    route = require_id(route_record.get('route'), 'route')
    version = require_id(route_record.get('version'), 'version')
    category = require_id(route_record.get('category'), 'category')
    stations = route_record.get('stations')
    if not isinstance(stations, list) or not stations:
        raise ApiError(400, 'invalid_route_basis', route=route)
    for value in stations:
        require_id(value, 'station')
    if station not in stations:
        raise ApiError(409, 'station_not_on_route', station=station, route=route)
    if not authentic(key, 'round-view', view):
        raise ApiError(409, 'invalid_round_view', round_id=round_id)
    if view.get('round_id') != round_id:
        raise ApiError(409, 'basis_round_mismatch', round_id=round_id)
    with write_transaction(db):
        saved = get_switch_basis(db, station, round_id, route)
        record = canonical(route_record)
        if saved is not None:
            if canonical(saved['route_record']) != record:
                raise ApiError(409, 'fixed_basis_conflict', round_id=round_id, route=route)
        else:
            db.execute('INSERT INTO switch_bases VALUES (?, ?, ?, ?, ?, ?)',
                       (round_id, station, route, version, category, record))
        return {'round_id': round_id, 'station': station, **json.loads(record)}
