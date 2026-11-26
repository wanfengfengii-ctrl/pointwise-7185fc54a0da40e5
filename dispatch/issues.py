from catalog.cue_texts import find_cue
from dispatch.envelopes import build_envelope, encode_envelope
from dispatch.reclaims import IssueRequestBinding, bind_issue_request, find_issue_reclaim
from dispatch.rounds import get_round_view
from relay_core import ApiError, require_id
from routes.releases import get_route_revision


def _round_route(view, route_id, category):
    return next((line for line in view['routes']
                 if line['route'] == route_id and line['category'] == category), None)


def issue_cue(store, key, data):
    round_id = require_id(data.get('round'), 'round')
    request = require_id(data.get('request'), 'request')
    cue_id = require_id(data.get('cue'), 'cue')
    route_id = require_id(data.get('route'), 'route')
    explicit_version = data.get('version')
    with store.write_transaction():
        round_record = get_round_view(store, round_id)
        view = round_record['view']
        open_version = next((line['version'] for line in view['routes']
                             if line['route'] == route_id), None)
        expected_version = open_version if explicit_version is None \
            else require_id(explicit_version, 'version')

        reclaim = find_issue_reclaim(store, round_id, request, cue_id, route_id, expected_version)
        if reclaim is not None:
            return 200, reclaim

        if round_record['state'] != 'open':
            raise ApiError(409, 'issuance_stopped', round_id=round_id)
        cue = find_cue(view['program'], cue_id)
        if cue is None:
            raise ApiError(404, 'cue_not_found', cue=cue_id)
        route = _round_route(view, route_id, cue.category)
        if route is None:
            raise ApiError(404, 'route_for_cue_not_found', route=route_id, cue=cue_id)
        switch = store.get_round_switch(round_id, route_id)
        if switch is None:
            if expected_version != route['version']:
                raise ApiError(409, 'route_version_not_eligible',
                               route=route_id, version=expected_version)
        else:
            eligible = {switch['from_version'], switch['to_version']}
            if expected_version not in eligible:
                raise ApiError(409, 'route_version_not_eligible',
                               route=route_id, version=expected_version)
            if switch['state'] == 'pending':
                if expected_version == switch['to_version']:
                    return 202, {'state': 'pending'}
            elif expected_version == switch['from_version']:
                raise ApiError(409, 'old_version_issuance_closed',
                               route=route_id, version=expected_version)
            target = get_route_revision(store.db, route_id, expected_version)
            if target is None:
                raise ApiError(409, 'route_version_unavailable',
                               route=route_id, version=expected_version)
            route = target

        sequence = store.next_issue_sequence(round_id)
        envelope = build_envelope(key, round_id, view['program']['revision'], cue, route, sequence)
        record = encode_envelope(envelope)
        store.add_issue(record)
        bind_issue_request(store, round_id, request,
                           IssueRequestBinding(cue_id, route_id, envelope.issue_id, expected_version))
        return 200, record


def get_issue(store, issue_id):
    record = store.get_issue(issue_id)
    if record is None:
        raise ApiError(404, 'issue_not_found', issue_id=issue_id)
    return record


def list_round_issues(store, round_id):
    return store.list_issues(round_id)
