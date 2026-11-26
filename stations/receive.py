from dispatch.envelopes import decode_envelope, verify_envelope
from relay_core import ApiError, canonical, require_id
from stations.onward import build_onward_result, next_station
from stations.predecessors import check_predecessor
from stations.receipt_proofs import make_receipt
from stations.round_manifest import get_station_round, require_fixed_stop


def receive_issue(store, key, data):
    station = require_id(data.get('station'), 'station')
    if station != store.station:
        raise ApiError(409, 'wrong_station', station=store.station)
    request = require_id(data.get('request'), 'request')
    envelope = decode_envelope(data.get('issue'))
    if not verify_envelope(key, envelope):
        raise ApiError(409, 'invalid_issue_proof')
    supplied = data.get('previous')
    fingerprint = canonical({'issue': data['issue'], 'previous': supplied})
    round_id = envelope.round_id
    with store.write_transaction():
        binding = store.find_request(round_id, request)
        if binding is not None:
            if binding.fingerprint != fingerprint:
                raise ApiError(409, 'receipt_request_conflict', request=request)
            stored = store.find_receipt(binding.issue_id)
            return 200, build_onward_result(stored).as_record()

        view = get_station_round(store.db, station, round_id)
        stop = require_fixed_stop(store.db, view, envelope)
        predecessor = check_predecessor(key, envelope, stop, supplied)
        if not predecessor.ready:
            return 202, {'state': 'waiting_predecessor', 'previous_station': predecessor.station}

        stored = store.find_receipt(envelope.issue_id)
        if stored is None:
            sequence = store.next_receipt_sequence()
            receipt = make_receipt(key, envelope, stop, sequence, predecessor.receipt_id)
            stored = store.append_receipt(receipt, next_station(stop))
        elif stored.receipt.previous_id != predecessor.receipt_id:
            raise ApiError(409, 'receipt_predecessor_conflict')
        store.bind_request(round_id, request, envelope.issue_id, fingerprint)
        return 200, build_onward_result(stored).as_record()
