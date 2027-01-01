"""One private trip. A personal invitation can sign in on multiple devices."""

import json
import os
import secrets
import sqlite3
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException


def digest(value):
    return sha256(value.encode()).hexdigest()


def field(name, limit, required=False):
    value = g.data.get(name, '')
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        abort(400, f'Check {name} (up to {limit} characters).')
    return value.strip()


def create_app(state, origin):
    app = Flask(__name__, static_folder='web', static_url_path='/assets')
    app.config['MAX_CONTENT_LENGTH'] = 16384
    state = Path(state).resolve()
    photos = json.loads((state / 'photos.json').read_text())
    secure = origin.startswith('https://')
    if not secure and urlsplit(origin).hostname not in ('localhost', '127.0.0.1'):
        raise ValueError('HTTPS required outside local development')
    cookie = '__Host-picks' if secure else 'picks'
    lifetime = 180 * 86400

    @app.before_request
    def authenticate():
        if request.endpoint in ('static', 'index', None):
            return
        if request.method == 'POST':
            if request.headers.get('Origin') != origin or request.mimetype != 'application/json':
                abort(403)
            g.data = request.get_json()
            if not isinstance(g.data, dict):
                abort(400)
        g.db = sqlite3.connect((state / 'trip.sqlite').as_uri() + '?mode=rw', uri=True)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
        if request.endpoint in ('health', 'join'):
            return
        if request.method == 'POST':
            # Check membership and the rating version in the same write transaction.
            g.db.execute('BEGIN IMMEDIATE')
        g.session = digest(request.cookies.get(cookie, ''))
        g.me = g.db.execute('''SELECT p.id, name, owner FROM people p JOIN sessions s
            ON p.id=s.person WHERE s.digest=? AND s.expires>unixepoch() AND p.access IS NOT NULL''',
                            (g.session,)).fetchone()
        if not g.me:
            abort(401, 'Open your personal link to sign in.')
        if request.endpoint in ('rate', 'idea') and g.data.get('person') != g.me['id']:
            abort(409, 'The signed-in traveler changed. Refresh before saving.')

    @app.teardown_request
    def close(_):
        if 'db' in g:
            g.db.close()

    @app.errorhandler(HTTPException)
    def error(exc):
        return jsonify(error=exc.description), exc.code

    @app.after_request
    def protect(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'"
        )
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return response

    @app.get('/')
    def index():
        return app.send_static_file('index.html')

    @app.get('/healthz')
    def health():
        if not g.db.execute('SELECT 1 FROM people WHERE owner=1 AND access IS NOT NULL').fetchone():
            abort(503)
        return {'ready': True}

    @app.post('/api/join')
    def join():
        key = field('key', 64, True)
        token = secrets.token_urlsafe(32)
        with g.db:
            g.db.execute('BEGIN IMMEDIATE')
            person = g.db.execute('SELECT id FROM people WHERE access=?', (digest(key),)).fetchone()
            if not person:
                abort(401, 'That link is no longer valid. Ask the organizer for a new one.')
            g.db.execute('DELETE FROM sessions WHERE expires<=unixepoch() OR digest=?',
                         (digest(request.cookies.get(cookie, '')),))
            g.db.execute('INSERT INTO sessions VALUES(?,?,unixepoch()+?)',
                         (digest(token), person['id'], lifetime))
        response = jsonify(ok=True)
        response.set_cookie(cookie, token, max_age=lifetime, secure=secure, httponly=True, samesite='Lax')
        return response

    @app.post('/api/logout')
    def logout():
        with g.db:
            g.db.execute('DELETE FROM sessions WHERE digest=?', (g.session,))
        response = jsonify(ok=True)
        response.delete_cookie(cookie, secure=secure, httponly=True, samesite='Lax')
        return response

    @app.post('/api/travelers')
    def travelers():
        if not g.me['owner']:
            abort(403)
        action = field('action', 10, True)
        key = secrets.token_urlsafe(32)
        with g.db:
            if action == 'add':
                name = field('name', 36, True)
                try:
                    g.db.execute('INSERT INTO people(name,name_key,access) VALUES(?,?,?)',
                                 (name, name.casefold(), digest(key)))
                except sqlite3.IntegrityError:
                    abort(409, 'This name already has a profile. Use a different name or replace their link.')
            elif action in ('replace', 'disable'):
                target = g.data.get('person')
                if type(target) is not int:
                    abort(400)
                access = digest(key) if action == 'replace' else None
                if not g.db.execute('UPDATE people SET access=? WHERE id=? AND owner=0',
                                    (access, target)).rowcount:
                    abort(404)
                g.db.execute('DELETE FROM sessions WHERE person=?', (target,))
            else:
                abort(400)
        return {'link': f'{origin}/#join={key}' if action != 'disable' else None}

    @app.get('/api/trip')
    def trip():
        items = []
        for row in g.db.execute('SELECT * FROM activities ORDER BY rowid'):
            key = row['id']
            items.append(dict(json.loads(row['details']), id=key, city=row['city'],
                              archived=bool(row['archived']), photo=photos.get(key)))
        mine = {v['activity']: dict(v) for v in g.db.execute(
            'SELECT activity,score,flag,note,version FROM votes WHERE person=?', (g.me['id'],))}
        return {'title': g.db.execute('SELECT title FROM trip').fetchone()[0],
                'me': dict(g.me), 'items': items, 'mine': mine}

    @app.get('/api/photo/<key>')
    def photo(key):
        if key not in photos:
            abort(404)
        return send_from_directory(state, key + '.webp', mimetype='image/webp')

    @app.get('/api/family')
    def family():
        people = g.db.execute('''SELECT id, name, owner, access IS NOT NULL AS active
            FROM people WHERE access IS NOT NULL OR ? ORDER BY id''', (g.me['owner'],))
        votes = g.db.execute('''SELECT person, activity, score, flag FROM votes v JOIN people p
            ON v.person=p.id WHERE p.access IS NOT NULL AND (score IS NOT NULL OR flag!='')''')
        return {'people': list(map(dict, people)), 'votes': list(map(dict, votes))}

    @app.post('/api/rate')
    def rate():
        key = field('activity', 64, True)
        score = g.data.get('score')
        flag = field('flag', 12)
        note = field('note', 2000)
        version = g.data.get('version')
        if score is not None and (type(score) is not int or score not in range(1, 6)):
            abort(400)
        if type(version) is not int or flag not in ('', 'Must do', "Can't do"):
            abort(400)
        who = g.me['id']
        with g.db:
            if not g.db.execute('SELECT 1 FROM activities WHERE id=?', (key,)).fetchone():
                abort(404)
            old = g.db.execute('SELECT version FROM votes WHERE person=? AND activity=?', (who, key)).fetchone()
            if version != (old[0] if old else 0):
                abort(409, 'This rating changed on another device. Refresh to see it before editing.')
            g.db.execute('INSERT OR REPLACE INTO votes VALUES(?,?,?,?,?,?)',
                         (who, key, score, flag, note, version + 1))
        return {'score': score, 'flag': flag, 'note': note, 'version': version + 1}

    @app.post('/api/ideas')
    def idea():
        city = field('city', 64, True)
        link = field('link', 1024)
        if link:
            try:
                url = urlsplit(link)
                if url.scheme not in ('http', 'https') or not url.hostname or url.username:
                    abort(400, 'Please use a website URL.')
            except ValueError:
                abort(400)
        details = {'title': field('title', 120, True), 'why': field('why', 500), 'link': link,
                   'category': 'Family idea', 'author': g.me['name']}
        key = 'idea-' + secrets.token_hex(8)
        with g.db:
            row = g.db.execute('SELECT archived FROM activities WHERE city=?', (city,)).fetchone()
            g.db.execute('INSERT INTO activities VALUES(?,?,?,?)',
                         (key, city, row[0] if row else 0, json.dumps(details)))
        return {'id': key}

    return app


if __name__ == '__main__':
    from waitress import serve

    os.umask(0o077)
    serve(create_app('/state', os.environ['PUBLIC_URL']), host='0.0.0.0', port=8080,
          max_request_body_size=16384, expose_tracebacks=False)
