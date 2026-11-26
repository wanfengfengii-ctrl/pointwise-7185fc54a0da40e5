from dataclasses import dataclass
from http.client import HTTPException
from typing import Optional
from urllib.parse import quote

from relay_core import ApiError, json_request, local_endpoint
from stations.receipt_proofs import StationReceipt, decode_receipt, verify_receipt


@dataclass(frozen=True)
class ReceiptEvidence:
    state: str
    receipt: Optional[StationReceipt] = None


class StationEvidenceReader:
    def __init__(self, peers):
        self.peers = dict(peers)
        for endpoint in self.peers.values():
            local_endpoint(endpoint)

    def read_receipt(self, station, issue_id):
        endpoint = self.peers.get(station)
        if endpoint is None:
            return ReceiptEvidence('pending')
        try:
            status, payload = json_request(endpoint, 'GET', '/facts/' + quote(issue_id, safe=''))
            if status == 404 and payload == {
                    'error': 'receipt_not_found', 'station': station, 'issue_id': issue_id}:
                return ReceiptEvidence('missing')
            if status == 200 and isinstance(payload, dict):
                return ReceiptEvidence('obtained', decode_receipt(payload.get('receipt')))
        except (OSError, HTTPException, ApiError, ValueError, RecursionError):
            return ReceiptEvidence('pending')
        return ReceiptEvidence('pending')


def match_receipt(key, envelope, receipt, position, previous_id):
    return (
        verify_receipt(key, receipt)
        and receipt.issue_id == envelope.issue_id
        and receipt.round_id == envelope.round_id
        and receipt.route == envelope.route
        and receipt.version == envelope.version
        and receipt.station == envelope.stations[position - 1]
        and receipt.position == position
        and receipt.previous_id == previous_id
    )
