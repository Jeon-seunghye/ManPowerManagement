import json
import os
import sqlite3
from contextlib import contextmanager
from decimal import Decimal, ROUND_HALF_UP

from .models import AGENCIES, as_month, employee_key, month_index
from .samples import sample_people

DB_PATH = '/workspace/data/app.db'


@contextmanager
def database(*, write=False):
    path = os.environ.get('APP_DB_PATH', DB_PATH)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            if write:
                connection.execute('BEGIN IMMEDIATE')
            yield connection
    finally:
        connection.close()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def read_person(row):
    return {**json.loads(row['profile']), 'id': row['id']}


def insert_person(db, profile):
    return db.execute(
        'INSERT INTO personnel (employee_key, profile) VALUES (?, ?)',
        (employee_key(profile['employeeId']), json_text(profile)),
    ).lastrowid


def rebuild_statistics(db):
    # A person is counted once per scheduled institution/month, even with multiple projects.
    # M/M is additive across the month's projects, with overrides replacing the base value.
    groups = {}
    for row in db.execute('SELECT id, profile FROM personnel'):
        for assignment in read_person(row)['assignments']:
            start = month_index(assignment['start'])
            end = month_index(assignment['end'])
            agency = assignment['agency']
            default = Decimal(str(assignment['monthlyMM']))
            overrides = {month: Decimal(str(mm)) for month, mm in assignment.get('overrides', {}).items()}
            for index in range(start, end + 1):
                month = as_month(index)
                key = (month, agency)
                members, mm = groups.get(key, (set(), Decimal(0)))
                members.add(row['id'])
                groups[key] = (members, mm + overrides.get(month, default))

    # Keep exactly the three agency rows for every month represented in the data.
    months = {month for month, _ in groups}
    db.execute('DELETE FROM monthly_statistics')
    db.executemany(
        'INSERT INTO monthly_statistics (month, agency, headcount, monthly_mm) VALUES (?, ?, ?, ?)',
        (
            (month, agency, len(members), float(mm.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)))
            for month in sorted(months) for agency in AGENCIES
            for members, mm in [groups.get((month, agency), ((), Decimal(0)))]
        ),
    )


def init_db():
    with database(write=True) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS personnel (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_key TEXT NOT NULL UNIQUE,
            profile TEXT NOT NULL
        )''')
        db.execute('''CREATE TABLE IF NOT EXISTS app_settings (
            name TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )''')
        db.execute('''CREATE TABLE IF NOT EXISTS monthly_statistics (
            month TEXT NOT NULL,
            agency TEXT NOT NULL,
            headcount INTEGER NOT NULL,
            monthly_mm REAL NOT NULL,
            PRIMARY KEY (month, agency)
        )''')
        inserted = db.execute(
            'INSERT OR IGNORE INTO app_settings (name, value) VALUES (?, ?)',
            ('sample_people_initialized', 'true'),
        ).rowcount
        if inserted:
            if db.execute('SELECT 1 FROM personnel LIMIT 1').fetchone() is None:
                for profile in sample_people():
                    insert_person(db, profile)
            rebuild_statistics(db)
