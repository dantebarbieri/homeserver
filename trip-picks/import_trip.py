"""Create private runtime data from a ratings workbook. Never include this in the image."""

import argparse
import html
import json
import os
import re
import secrets
import sqlite3
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import openpyxl

SCHEMA = """
CREATE TABLE trip(title TEXT NOT NULL);
CREATE TABLE people(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT UNIQUE NOT NULL,
    access TEXT UNIQUE, owner INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE sessions(
    digest TEXT PRIMARY KEY, person INTEGER REFERENCES people, expires INTEGER NOT NULL
);
CREATE TABLE activities(
    id TEXT PRIMARY KEY, city TEXT NOT NULL, archived INTEGER NOT NULL, details TEXT NOT NULL
);
CREATE TABLE votes(
    person INTEGER REFERENCES people, activity TEXT REFERENCES activities,
    score INTEGER CHECK(score BETWEEN 1 AND 5), flag TEXT NOT NULL, note TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(person,activity)
);
"""
FIELDS = ['id', 'category', 'title', 'place', 'why', 'link', 'hours', 'duration',
          'price', 'booking', 'tip', 'baby', 'babyNotes', 'tags']


def hyperlink(cell):
    if cell.hyperlink:
        url = cell.hyperlink.target
    else:
        value = str(cell.value or '')
        match = re.match(r'^=HYPERLINK\("([^"]+)"[,;]', value, re.IGNORECASE)
        url = match[1] if match else value
    if url and (urlsplit(url).scheme not in ('http', 'https') or not urlsplit(url).hostname):
        raise ValueError(f'Invalid link in {cell.parent.title} {cell.coordinate}')
    return url


def add(db, key, city, archived, details, score, flag='', note=''):
    if not re.fullmatch(r'[\w-]{1,64}', key) or not details['title']:
        raise ValueError(f'Invalid activity {key!r}')
    db.execute('INSERT INTO activities VALUES(?,?,?,?)',
               (key, city, archived, json.dumps(details, ensure_ascii=False)))
    if score is not None or flag or note:
        if score is not None and score not in range(1, 6):
            raise ValueError(f'Unexpected score on {key}')
        if flag not in ('', 'Must do', "Can't do"):
            raise ValueError(f'Unexpected flag on {key}')
        db.execute('INSERT INTO votes(person,activity,score,flag,note) VALUES(1,?,?,?,?)',
                   (key, score, flag, note))


def populate(db, book, title, name):
    db.executescript(SCHEMA)
    db.execute('INSERT INTO trip VALUES(?)', (title,))
    db.execute('INSERT INTO people(name,name_key,owner) VALUES(?,?,1)', (name, name.casefold()))
    for sheet in book:
        if sheet.title in ('How to rate', '_export'):
            continue
        if sheet.title == 'Ideas':
            for i, (city, idea, link, why, score) in enumerate(sheet.iter_rows(min_row=2, max_col=5), 2):
                if idea.value:
                    add(db, f'idea-{i}', city.value or 'Other', False, {
                        'title': idea.value, 'why': why.value or '', 'link': hyperlink(link),
                        'category': 'Family idea', 'author': name}, score.value)
            continue
        header = [c.value for c in sheet[1]]
        if header[:6] != ['ID', 'Category', 'Activity', 'Place', 'Why go', 'Link'] or header[16] != 'My notes':
            raise ValueError(f'Check column layout on {sheet.title}')
        for row in sheet.iter_rows(min_row=2, max_col=17):
            if not any(c.value for c in row):
                continue
            fields = {k: str(c.value or '') for k, c in zip(FIELDS, row)}
            fields['link'] = hyperlink(row[5])
            add(db, fields.pop('id'), sheet.title, sheet.sheet_state != 'visible', fields,
                row[14].value, row[15].value or '', row[16].value or '')
    if '_export' in book:
        expected = set()
        for (value,) in book['_export'].iter_rows(min_row=2, max_col=1, values_only=True):
            if not value:
                continue
            match = re.fullmatch(r'=(.+)!A(\d+)', value)
            if match:
                value = book[match[1].strip("'")]['A' + match[2]].value
            expected.add(value)
        actual = {r[0] for r in db.execute("SELECT id FROM activities WHERE id NOT LIKE 'idea-%'")}
        if expected and expected != actual:
            raise ValueError('Activity IDs differ from _export. Check the workbook before importing.')


def launcher(db, destination, origin):
    key = secrets.token_urlsafe(32)
    db.execute('UPDATE people SET access=? WHERE owner=1', (sha256(key.encode()).hexdigest(),))
    db.execute('DELETE FROM sessions WHERE person IN (SELECT id FROM people WHERE owner=1)')
    with destination.open('x') as f:
        f.write(f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Trip Picks · Private access</title>
<body style="font:18px system-ui;background:#f8f5ee;color:#153a36;text-align:center;padding:14vh 6vw">
<h1>Trip Picks</h1><p>This file opens your organizer account. Keep it private.</p>
<p style="margin:48px 0"><a style="color:white;background:#14685d;border-radius:32px;padding:16px 24px"
href="{html.escape(origin)}/#join={key}">Open my trip →</a></p>
<p>To invite someone, open Family and choose Add traveler.</p></body></html>''')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('database', type=Path)
    parser.add_argument('launcher', type=Path)
    parser.add_argument('--workbook', type=Path)
    parser.add_argument('--owner')
    parser.add_argument('--title', default='Our trip')
    parser.add_argument('--origin', default='https://picks.danteb.com')
    parser.add_argument('--rotate-owner', action='store_true')
    args = parser.parse_args()
    if args.rotate_owner:
        if args.workbook or not args.database.is_file():
            parser.error('Rotation requires an existing database and no workbook')
    else:
        if not args.workbook or not args.owner:
            parser.error('Specify --workbook and --owner for a new database')
        args.database.touch(exist_ok=False)
    with sqlite3.connect(args.database) as db:
        if not args.rotate_owner:
            populate(db, openpyxl.load_workbook(args.workbook), args.title, args.owner)
        launcher(db, args.launcher, args.origin.rstrip('/'))
        print(db.execute('SELECT count(*) FROM activities').fetchone()[0], 'activities,',
              db.execute('SELECT count(score) FROM votes').fetchone()[0], 'ratings')
