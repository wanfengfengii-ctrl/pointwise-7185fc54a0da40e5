from dispatch.rounds import get_round_view
from relay_core import ApiError, require_id
from routes.releases import get_route_revision


def switch_record(record):
    return {
        'round': record['round_id'],
        'route': record['route'],
        'from_version': record['from_version'],
        'to_version': record['to_version'],
        'request': record['request'],
        'state': record['state'],
    }


def submit_switch(store, data, deliverer):
    round_id = require_id(data.get('round'), 'round')
    route_id = require_id(data.get('route'), 'route')
    from_version = require_id(data.get('from_version'), 'from_version')
    to_version = require_id(data.get('to_version'), 'to_version')
    request = require_id(data.get('request'), 'request')
    if from_version == to_version:
        raise ApiError(409, 'switch_versions_identical', route=route_id)

    with store.write_transaction():
        saved = store.get_switch(request)
        if saved is not None:
            expected = (saved['round_id'], saved['route'], saved['from_version'], saved['to_version'])
            if expected != (round_id, route_id, from_version, to_version):
                raise ApiError(409, 'switch_request_conflict', request=request)
            record = saved
        else:
            round_record = get_round_view(store, round_id)
            if round_record['state'] == 'closed':
                raise ApiError(409, 'round_closed', round_id=round_id)
            view = round_record['view']
            selected = next((line for line in view['routes'] if line['route'] == route_id), None)
            if selected is None or selected['version'] != from_version:
                raise ApiError(409, 'switch_from_version_mismatch',
                               route=route_id, version=from_version)
            if any(line['route'] == route_id and line['version'] == to_version
                   for line in view['routes']):
                raise ApiError(409, 'switch_to_version_mismatch',
                               route=route_id, version=to_version)
            target = get_route_revision(store.db, route_id, to_version)
            if target is None or target['category'] != selected['category']:
                raise ApiError(409, 'switch_to_version_mismatch',
                               route=route_id, version=to_version)
            if store.get_round_switch(round_id, route_id) is not None:
                raise ApiError(409, 'switch_already_requested', round_id=round_id, route=route_id)
            if round_record['state'] == 'stopped':
                raise ApiError(409, 'switch_issuance_stopped', round_id=round_id)
            record = {'round_id': round_id, 'route': route_id, 'request': request,
                      'from_version': from_version, 'to_version': to_version, 'state': 'pending'}
            store.add_switch(record)

        if record['state'] == 'active':
            return 200, switch_record(record)
        view = get_round_view(store, round_id)['view']
        target = get_route_revision(store.db, route_id, to_version)
        stations = tuple(target['stations'])

    # 启用前经 HTTP 核实新版各岗已持久取得依据；不可达或失答则保持待启用
    ready, _ = deliverer.verify_bases(round_id, route_id, stations)
    if not ready:
        delivered, _ = deliverer.deliver(round_id, view, target, stations)
        if not delivered:
            return 202, switch_record(store.get_switch(request))
        ready, _ = deliverer.verify_bases(round_id, route_id, stations)
    if not ready:
        return 202, switch_record(store.get_switch(request))

    with store.write_transaction():
        current = store.get_switch(request)
        if current['state'] != 'active':
            store.activate_switch(round_id, route_id)
        current = store.get_switch(request)
    return 200, switch_record(current)


def get_switch(store, request):
    record = store.get_switch(request)
    if record is None:
        raise ApiError(404, 'switch_not_found', request=request)
    status = 200 if record['state'] == 'active' else 202
    return status, switch_record(record)
