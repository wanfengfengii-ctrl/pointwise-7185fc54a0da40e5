from dataclasses import dataclass
import json

from catalog.stations import StationRegistry
from relay_core import ApiError, canonical, require_id
from routes.drafts import parse_route_draft
from routes.preview import RoutePreview, build_route_preview


@dataclass(frozen=True)
class RouteRevision:
    route: str
    version: str
    preview: RoutePreview

    def as_record(self):
        return {'route': self.route, 'version': self.version, **self.preview.as_record()}


def initialize_route_releases(db):
    db.execute('''CREATE TABLE IF NOT EXISTS route_releases (
        route TEXT NOT NULL,
        version TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        PRIMARY KEY (route, version)
    )''')


def publish_route(db, data):
    route = require_id(data.get('route'), 'route')
    version = require_id(data.get('version'), 'version')
    draft = parse_route_draft(data)
    preview = build_route_preview(draft, StationRegistry(db))
    if get_route_revision(db, route, version) is not None:
        raise ApiError(409, 'route_version_exists', route=route, version=version)
    record = RouteRevision(route, version, preview).as_record()
    db.execute('INSERT INTO route_releases VALUES (?, ?, ?)', (route, version, canonical(record)))
    return record


def get_route_revision(db, route, version):
    row = db.execute('SELECT snapshot FROM route_releases WHERE route = ? AND version = ?',
                     (route, version)).fetchone()
    return None if row is None else json.loads(row['snapshot'])


def seed_route_revision(db, data):
    route = require_id(data.get('route'), 'route')
    version = require_id(data.get('version'), 'version')
    saved = get_route_revision(db, route, version)
    return publish_route(db, data) if saved is None else saved
