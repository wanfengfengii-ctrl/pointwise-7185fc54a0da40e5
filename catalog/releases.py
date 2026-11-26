import json

from catalog.program import prepare_program_revision
from catalog.stations import StationRegistry
from relay_core import ApiError, canonical, require_id


def initialize_program_releases(db):
    db.execute('''CREATE TABLE IF NOT EXISTS program_releases (
        revision TEXT PRIMARY KEY,
        snapshot TEXT NOT NULL
    )''')


def publish_program(db, data):
    prepared = prepare_program_revision(data, StationRegistry(db).known_categories()).as_record()
    revision = prepared['revision']
    if get_program_revision(db, revision) is not None:
        raise ApiError(409, 'program_revision_exists', revision=revision)
    db.execute('INSERT INTO program_releases VALUES (?, ?)', (revision, canonical(prepared)))
    return prepared


def get_program_revision(db, revision):
    row = db.execute('SELECT snapshot FROM program_releases WHERE revision = ?', (revision,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])


def seed_program_revision(db, data):
    revision = require_id(data.get('revision'), 'revision')
    saved = get_program_revision(db, revision)
    return publish_program(db, data) if saved is None else saved
