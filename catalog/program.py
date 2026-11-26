from dataclasses import dataclass

from catalog.cue_texts import CueText, validate_cue_text
from relay_core import ApiError, require_id, require_list, require_object


class ProgramValidationError(ApiError):
    def __init__(self, code, **details):
        super().__init__(400, code, **details)


@dataclass(frozen=True)
class ProgramRevision:
    revision: str
    segments: tuple[tuple[str, tuple[CueText, ...]], ...]

    def as_record(self):
        return {
            'revision': self.revision,
            'segments': [
                {'segment': segment, 'cues': [cue.as_record() for cue in cues]}
                for segment, cues in self.segments
            ],
        }


def prepare_program_revision(data, known_categories):
    revision = require_id(data.get('revision'), 'revision')
    source = require_list(data.get('segments'), 'segments')
    if not source:
        raise ProgramValidationError('empty_program')
    used_segments = set()
    used_cues = set()
    segments = []
    for entry in source:
        entry = require_object(entry, 'segment_entry')
        segment = require_id(entry.get('segment'), 'segment')
        if segment in used_segments:
            raise ProgramValidationError('duplicate_segment', segment=segment)
        used_segments.add(segment)
        cue_entries = require_list(entry.get('cues'), 'cues')
        if not cue_entries:
            raise ProgramValidationError('empty_segment', segment=segment)
        cues = []
        for item in cue_entries:
            cue = validate_cue_text(item, known_categories)
            if cue.cue in used_cues:
                raise ProgramValidationError('duplicate_cue', cue=cue.cue)
            used_cues.add(cue.cue)
            cues.append(cue)
        segments.append((segment, tuple(cues)))
    return ProgramRevision(revision, tuple(segments))
