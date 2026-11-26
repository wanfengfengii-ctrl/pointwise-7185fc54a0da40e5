from contextlib import contextmanager
import hashlib
import hmac
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import sqlite3
from urllib.parse import unquote, urlsplit


class ApiError(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.payload = {'error': code, **details}


def require_id(value, field):
    if (not isinstance(value, str) or not 1 <= len(value) <= 80
            or not value[0].isalnum()
            or any(not (char.isalnum() or char in '._-') for char in value)):
        raise ApiError(400, 'invalid_identifier', field=field)
    return value


def require_object(value, field):
    if not isinstance(value, dict):
        raise ApiError(400, 'object_required', field=field)
    return value


def require_list(value, field):
    if not isinstance(value, list):
        raise ApiError(400, 'array_required', field=field)
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _digest(key, purpose, fields):
    message = purpose.encode('ascii') + b'\x00' + canonical(fields).encode('ascii')
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def seal(key, purpose, fields):
    return {**fields, 'proof': _digest(key, purpose, fields)}


def authentic(key, purpose, record):
    if not isinstance(record, dict) or not isinstance(record.get('proof'), str):
        return False
    fields = {name: value for name, value in record.items() if name != 'proof'}
    try:
        expected = _digest(key, purpose, fields)
        return hmac.compare_digest(record['proof'].encode('ascii'), expected.encode('ascii'))
    except (TypeError, ValueError, UnicodeError):
        return False


@contextmanager
def database(path):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


@contextmanager
def write_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def data_path(directory, filename):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    return directory / filename


def bind_service(db, identity, key):
    db.execute('''CREATE TABLE IF NOT EXISTS relay_config (
        slot INTEGER PRIMARY KEY CHECK (slot = 1),
        identity TEXT NOT NULL, site_key BLOB NOT NULL
    )''')
    with write_transaction(db):
        row = db.execute('SELECT identity, site_key FROM relay_config WHERE slot = 1').fetchone()
        if row is not None:
            if row['identity'] != identity or (key is not None and key != row['site_key']):
                raise ValueError('现场目录已绑定其他服务身份或核验材料')
            return row['site_key']
        if not isinstance(key, bytes) or len(key) < 32:
            raise ValueError('首次启动需至少 32 字节的现场核验材料')
        db.execute('INSERT INTO relay_config VALUES (1, ?, ?)', (identity, key))
        return key


def read_key_file(path):
    return None if path is None else Path(path).read_bytes().strip()


def local_endpoint(endpoint):
    parsed = urlsplit(endpoint)
    if (parsed.scheme != 'http' or parsed.hostname != '127.0.0.1'
            or parsed.port is None or parsed.port < 1 or parsed.username is not None
            or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
        raise ValueError('工位地址必须为 http://127.0.0.1:PORT')
    return parsed.hostname, parsed.port


def json_request(endpoint, method, path, body=None, *, timeout=10):
    host, port = local_endpoint(endpoint)
    connection = HTTPConnection(host, port, timeout=timeout)
    try:
        if body is None:
            connection.request(method, path)
        else:
            connection.request(method, path, canonical(body).encode('ascii'),
                               {'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def path_parts(path):
    if not path.startswith('/'):
        raise ApiError(400, 'invalid_path')
    return tuple(unquote(part) for part in path[1:].split('/'))


def _reject_constant(value):
    raise ValueError('non-finite JSON number')


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def _read_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length < 0 or length > 1024 * 1024:
                self.close_connection = True
                raise ApiError(413, 'invalid_body_length')
            raw = self.rfile.read(length)
            value = json.loads(raw.decode('utf-8'), parse_constant=_reject_constant) if length else {}
        except (ValueError, RecursionError) as exc:
            raise ApiError(400, 'invalid_json') from exc
        return require_object(value, 'body')

    def _serve(self, method):
        try:
            body = self._read_body() if method == 'POST' else {}
            result = self.dispatch(method, path_parts(self.path), body)
        except ApiError as exc:
            result = exc.status, exc.payload
        if result is None:
            self.close_connection = True
            return
        status, payload = result
        raw = canonical(payload).encode('ascii')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def log_message(self, format, *args):
        pass
