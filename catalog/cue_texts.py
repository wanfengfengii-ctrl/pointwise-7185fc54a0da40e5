from dataclasses import asdict, dataclass

from relay_core import ApiError, require_id, require_object


@dataclass(frozen=True)
class CueText:
    cue: str
    category: str
    body: str

    def as_record(self):
        return asdict(self)


def validate_cue_text(data, known_categories):
    data = require_object(data, 'cue_entry')
    cue = require_id(data.get('cue'), 'cue')
    category = require_id(data.get('category'), 'category')
    body = data.get('body')
    if not isinstance(body, str) or not body.strip():
        raise ApiError(400, 'blank_cue_body', cue=cue)
    if category not in known_categories:
        raise ApiError(400, 'unknown_category', cue=cue, category=category)
    return CueText(cue, category, body)


def find_cue(program, cue_id):
    for segment in program['segments']:
        for data in segment['cues']:
            if data['cue'] == cue_id:
                return CueText(**data)
    return None
