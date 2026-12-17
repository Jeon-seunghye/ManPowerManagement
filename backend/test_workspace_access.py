"""In-process workspace regressions: python -m unittest -v backend.test_workspace_access."""
import asyncio
import json
import os
from copy import deepcopy
from http.cookies import SimpleCookie
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from urllib.parse import urlsplit
# Test-only accounts. They are created in a new database for each case.
ADMIN_PASSWORD = 'Fixture-Admin-Only-71!'
DEPT_PASSWORD = 'Fixture-Department-84!'
NEW_PASSWORD = 'Fixture-New-Credential-93!'
OWN = '테스트 개발부'
OTHER = '테스트 연구부'
JAN, FEB = '2199-01', '2199-02'
class ASGIClient:
    """A cookie-preserving in-process client; no network server or httpx needed."""
    def __init__(self, app):
        self.app = app
        self.cookies = {}

    def copy_session(self):
        client = ASGIClient(self.app)
        client.cookies = self.cookies.copy()
        return client
    async def request(self, method, target, payload=None):
        url = urlsplit(target)
        headers = [(b'host', b'workspace.test'), (b'accept', b'application/json')]
        data = b''
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            headers.extend([(b'content-type', b'application/json'),
                            (b'content-length', str(len(data)).encode('ascii'))])
        if self.cookies:
            cookie = '; '.join(f'{key}={value}' for key, value in self.cookies.items())
            headers.append((b'cookie', cookie.encode('latin-1')))
        scope = {
            'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
            'http_version': '1.1', 'method': method, 'scheme': 'https',
            'path': url.path, 'raw_path': url.path.encode('ascii'),
            'query_string': url.query.encode('ascii'), 'root_path': '',
            'server': ('workspace.test', 443), 'client': ('127.0.0.1', 45000),
            'headers': headers,
        }
        messages = []
        delivered = False
        disconnect = asyncio.Event()
        async def receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type': 'http.request', 'body': data, 'more_body': False}
            await disconnect.wait()
            return {'type': 'http.disconnect'}
        async def send(message):
            messages.append(message)
            if message['type'] == 'http.response.body' and not message.get('more_body'):
                disconnect.set()
        await asyncio.wait_for(self.app(scope, receive, send), timeout=15)
        start = next(message for message in messages if message['type'] == 'http.response.start')
        for name, value in start['headers']:
            if name.lower() == b'set-cookie':
                for key, cookie in SimpleCookie(value.decode('latin-1')).items():
                    if not cookie.value or (cookie['max-age'] and int(cookie['max-age']) <= 0):
                        self.cookies.pop(key, None)
                    else:
                        self.cookies[key] = cookie.coded_value
        raw = b''.join(message.get('body', b'') for message in messages
                       if message['type'] == 'http.response.body')
        content_type = dict(start['headers']).get(b'content-type', b'')
        body = json.loads(raw) if raw and b'application/json' in content_type else raw.decode('utf-8')
        return start['status'], body
def assignment(agency, mm, *, category='SI', project='테스트 과제', overrides=None):
    return {'category': category, 'agency': agency, 'project': project, 'monthlyMM': mm,
            'monthCount': 2, 'start': JAN + '-01', 'end': FEB + '-28',
            'overrides': overrides or {}}
def profile(employee_id, department=OWN, assignments=()):
    return {
        'employeeId': employee_id, 'name': '테스트 ' + employee_id,
        'company': '테스트 소속', 'department': department, 'position': '테스트 직책',
        'certificateStatus': '미제출', 'isSample': False,
        'careers': [{'workplace': '이전 테스트 소속', 'role': '테스트 역할',
                     'start': '2020-01-01', 'end': '2020-12-31', 'ongoing': False,
                     'source': '직접 입력', 'verified': False}],
        'assignments': list(assignments),
    }
