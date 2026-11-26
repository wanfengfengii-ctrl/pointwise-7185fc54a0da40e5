from dataclasses import dataclass
import json

from dispatch.envelopes import IssueEnvelope
from relay_core import ApiError, authentic, canonical, require_id, require_object
from stations.switch_basis import get_switch_basis


@dataclass(frozen=True)
class StationRoundView:
    station: str
    view: dict

    def routes_here(self):
        return [route for route in self.view['routes'] if self.station in route['stations']]

    def as_record(self):
        return {'station': self.station, 'round_id': self.view['round_id'], 'routes': self.routes_here()}


@dataclass(frozen=True)
class FixedStop:
    station: str
    position: int
    order: tuple[str, ...]


def initialize_station_rounds(db):
    db.execute('''CREATE TABLE IF NOT EXISTS station_rounds (
        round_id TEXT NOT NULL,
        station TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        PRIMARY KEY (round_id, station)
    )''')


def load_station_round(db, key, station, view):
    view = require_object(view, 'view')
    round_id = require_id(view.get('round_id'), 'round_id')
    saved = get_station_round(db, station, round_id)
    if saved is not None:
        if canonical(saved.view) != canonical(view):
            raise ApiError(409, 'fixed_view_conflict', round_id=round_id)
        return saved.as_record()
    if not authentic(key, 'round-view', view):
        raise ApiError(409, 'invalid_round_view', round_id=round_id)
    db.execute('INSERT INTO station_rounds VALUES (?, ?, ?)', (round_id, station, canonical(view)))
    return StationRoundView(station, view).as_record()


def get_station_round(db, station, round_id):
    row = db.execute('SELECT snapshot FROM station_rounds WHERE round_id = ? AND station = ?',
                     (round_id, station)).fetchone()
    return None if row is None else StationRoundView(station, json.loads(row['snapshot']))


def require_fixed_stop(db, view: StationRoundView, envelope: IssueEnvelope):
    if view is None:
        raise ApiError(409, 'station_round_not_loaded', round_id=envelope.round_id)
    if view.view['program']['revision'] != envelope.program_revision:
        raise ApiError(409, 'issue_program_mismatch')
    candidate = next((route for route in view.routes_here()
                      if route['route'] == envelope.route), None)
    if candidate is None or candidate['version'] != envelope.version:
        basis = get_switch_basis(db, view.station, envelope.round_id, envelope.route)
        if basis is not None and basis['version'] == envelope.version:
            candidate = basis['route_record']
    if candidate is None or candidate['route'] != envelope.route:
        raise ApiError(409, 'wrong_station', station=view.station)
    order = tuple(candidate['stations'])
    if (candidate['version'], candidate['category'], order) != (
            envelope.version, envelope.category, envelope.stations):
        raise ApiError(409, 'issue_route_mismatch')
    if view.station not in order:
        raise ApiError(409, 'wrong_station', station=view.station)
    return FixedStop(view.station, order.index(view.station) + 1, order)
