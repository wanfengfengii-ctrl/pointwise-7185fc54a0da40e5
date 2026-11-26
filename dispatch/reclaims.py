from dataclasses import dataclass

from relay_core import ApiError


@dataclass(frozen=True)
class IssueRequestBinding:
    cue: str
    route: str
    issue_id: str


def find_issue_reclaim(store, round_id, request, cue, route):
    row = store.db.execute('''SELECT cue, route, issue_id FROM issue_requests
                             WHERE round_id = ? AND request = ?''', (round_id, request)).fetchone()
    if row is None:
        return None
    binding = IssueRequestBinding(**dict(row))
    if (binding.cue, binding.route) != (cue, route):
        raise ApiError(409, 'issue_request_conflict', request=request)
    return store.get_issue(binding.issue_id)


def bind_issue_request(store, round_id, request, binding):
    store.db.execute('INSERT INTO issue_requests VALUES (?, ?, ?, ?, ?)',
                     (round_id, request, binding.cue, binding.route, binding.issue_id))
