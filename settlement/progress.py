from dataclasses import dataclass
from typing import Optional

from dispatch.envelopes import decode_envelope
from dispatch.issues import get_issue
from settlement.evidence import match_receipt
from settlement.export import get_manifest_for_round
from stations.receipt_proofs import encode_receipt


@dataclass(frozen=True)
class IssueProgress:
    issue: dict
    receipts: tuple[dict, ...]
    state: str
    next_station: Optional[str]

    def as_record(self):
        return {'issue': self.issue, 'receipts': list(self.receipts),
                'state': self.state, 'next_station': self.next_station}


def compute_progress(key, reader, issue):
    envelope = decode_envelope(issue)
    verified = []
    previous_id = None
    for position, station in enumerate(envelope.stations, start=1):
        evidence = reader.read_receipt(station, envelope.issue_id)
        if evidence.state != 'obtained':
            return IssueProgress(issue, tuple(verified), evidence.state, station)
        receipt = evidence.receipt
        if not match_receipt(key, envelope, receipt, position, previous_id):
            return IssueProgress(issue, tuple(verified), 'pending', station)
        verified.append(encode_receipt(receipt))
        previous_id = receipt.receipt_id
    return IssueProgress(issue, tuple(verified), 'settled', None)


def get_issue_status(store, key, reader, issue_id):
    issue = get_issue(store, issue_id)
    saved = get_manifest_for_round(store.db, issue['round_id'])
    if saved is not None:
        return next(item for item in saved['issues'] if item['issue']['issue_id'] == issue_id)
    return compute_progress(key, reader, issue).as_record()
