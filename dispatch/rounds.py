from dataclasses import dataclass

from catalog.releases import get_program_revision
from relay_core import ApiError, require_id, require_list, require_object, seal
from routes.releases import get_route_revision


@dataclass(frozen=True)
class RoundView:
    round_id: str
    program: dict
    routes: tuple[dict, ...]

    def as_record(self):
        return {'round_id': self.round_id, 'program': self.program, 'routes': list(self.routes)}


def open_round(store, key, data):
    round_id = require_id(data.get('round'), 'round')
    revision = require_id(data.get('program'), 'program')
    selected_routes = require_list(data.get('routes'), 'routes')
    with store.write_transaction():
        if store.get_round(round_id) is not None:
            raise ApiError(409, 'round_exists', round_id=round_id)
        program = get_program_revision(store.db, revision)
        if program is None:
            raise ApiError(409, 'program_revision_unavailable', revision=revision)
        selected = set()
        routes = []
        for selection in selected_routes:
            selection = require_object(selection, 'route_selection')
            route = require_id(selection.get('route'), 'route')
            version = require_id(selection.get('version'), 'version')
            if route in selected:
                raise ApiError(409, 'duplicate_route_selection', route=route)
            snapshot = get_route_revision(store.db, route, version)
            if snapshot is None:
                raise ApiError(409, 'route_version_unavailable', route=route, version=version)
            selected.add(route)
            routes.append(snapshot)
        view = seal(key, 'round-view', RoundView(round_id, program, tuple(routes)).as_record())
        store.insert_round(view)
        return view


def get_round_view(store, round_id):
    record = store.get_round(round_id)
    if record is None:
        raise ApiError(404, 'round_not_found', round_id=round_id)
    return record


def stop_round_issuance(store, round_id):
    with store.write_transaction():
        state = get_round_view(store, round_id)['state']
        if state == 'open':
            store.update_round_status(round_id, 'stopped')
            return 'stopped'
        return state


def mark_round_closed(store, round_id):
    if get_round_view(store, round_id)['state'] != 'stopped':
        raise ApiError(409, 'round_not_stopped', round_id=round_id)
    store.update_round_status(round_id, 'closed')
