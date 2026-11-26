from catalog.cue_texts import find_cue
from dispatch.envelopes import build_envelope, encode_envelope
from dispatch.reclaims import IssueRequestBinding, bind_issue_request, find_issue_reclaim
from dispatch.rounds import get_round_view
from relay_core import ApiError, require_id


def issue_cue(store, key, data):
    round_id = require_id(data.get('round'), 'round')
    request = require_id(data.get('request'), 'request')
    cue_id = require_id(data.get('cue'), 'cue')
    route_id = require_id(data.get('route'), 'route')
    with store.write_transaction():
        reclaim = find_issue_reclaim(store, round_id, request, cue_id, route_id)
        if reclaim is not None:
            return reclaim
        round_record = get_round_view(store, round_id)
        if round_record['state'] != 'open':
            raise ApiError(409, 'issuance_stopped', round_id=round_id)
        view = round_record['view']
        cue = find_cue(view['program'], cue_id)
        if cue is None:
            raise ApiError(404, 'cue_not_found', cue=cue_id)
        route = next((line for line in view['routes']
                      if line['route'] == route_id and line['category'] == cue.category), None)
        if route is None:
            raise ApiError(404, 'route_for_cue_not_found', route=route_id, cue=cue_id)
        sequence = store.next_issue_sequence(round_id)
        envelope = build_envelope(key, round_id, view['program']['revision'], cue, route, sequence)
        record = encode_envelope(envelope)
        store.add_issue(record)
        bind_issue_request(store, round_id, request, IssueRequestBinding(cue_id, route_id, envelope.issue_id))
        return record


def get_issue(store, issue_id):
    record = store.get_issue(issue_id)
    if record is None:
        raise ApiError(404, 'issue_not_found', issue_id=issue_id)
    return record


def list_round_issues(store, round_id):
    return store.list_issues(round_id)
