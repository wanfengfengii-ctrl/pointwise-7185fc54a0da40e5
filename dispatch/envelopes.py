from dataclasses import asdict, dataclass

from relay_core import ApiError, authentic, require_id, seal


@dataclass(frozen=True)
class IssueEnvelope:
    issue_id: str
    round_id: str
    program_revision: str
    cue: str
    category: str
    body: str
    route: str
    version: str
    stations: tuple[str, ...]
    sequence: int
    proof: str


def build_envelope(key, round_id, program_revision, cue, route, sequence):
    fields = {
        'issue_id': f'{round_id}:{sequence}',
        'round_id': round_id,
        'program_revision': program_revision,
        'cue': cue.cue,
        'category': cue.category,
        'body': cue.body,
        'route': route['route'],
        'version': route['version'],
        'stations': route['stations'],
        'sequence': sequence,
    }
    return decode_envelope(seal(key, 'issue', fields))


def encode_envelope(envelope):
    record = asdict(envelope)
    record['stations'] = list(envelope.stations)
    return record


def decode_envelope(record):
    try:
        envelope = IssueEnvelope(**record)
        for name in ('round_id', 'program_revision', 'cue', 'route', 'version', 'category'):
            require_id(getattr(envelope, name), name)
        if not isinstance(envelope.stations, list) or not envelope.stations:
            raise ValueError('invalid station order')
        stations = tuple(require_id(station, 'station') for station in envelope.stations)
        if (len(set(stations)) != len(stations)
                or type(envelope.sequence) is not int or envelope.sequence < 1
                or envelope.issue_id != f'{envelope.round_id}:{envelope.sequence}'
                or not isinstance(envelope.body, str) or not envelope.body.strip()
                or not isinstance(envelope.proof, str)):
            raise ValueError('invalid issue fields')
        return IssueEnvelope(**{**record, 'stations': stations})
    except (ApiError, TypeError, ValueError) as exc:
        raise ApiError(409, 'invalid_issue') from exc


def verify_envelope(key, envelope):
    return authentic(key, 'issue', encode_envelope(envelope))
