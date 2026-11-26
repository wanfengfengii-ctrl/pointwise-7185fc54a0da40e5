from dataclasses import dataclass

from dispatch.issues import list_round_issues
from dispatch.rounds import mark_round_closed, stop_round_issuance
from settlement.export import build_manifest, get_manifest_for_round, save_manifest
from settlement.progress import compute_progress


@dataclass(frozen=True)
class CloseResult:
    status: int
    payload: dict


def _signed(manifest):
    return CloseResult(200, {'manifest_id': manifest['manifest_id']})


def close_round(store, key, reader, round_id):
    stop_round_issuance(store, round_id)
    saved = get_manifest_for_round(store.db, round_id)
    if saved is not None:
        return _signed(saved)

    accepted = list_round_issues(store, round_id)
    progress = [compute_progress(key, reader, issue) for issue in accepted]
    unsettled = [item.as_record() for item in progress if item.state != 'settled']
    if unsettled:
        saved = get_manifest_for_round(store.db, round_id)
        if saved is not None:
            return _signed(saved)
        return CloseResult(202, {'state': 'stopped', 'unsettled': unsettled})

    with store.write_transaction():
        saved = get_manifest_for_round(store.db, round_id)
        if saved is not None:
            return _signed(saved)
        manifest = build_manifest(round_id, progress)
        save_manifest(store.db, manifest)
        mark_round_closed(store, round_id)
        return _signed(manifest.as_record())
