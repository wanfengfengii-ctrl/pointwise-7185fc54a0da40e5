import json

from relay_core import canonical, write_transaction


class RoundStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS rounds (
                round_id TEXT PRIMARY KEY,
                state TEXT NOT NULL CHECK (state IN ('open', 'stopped', 'closed')),
                snapshot TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS issues (
                issue_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL REFERENCES rounds(round_id),
                sequence INTEGER NOT NULL CHECK (sequence > 0),
                envelope TEXT NOT NULL,
                UNIQUE (round_id, sequence),
                UNIQUE (round_id, issue_id)
            );
            CREATE TABLE IF NOT EXISTS issue_requests (
                round_id TEXT NOT NULL,
                request TEXT NOT NULL,
                cue TEXT NOT NULL,
                route TEXT NOT NULL,
                issue_id TEXT NOT NULL,
                PRIMARY KEY (round_id, request),
                FOREIGN KEY (round_id, issue_id) REFERENCES issues(round_id, issue_id)
            );
            CREATE TABLE IF NOT EXISTS switches (
                round_id TEXT NOT NULL,
                route TEXT NOT NULL,
                request TEXT NOT NULL UNIQUE,
                from_version TEXT NOT NULL,
                to_version TEXT NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('pending', 'active')),
                PRIMARY KEY (round_id, route)
            );
        ''')
        columns = {row['name'] for row in self.db.execute('PRAGMA table_info(issue_requests)')}
        if 'version' not in columns:
            self.db.execute('ALTER TABLE issue_requests ADD COLUMN version TEXT')

    def write_transaction(self):
        return write_transaction(self.db)

    def get_round(self, round_id):
        row = self.db.execute('SELECT state, snapshot FROM rounds WHERE round_id = ?',
                              (round_id,)).fetchone()
        if row is None:
            return None
        return {'state': row['state'], 'view': json.loads(row['snapshot'])}

    def insert_round(self, view):
        self.db.execute('INSERT INTO rounds VALUES (?, ?, ?)',
                        (view['round_id'], 'open', canonical(view)))

    def update_round_status(self, round_id, state):
        self.db.execute('UPDATE rounds SET state = ? WHERE round_id = ?', (state, round_id))

    def get_switch(self, request):
        row = self.db.execute('''SELECT round_id, route, request, from_version, to_version, state
                                 FROM switches WHERE request = ?''', (request,)).fetchone()
        return None if row is None else dict(row)

    def get_round_switch(self, round_id, route):
        row = self.db.execute('''SELECT round_id, route, request, from_version, to_version, state
                                 FROM switches WHERE round_id = ? AND route = ?''',
                              (round_id, route)).fetchone()
        return None if row is None else dict(row)

    def add_switch(self, record):
        self.db.execute('INSERT INTO switches VALUES (?, ?, ?, ?, ?, ?)',
                        (record['round_id'], record['route'], record['request'],
                         record['from_version'], record['to_version'], record['state']))

    def activate_switch(self, round_id, route):
        self.db.execute("UPDATE switches SET state = 'active' WHERE round_id = ? AND route = ?",
                        (round_id, route))

    def next_issue_sequence(self, round_id):
        return self.db.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM issues WHERE round_id = ?',
                               (round_id,)).fetchone()[0]

    def add_issue(self, envelope):
        self.db.execute('INSERT INTO issues VALUES (?, ?, ?, ?)',
                        (envelope['issue_id'], envelope['round_id'], envelope['sequence'],
                         canonical(envelope)))

    def get_issue(self, issue_id):
        row = self.db.execute('SELECT envelope FROM issues WHERE issue_id = ?', (issue_id,)).fetchone()
        return None if row is None else json.loads(row['envelope'])

    def list_issues(self, round_id):
        rows = self.db.execute('SELECT envelope FROM issues WHERE round_id = ? ORDER BY sequence',
                               (round_id,))
        return [json.loads(row['envelope']) for row in rows]
