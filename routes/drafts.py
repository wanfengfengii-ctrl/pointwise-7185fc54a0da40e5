from dataclasses import dataclass

from relay_core import require_id, require_list


@dataclass(frozen=True)
class RouteDraft:
    category: str
    stations: tuple[str, ...]
    terminal: str


def parse_route_draft(data):
    category = require_id(data.get('category'), 'category')
    terminal = require_id(data.get('terminal'), 'terminal')
    stations = require_list(data.get('stations'), 'stations')
    return RouteDraft(category, tuple(require_id(value, 'station') for value in stations), terminal)
