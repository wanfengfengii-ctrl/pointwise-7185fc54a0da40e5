from dataclasses import dataclass
from typing import Optional

from catalog.stations import StationRegistry
from routes.drafts import RouteDraft


@dataclass(frozen=True)
class RouteProblem:
    code: str
    position: Optional[int]
    station: Optional[str]


def check_eligibility(draft: RouteDraft, registry: StationRegistry):
    problems = []
    if not draft.stations:
        return [RouteProblem('empty_route', None, None)]
    seen = set()
    for position, station in enumerate(draft.stations, start=1):
        if station in seen:
            problems.append(RouteProblem('duplicate_station', position, station))
        seen.add(station)
        capabilities = registry.get_capabilities(station)
        if capabilities is None:
            problems.append(RouteProblem('unknown_station', position, station))
        elif draft.category not in capabilities:
            problems.append(RouteProblem('unqualified_station', position, station))
    if draft.stations[-1] != draft.terminal:
        problems.append(RouteProblem('wrong_terminal', len(draft.stations), draft.stations[-1]))
    return problems
