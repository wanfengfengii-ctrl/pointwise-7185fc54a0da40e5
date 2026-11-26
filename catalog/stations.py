from relay_core import require_id, require_list, require_object


class StationRegistry:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS stations (station TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS categories (category TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS station_capabilities (
                station TEXT NOT NULL REFERENCES stations(station),
                category TEXT NOT NULL REFERENCES categories(category),
                PRIMARY KEY (station, category)
            );
        ''')

    def _register_categories(self, categories):
        self.db.executemany('INSERT OR IGNORE INTO categories VALUES (?)',
                            [(category,) for category in categories])

    def _record_capabilities(self, station, categories):
        self.db.executemany('INSERT INTO station_capabilities VALUES (?, ?)',
                            [(station, category) for category in categories])

    def seed_missing(self, entries):
        for entry in entries:
            station, categories = self.parse_entry(entry)
            self._register_categories(categories)
            inserted = self.db.execute('INSERT OR IGNORE INTO stations VALUES (?)', (station,))
            if inserted.rowcount == 1:
                self._record_capabilities(station, categories)

    def set_station_categories(self, station, categories):
        station, categories = self.parse_entry({'station': station, 'categories': categories})
        self._register_categories(categories)
        self.db.execute('INSERT OR IGNORE INTO stations VALUES (?)', (station,))
        self.db.execute('DELETE FROM station_capabilities WHERE station = ?', (station,))
        self._record_capabilities(station, categories)
        return {'station': station, 'categories': categories}

    @staticmethod
    def parse_entry(entry):
        entry = require_object(entry, 'station_entry')
        station = require_id(entry.get('station'), 'station')
        values = require_list(entry.get('categories'), 'categories')
        categories = sorted({require_id(value, 'category') for value in values})
        return station, categories

    def known_categories(self):
        return {row['category'] for row in self.db.execute('SELECT category FROM categories')}

    def get_capabilities(self, station):
        row = self.db.execute('SELECT station FROM stations WHERE station = ?', (station,)).fetchone()
        if row is None:
            return None
        return [row['category'] for row in self.db.execute(
            'SELECT category FROM station_capabilities WHERE station = ? ORDER BY category',
            (station,))]
