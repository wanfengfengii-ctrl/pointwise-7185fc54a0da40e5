from dataclasses import asdict, dataclass

from relay_core import ApiError
from routes.drafts import RouteDraft
from routes.eligibility import check_eligibility


@dataclass(frozen=True)
class RoutePreview:
    draft: RouteDraft
    stops: tuple[tuple[int, str], ...]

    def as_record(self):
        return {
            'category': self.draft.category,
            'terminal': self.draft.terminal,
            'stations': list(self.draft.stations),
            'stops': [{'position': position, 'station': station} for position, station in self.stops],
        }


def build_route_preview(draft, registry):
    problems = check_eligibility(draft, registry)
    if problems:
        raise ApiError(422, 'invalid_route', problems=[asdict(problem) for problem in problems])
    return RoutePreview(draft, tuple(enumerate(draft.stations, start=1)))
