from dataclasses import dataclass
import json

from relay_core import canonical


@dataclass(frozen=True)
class RoundManifest:
    manifest_id: str
    round_id: str
    issues: tuple[dict, ...]

    def as_record(self):
        return {'manifest_id': self.manifest_id, 'round_id': self.round_id, 'issues': list(self.issues)}


def initialize_manifests(db):
    db.execute('''CREATE TABLE IF NOT EXISTS manifests (
        manifest_id TEXT PRIMARY KEY,
        round_id TEXT NOT NULL UNIQUE REFERENCES rounds(round_id),
        snapshot TEXT NOT NULL
    )''')


def build_manifest(round_id, progress):
    if any(item.state != 'settled' for item in progress):
        raise ValueError('签存清单需要齐全的连续实收')
    ordered = sorted(progress, key=lambda item: item.issue['sequence'])
    return RoundManifest(f'{round_id}:manifest', round_id,
                         tuple(item.as_record() for item in ordered))


def save_manifest(db, manifest):
    db.execute('INSERT INTO manifests VALUES (?, ?, ?)',
               (manifest.manifest_id, manifest.round_id, canonical(manifest.as_record())))


def get_manifest(db, manifest_id):
    row = db.execute('SELECT snapshot FROM manifests WHERE manifest_id = ?', (manifest_id,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])


def get_manifest_for_round(db, round_id):
    row = db.execute('SELECT snapshot FROM manifests WHERE round_id = ?', (round_id,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])
