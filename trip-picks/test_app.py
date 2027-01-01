import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app, digest
from import_trip import populate
from openpyxl import Workbook

ORIGIN = 'https://example.org'


def post(client, route, **data):
    return client.post('/api/' + route, headers={'Origin': ORIGIN}, json=data, base_url=ORIGIN)


def read(client, route):
    return client.get('/api/' + route, base_url=ORIGIN)


class PicksTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        self.state.joinpath('photos.json').write_text('{"A-8":{"caption":"Example"}}')
        self.state.joinpath('A-8.webp').write_bytes(b'example')
        book = Workbook()
        sheet = book.active
        sheet.title = 'A city'
        sheet.append(['ID','Category','Activity','Place','Why go','Link', *['']*10, 'My notes'])
        sheet.append(['A-8','Sights','Lake','Park','Views', '=HYPERLINK("https://example.org/","Open")',
                      *['']*8, 5, 'Must do', 'private planning note'])
        book.create_sheet('_export').append(['ID'])
        book['_export'].append(["='A city'!A2"])
        with sqlite3.connect(self.state / 'trip.sqlite') as db:
            populate(db,book,'Test trip','Organizer')
            db.execute('UPDATE people SET access=?', (digest('test-owner'),))
        db.close()
        self.app = create_app(self.state, ORIGIN)
        self.owner = self.app.test_client()
        self.guest = self.app.test_client()
        self.assertEqual(post(self.owner,'join',key='test-owner').status_code, 200)

    def invite(self):
        result = post(self.owner,'travelers',action='add',name='Guest')
        key = result.json['link'].split('#join=')[1]
        response = post(self.guest,'join',key=key)
        self.assertIn('HttpOnly',response.headers['Set-Cookie'])
        self.assertIn('Secure',response.headers['Set-Cookie'])
        return key

    def test_private_catalog(self):
        for url in ('trip','family','photo/A-8'):
            self.assertEqual(read(self.guest,url).status_code,401)
        with read(self.owner,'photo/A-8') as response:
            self.assertEqual(response.data,b'example')
        self.assertEqual(read(self.owner,'photo/trip.sqlite').status_code,404)
        self.assertEqual(read(self.owner,'trip').json['items'][0]['link'], ORIGIN+'/')
        self.assertEqual(self.owner.post('/api/logout',json={},base_url=ORIGIN).status_code,403)

    def test_separate_answers_and_private_notes(self):
        self.invite()
        self.assertEqual(read(self.guest,'trip').json['mine'],{})
        self.assertEqual(post(self.guest,'rate',person=1,activity='A-8',score=1,version=1).status_code,409)
        self.assertEqual(post(self.guest,'rate',person=2,activity='A-8',score=2,flag="Can't do",
                              note='guest private',version=0).status_code,200)
        self.assertEqual(read(self.owner,'trip').json['mine']['A-8']['score'],5)
        for client in (self.owner,self.guest):
            shared = read(client,'family')
            self.assertNotIn(b'private',shared.data)
            self.assertNotIn(b'access',shared.data)
            self.assertCountEqual([v['score'] for v in shared.json['votes']], [2,5])
        self.assertNotIn(b'private planning note', read(self.guest,'trip').data)

    def test_edit_and_clear_across_devices(self):
        def change(score,version):
            return post(self.owner,'rate',activity='A-8',person=1,score=score,version=version)

        for invalid in (0,6,True,3.5,'4'):
            self.assertEqual(change(invalid,1).status_code,400)
        self.assertEqual(change(3,1).json['version'],2)
        self.assertEqual(change(1,1).status_code,409)
        self.assertEqual(change(None,2).json['version'],3)
        self.assertEqual(read(self.owner,'family').json['votes'],[])
        self.assertEqual(change(4,3).status_code,200)
        again = create_app(self.state, ORIGIN).test_client()
        post(again,'join',key='test-owner')
        self.assertEqual(read(again,'trip').json['mine']['A-8']['score'],4)

    def test_access_revocation(self):
        old = self.invite()
        self.assertEqual(post(self.guest,'travelers',action='add',name='Other').status_code,403)
        self.assertEqual(post(self.owner,'travelers',action='add',name='guest').status_code,409)
        self.assertEqual(post(self.owner,'travelers',action='disable',person=1).status_code,404)
        result = post(self.owner,'travelers',action='replace',person=2)
        self.assertEqual(read(self.guest,'trip').status_code,401)
        self.assertEqual(post(self.guest,'join',key=old).status_code,401)
        self.assertEqual(post(self.guest,'join',key=result.json['link'].split('#join=')[1]).status_code,200)
        self.assertEqual(post(self.owner,'travelers',action='disable',person=2).status_code,200)
        self.assertEqual(read(self.guest,'trip').status_code,401)

    def test_ideas_are_shared(self):
        self.invite()
        idea = {'person':2,'title':'Walk','city':'A city','why':'It’s free'}
        self.assertEqual(post(self.guest,'ideas',**idea,link='javascript:bad').status_code,400)
        key = post(self.guest,'ideas',**idea).json['id']
        self.assertEqual(read(self.owner,'trip').json['items'][-1]['id'],key)
        self.assertEqual(post(self.owner,'rate',person=1,activity=key,score=3,version=0).status_code,200)
