from dataclasses import dataclass
from typing import Optional

from stations.receipt_proofs import StationReceipt, encode_receipt


@dataclass(frozen=True)
class OnwardResult:
    receipt: StationReceipt
    next_station: Optional[str]

    def as_record(self):
        return {'receipt': encode_receipt(self.receipt), 'next_station': self.next_station}


def next_station(stop):
    if stop.position == len(stop.order):
        return None
    return stop.order[stop.position]


def build_onward_result(stored):
    return OnwardResult(stored.receipt, stored.next_station)
