from dataclasses import dataclass
import json
from typing import Optional

from relay_core import canonical, write_transaction
from stations.receipt_proofs import StationReceipt, decode_receipt, encode_receipt


@dataclass(frozen=True)
class StoredReceipt:
    receipt: StationReceipt
    next_station: Optional[str]


@dataclass(frozen=True)
class ReceiptRequest:
    issue_id: str
    fingerprint: str


class ReceiptStore:
    def __init__(self, db, station):
        self.db = db
        self.station = station

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS station_receipts (
                station TEXT NOT NULL,
                issue_id TEXT NOT NULL,
                sequence INTEGER NOT NULL CHECK (sequence > 0),
                receipt TEXT NOT NULL,
                next_station TEXT,
                PRIMARY KEY (station, issue_id),
                UNIQUE (station, sequence)
            );
            CREATE TABLE IF NOT EXISTS receipt_requests (
                station TEXT NOT NULL,
                round_id TEXT NOT NULL,
                request TEXT NOT NULL,
                issue_id TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                PRIMARY KEY (station, round_id, request),
                FOREIGN KEY (station, issue_id) REFERENCES station_receipts(station, issue_id)
            );
        ''')

    def write_transaction(self):
        return write_transaction(self.db)

    def find_receipt(self, issue_id):
        row = self.db.execute('''SELECT receipt, next_station FROM station_receipts
                                 WHERE station = ? AND issue_id = ?''', (self.station, issue_id)).fetchone()
        if row is None:
            return None
        return StoredReceipt(decode_receipt(json.loads(row['receipt'])), row['next_station'])

    def find_request(self, round_id, request):
        row = self.db.execute('''SELECT issue_id, fingerprint FROM receipt_requests
                                 WHERE station = ? AND round_id = ? AND request = ?''',
                              (self.station, round_id, request)).fetchone()
        return None if row is None else ReceiptRequest(**dict(row))

    def next_receipt_sequence(self):
        row = self.db.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM station_receipts WHERE station = ?',
                              (self.station,)).fetchone()
        return row[0]

    def append_receipt(self, receipt, destination):
        self.db.execute('INSERT INTO station_receipts VALUES (?, ?, ?, ?, ?)',
                        (self.station, receipt.issue_id, receipt.sequence,
                         canonical(encode_receipt(receipt)), destination))
        return StoredReceipt(receipt, destination)

    def bind_request(self, round_id, request, issue_id, fingerprint):
        self.db.execute('INSERT INTO receipt_requests VALUES (?, ?, ?, ?, ?)',
                        (self.station, round_id, request, issue_id, fingerprint))