class TestWorkspaceAccess(IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        scratch = self.enterContext(TemporaryDirectory(prefix='.workbase-test-', dir=root))
        self.enterContext(patch.dict(os.environ, {
            'APP_DB_PATH': str(Path(scratch) / 'test.sqlite3'),
            'WORKBASE_ADMIN_USERNAME': 'admin',
            'WORKBASE_ADMIN_PASSWORD': ADMIN_PASSWORD,
            'NVIDIA_API_KEY': '',   # tests never send anything to the hosted OCR, whatever .env holds
        }))
    async def start_workspace(self):
        from backend.main import app
        self.app = app
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
        self.addAsyncCleanup(lifespan.__aexit__, None, None, None)
        self.guest = ASGIClient(app)
    async def call(self, client, method, path, expected, payload=None):
        status, body = await client.request(method, path, payload)
        statuses = expected if isinstance(expected, tuple) else (expected,)
        self.assertIn(status, statuses, f'{method} {path}: {body!r}')
        return body
    async def login(self, username, password, role, department=None):
        client = ASGIClient(self.app)
        body = await self.call(client, 'POST', '/api/auth/login', 200,
                               {'username': username, 'password': password})
        fields = {'id', 'username', 'department', 'role', 'active'}
        self.assertTrue(fields <= body.keys())
        self.assertIs(type(body['id']), int)
        self.assertEqual(body['username'], username)
        self.assertEqual(body['role'], role)
        self.assertIs(body['active'], True)
        if department is not None:
            self.assertEqual(body['department'], department)
        me = await self.call(client, 'GET', '/api/auth/me', 200)
        self.assertEqual({key: me[key] for key in fields}, {key: body[key] for key in fields})
        return client, body
    async def admin(self):
        client, _ = await self.login('admin', ADMIN_PASSWORD, 'admin')
        return client
    async def department(self, admin, username='dept-a', department=OWN):
        await self.call(admin, 'POST', '/api/accounts', (200, 201),
                        {'username': username, 'password': DEPT_PASSWORD, 'department': department})
        return await self.login(username, DEPT_PASSWORD, 'department', department)
    async def get_profile(self, client, record_id):
        people = await self.call(client, 'GET', '/api/people', 200)
        matching = [person for person in people if person['id'] == record_id]
        self.assertEqual(len(matching), 1)
        return matching[0]
    async def test_guest_cannot_read_or_write_protected_apis(self):
        await self.start_workspace()
        await self.call(self.guest, 'GET', '/api/health', 200)
        requests = [
            ('GET', '/api/auth/me', None),
            ('POST', '/api/auth/password', {'currentPassword': ADMIN_PASSWORD, 'newPassword': NEW_PASSWORD}),
            ('GET', '/api/departments', None),
            ('GET', '/api/accounts', None),
            ('POST', '/api/accounts', {'username': 'dept-a', 'password': DEPT_PASSWORD, 'department': OWN}),
            ('PATCH', '/api/accounts/1', {'active': False}),
            ('GET', '/api/people', None),
            ('POST', '/api/people', profile('TEST-GUEST')),
            ('PUT', '/api/people/1', profile('TEST-GUEST')),
            ('GET', '/api/filters', None),
            ('PUT', '/api/filters', {'search': '테스트'}),
            ('GET', '/api/statistics', None),
        ]
        for method, path, payload in requests:
            with self.subTest(method=method, path=path):
                await self.call(self.guest, method, path, 401, payload)
    async def test_department_reads_shared_assignments_without_private_fields(self):
        await self.start_workspace()
        admin = await self.admin()
        own, _ = await self.department(admin)
        mine = await self.call(admin, 'POST', '/api/people', 201, profile('TEST-MINE'))
        other = await self.call(admin, 'POST', '/api/people', 201,
                                profile('TEST-OTHER', OTHER, [assignment('NIA', 0.5)]))
        departments = await self.call(own, 'GET', '/api/departments', 200)
        self.assertTrue({OWN, OTHER} <= set(departments))
        own_view = await self.get_profile(own, mine['id'])
        self.assertEqual(own_view['employeeId'], mine['employeeId'])
        self.assertEqual(own_view['careers'], mine['careers'])
        self.assertIs(own_view['hasOverAllocation'], False)
        other_view = await self.get_profile(own, other['id'])
        self.assertEqual(other_view, {key: other[key] for key in ('id', 'name', 'department', 'assignments')})
        admin_view = await self.get_profile(admin, other['id'])
        self.assertEqual(admin_view['employeeId'], other['employeeId'])
        self.assertEqual(admin_view['careers'], other['careers'])
        self.assertIs(admin_view['hasOverAllocation'], False)
    async def test_department_can_only_create_and_update_own_personnel(self):
        await self.start_workspace()
        admin = await self.admin()
        dept, _ = await self.department(admin)
        payload = profile('TEST-OWN')
        own = await self.call(dept, 'POST', '/api/people', 201, payload)
        mine_path = f"/api/people/{own['id']}"
        updated = await self.call(dept, 'PUT', mine_path, 200, {**payload, 'position': '수정 직책'})
        self.assertEqual(updated['position'], '수정 직책')
        foreign = profile('TEST-FOREIGN', OTHER)
        await self.call(dept, 'POST', '/api/people', 403, foreign)
        await self.call(dept, 'PUT', mine_path, 403, {**payload, 'department': OTHER})
        other = await self.call(admin, 'POST', '/api/people', 201, foreign)
        other_path = f"/api/people/{other['id']}"
        await self.call(dept, 'PUT', other_path, 403, foreign)
        await self.call(dept, 'PUT', other_path, 403, {**foreign, 'department': OWN})
        self.assertEqual((await self.get_profile(admin, own['id']))['department'], OWN)
        self.assertEqual((await self.get_profile(admin, other['id']))['department'], OTHER)
    async def test_account_and_credential_changes_require_admin(self):
        await self.start_workspace()
        admin = await self.admin()
        dept, user = await self.department(admin)
        path = f"/api/accounts/{user['id']}"
        await self.call(dept, 'GET', '/api/accounts', 403)
        await self.call(dept, 'POST', '/api/accounts', 403,
                        {'username': 'dept-b', 'password': NEW_PASSWORD, 'department': OWN})
        await self.call(dept, 'PATCH', path, 403, {'password': NEW_PASSWORD})
        await self.call(dept, 'POST', '/api/auth/password', 403,
                        {'currentPassword': DEPT_PASSWORD, 'newPassword': NEW_PASSWORD})
        accounts = await self.call(admin, 'GET', '/api/accounts', 200)
        self.assertIn(user, accounts)
        await self.call(admin, 'PATCH', path, (200, 204), {'password': NEW_PASSWORD})
        await self.call(dept, 'GET', '/api/auth/me', 401)
        await self.call(self.guest, 'POST', '/api/auth/login', 401,
                        {'username': user['username'], 'password': DEPT_PASSWORD})
        await self.login(user['username'], NEW_PASSWORD, 'department', OWN)
    async def test_admin_password_change_invalidates_session(self):
        await self.start_workspace()
        admin = await self.admin()
        await self.call(admin, 'POST', '/api/auth/password', (200, 204),
                        {'currentPassword': ADMIN_PASSWORD, 'newPassword': NEW_PASSWORD})
        await self.call(admin, 'GET', '/api/auth/me', 401)
        await self.call(self.guest, 'POST', '/api/auth/login', 401,
                        {'username': 'admin', 'password': ADMIN_PASSWORD})
        await self.login('admin', NEW_PASSWORD, 'admin')
    async def test_inactive_account_loses_access_and_needs_new_session_after_reactivation(self):
        await self.start_workspace()
        admin = await self.admin()
        dept, user = await self.department(admin)
        old_session = dept.copy_session()
        path = f"/api/accounts/{user['id']}"
        await self.call(admin, 'PATCH', path, (200, 204), {'active': False})
        await self.call(dept, 'GET', '/api/auth/me', 401)
        await self.call(dept, 'GET', '/api/people', 401)
        credentials = {'username': user['username'], 'password': DEPT_PASSWORD}
        await self.call(self.guest, 'POST', '/api/auth/login', (401, 403), credentials)
        await self.call(admin, 'PATCH', path, (200, 204), {'active': True})
        await self.call(old_session, 'GET', '/api/auth/me', 401)
        await self.login(user['username'], DEPT_PASSWORD, 'department', OWN)
    async def test_logout_revokes_existing_session(self):
        await self.start_workspace()
        admin = await self.admin()
        previous = admin.copy_session()
        await self.call(admin, 'POST', '/api/auth/logout', (200, 204))
        await self.call(admin, 'GET', '/api/auth/me', 401)
        await self.call(previous, 'GET', '/api/auth/me', 401)
    async def test_cross_tab_limit_and_override_precedence_allow_exactly_100_percent(self):
        await self.start_workspace()
        admin = await self.admin()
        exact = profile('TEST-CROSS-TAB', OWN, [assignment('서울시', 0.7),
                        assignment('서울시', 0.4, category='연구과제', overrides={JAN: 0.3, FEB: 0})])
        created = await self.call(admin, 'POST', '/api/people', 201, exact)
        path = f"/api/people/{created['id']}"
        over = deepcopy(exact)
        over['assignments'][1]['overrides'][FEB] = 0.3001
        problem = await self.call(admin, 'PUT', path, 422, over)
        self.assertIn(FEB, problem['detail'])
        self.assertIn('0.01%p', problem['detail'])
        stored = await self.get_profile(admin, created['id'])
        self.assertEqual(stored['assignments'], created['assignments'])
        self.assertIs(stored['hasOverAllocation'], False)
    async def test_same_agency_projects_cannot_exceed_person_month_limit(self):
        await self.start_workspace()
        admin = await self.admin()
        over = profile('TEST-SAME-AGENCY', OWN, [assignment('NIA', 0.6, project='과제 A'),
                                                assignment('NIA', 0.41, project='과제 B')])
        error = await self.call(admin, 'POST', '/api/people', 422, over)
        self.assertIn(JAN, error['detail'])
        self.assertIn('1%p', error['detail'])
        people = await self.call(admin, 'GET', '/api/people', 200)
        self.assertNotIn(over['employeeId'], [person['employeeId'] for person in people])
    async def test_agency_totals_can_exceed_one_mm_across_people(self):
        await self.start_workspace()
        admin = await self.admin()
        for number in (1, 2):
            await self.call(admin, 'POST', '/api/people', 201,
                            profile(f'TEST-AGG-{number}', OWN, [assignment('NIA', 0.75)]))
        totals = await self.call(admin, 'GET', f'/api/statistics?month={JAN}&category=SI&agency=NIA', 200)
        self.assertEqual(totals, [{'month': JAN, 'category': 'SI', 'agency': 'NIA', 'headcount': 2, 'monthlyMM': 1.5}])

    async def test_statistics_keep_the_two_fields_of_one_agency_apart(self):
        await self.start_workspace()
        admin = await self.admin()
        await self.call(admin, 'POST', '/api/people', 201, profile('TEST-FIELD-1', OWN, [
            assignment('NIA', 0.5), assignment('NIA', 0.25, category='연구과제', project='연구 과제')]))
        await self.call(admin, 'POST', '/api/people', 201, profile('TEST-FIELD-2', OWN, [
            assignment('기타', 0.4, category='연구과제', project='연구 과제')]))
        month = await self.call(admin, 'GET', f'/api/statistics?month={JAN}', 200)
        self.assertEqual([(row['category'], row['agency'], row['headcount'], row['monthlyMM']) for row in month], [
            ('SI', '서울시', 0, 0), ('SI', 'NIA', 1, 0.5), ('SI', '기타', 0, 0),
            ('연구과제', '서울시', 0, 0), ('연구과제', 'NIA', 1, 0.25), ('연구과제', '기타', 1, 0.4)])
        from urllib.parse import urlencode
        query = lambda **values: '/api/statistics?' + urlencode(values)   # the address must be ASCII
        research = await self.call(admin, 'GET', query(month=JAN, category='연구과제', agency='기타'), 200)
        self.assertEqual(research, [{'month': JAN, 'category': '연구과제', 'agency': '기타', 'headcount': 1, 'monthlyMM': 0.4}])
        await self.call(admin, 'GET', query(category='없는 분야'), 422)
        await self.call(admin, 'GET', query(agency='연구과제'), 422)   # no longer an agency

    async def test_records_from_before_field_and_agency_were_split_are_converted(self):
        from backend.storage import database, init_db, insert_person
        # '연구과제' used to be one of the agencies, and nothing said which agency such a task was for.
        init_db()
        old = [{key: value for key, value in assignment(agency, mm, project=name).items() if key != 'category'}
               for agency, mm, name in (('서울시', 0.5, '운영 사업'), ('연구과제', 0.3, '연구 과제'))]
        with database(write=True) as db:
            record_id = insert_person(db, profile('TEST-OLD-FORM', OWN, old))
            db.execute('DROP TABLE monthly_statistics')
            db.execute('CREATE TABLE monthly_statistics (month TEXT NOT NULL, agency TEXT NOT NULL, headcount INTEGER NOT NULL, '
                       'monthly_mm REAL NOT NULL, PRIMARY KEY (month, agency))')
        await self.start_workspace()
        admin = await self.admin()
        stored = (await self.get_profile(admin, record_id))['assignments']
        self.assertEqual([(item['category'], item['agency'], item['project'], item['monthlyMM']) for item in stored],
                         [('SI', '서울시', '운영 사업', 0.5), ('연구과제', '기타', '연구 과제', 0.3)])
        totals = await self.call(admin, 'GET', f'/api/statistics?month={JAN}', 200)
        self.assertEqual({(row['category'], row['agency']): row['monthlyMM'] for row in totals if row['headcount']},
                         {('SI', '서울시'): 0.5, ('연구과제', '기타'): 0.3})
        # A page left open from before the change still saves, by the same rule.
        late = await self.call(admin, 'POST', '/api/people', 201, profile('TEST-OLD-PAGE', OWN, old[1:]))
        self.assertEqual((late['assignments'][0]['category'], late['assignments'][0]['agency']), ('연구과제', '기타'))
        with database() as db:
            init_db_again = [row['profile'] for row in db.execute('SELECT profile FROM personnel ORDER BY id')]
        init_db()   # nothing is left to convert
        with database() as db:
            self.assertEqual([row['profile'] for row in db.execute('SELECT profile FROM personnel ORDER BY id')], init_db_again)
    async def test_filters_are_isolated_even_for_accounts_in_same_department(self):
        await self.start_workspace()
        admin = await self.admin()
        first, _ = await self.department(admin)
        second, _ = await self.department(admin, 'dept-b')
        before = await self.call(second, 'GET', '/api/filters', 200)
        first_filters = {'search': '첫 계정', 'agency': 'NIA'}
        second_filters = {'search': '다른 계정', 'agency': '기타'}
        await self.call(first, 'PUT', '/api/filters', 200, first_filters)
        self.assertEqual(await self.call(second, 'GET', '/api/filters', 200), before)
        await self.call(second, 'PUT', '/api/filters', 200, second_filters)
        await self.call(admin, 'PUT', '/api/filters', 200, {'search': '관리자'})
        self.assertEqual(await self.call(first, 'GET', '/api/filters', 200), first_filters)
        self.assertEqual(await self.call(second, 'GET', '/api/filters', 200), second_filters)
    async def test_existing_over_limit_profile_is_preserved_and_flagged(self):
        from backend.storage import database, init_db, insert_person, read_person, rebuild_statistics
        # Seed the existing personnel format before the app lifespan; no auth-schema access.
        init_db()
        legacy = profile('TEST-LEGACY', OWN, [assignment('서울시', 0.7), assignment('기타', 0.5, category='연구과제')])
        with database(write=True) as db:
            record_id = insert_person(db, legacy)
            rebuild_statistics(db)
        await self.start_workspace()
        admin = await self.admin()
        owner, _ = await self.department(admin)
        for client in (admin, owner):
            view = await self.get_profile(client, record_id)
            self.assertEqual(view, {**legacy, 'id': record_id, 'hasOverAllocation': True})
        with database() as db:
            row = db.execute('SELECT id, profile FROM personnel WHERE id = ?', (record_id,)).fetchone()
            self.assertEqual(read_person(row), {**legacy, 'id': record_id})
