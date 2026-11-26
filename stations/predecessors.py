from dataclasses import dataclass
from typing import Optional

from relay_core import ApiError
from stations.receipt_proofs import decode_receipt, verify_receipt


@dataclass(frozen=True)
class PredecessorDecision:
    ready: bool
    receipt_id: Optional[str]
    station: Optional[str]


def check_predecessor(key, envelope, stop, supplied):
    if stop.position == 1:
        if supplied is not None:
            raise ApiError(409, 'unexpected_predecessor')
        return PredecessorDecision(True, None, None)
    expected_station = stop.order[stop.position - 2]
    if supplied is None:
        return PredecessorDecision(False, None, expected_station)
    receipt = decode_receipt(supplied)
    if (not verify_receipt(key, receipt)
            or receipt.issue_id != envelope.issue_id
            or receipt.round_id != envelope.round_id
            or receipt.route != envelope.route or receipt.version != envelope.version
            or receipt.station != expected_station or receipt.position != stop.position - 1):
        raise ApiError(409, 'wrong_predecessor', station=expected_station)
    return PredecessorDecision(True, receipt.receipt_id, expected_station)
