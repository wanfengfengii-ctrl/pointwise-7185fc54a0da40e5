from dataclasses import dataclass

from relay_core import ApiError


@dataclass(frozen=True)
class IssueRequestBinding:
    cue: str
    route: str
    issue_id: str
    version: str = None


def find_issue_reclaim(store, round_id, request, cue, route, version=None):
    row = store.db.execute('''SELECT cue, route, issue_id, version FROM issue_requests
                             WHERE round_id = ? AND request = ?''', (round_id, request)).fetchone()
    if row is None:
        return None
    binding = IssueRequestBinding(**dict(row))
    if (binding.cue, binding.route, binding.version) != (cue, route, version):
        raise ApiError(409, 'issue_request_conflict', request=request)
    return store.get_issue(binding.issue_id)


def bind_issue_request(store, round_id, request, binding):
    store.db.execute('INSERT INTO issue_requests VALUES (?, ?, ?, ?, ?, ?)',
                     (round_id, request, binding.cue, binding.route, binding.issue_id,
                      binding.version))
