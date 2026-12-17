"""KOSA certificate parsing, grading, saving, and project registration.

python -m unittest -v backend.test_kosa
Every name, company and number below is made up for the tests.
"""
import asyncio
import json
import os
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from backend import kosa
from backend import test_workspace_access as base
from backend.kosa_ocr import Line, Page, Row
from backend.test_workspace_access import OTHER, OWN, profile

WORK = [60, 130, 330, 520, 720, 900]
TECH = [60, 130, 330, 470, 600, 730, 800, 900]
FOUR = [60, 330, 520, 720, 900]


def make_row(top, bounds, cells, *, score=0.99, left=None):
    """A table row; each cell is a string or a list of (text, indent) wrapped lines."""
    row = Row(top=top, bottom=top + 60, left=bounds[0] if left is None else left, right=bounds[-1], bounds=bounds)
    for index, cell in enumerate(cells):
        wrapped = [(cell, 0)] if isinstance(cell, str) else cell
        for number, (text, indent) in enumerate(wrapped):
            if not text:
                continue
            x, y = bounds[index] + 6 + indent, top + 8 + 22 * number
            right = min(x + 14 * len(text), bounds[index + 1] - 4)   # printed text stays inside its cell
            row.lines.append(Line(text=text, score=score, x0=x, y0=y, x1=right, y1=y + 20,
                                  ink_left=x, ink_right=right, height=20))
    return row


def loose(text, y):
    return Line(text=text, score=0.99, x0=100, y0=y, x1=100 + 14 * len(text), y1=y + 20, ink_left=100, height=20)


def label(text, top, bottom):
    row = Row(top=top, bottom=bottom, left=10, right=60, bounds=[10, 60])
    if text:
        row.lines.append(Line(text=text, score=0.99, x0=14, y0=top + 20, x1=56, y1=top + 40, ink_left=14, height=20))
    return row


def first_page():
    rows = [
        make_row(100, [10, 130, 330, 520, 900], ['성명', '홍길동', '생년월일', '1990.01.02']),
        make_row(160, [60, 130, 330, 520, 900], ['회사명', '(주)가나다', '사업자등록번호', '000-00-00000']),
        label('현근무처', 160, 220),
        make_row(300, WORK, ['확인여부', '근무기간', '회사명', '담당업무', '부서/직위']),
        make_row(360, WORK, ['확인', '2020.01.01 ~ 2022.12.31', '(주)가나다', 'SW개발>응용SW개발', '개발팀/과장']),
        make_row(420, WORK, ['미확인', '2015.03.01 ~ 2019.12.31', '(주)라마바', 'SW개발>응용SW개발', '개발팀/대리']),
        label('근무경력', 300, 480),
        make_row(500, FOUR, ['학교명', '학과(전공)', '수학기간', '학위']),
        make_row(560, FOUR, ['가나대학교', '컴퓨터공학', '2009.03.01~2013.02.20', '학사']),
        label('학력', 500, 620),
        make_row(700, TECH, ['확인여부', '참여사업명', '참여기간', '발주자', '소속사', '직위', '담당업무']),
        make_row(760, TECH, ['확인', [('2021년 통합시스템', 0), ('운영 및 유지관리', 6)], '2021.01.01 ~ 2021.12.31',
                             '가나시', '(주)가나다', '과장', 'IT품질관리>IT품질관리']),
        label('기술경력', 700, 820),
    ]
    page = Page(number=1, width=1000, height=1400, rows=rows)
    page.loose = [loose('발급번호 : AB12-CD34-EF56', 20), loose('소프트웨어기술자 경력증명서', 50)]
    return page


def second_page():
    rows = [
        make_row(100, TECH, ['확인', [('플랫폼 고도', 0), ('화 사업', 0)], '2020.02.01 ~ 2020.11.30',
                             '다라청', '(주)가나다', '과장', 'IT품질관리>IT품질관리']),
        make_row(160, TECH, ['확인', 'loT 관제 구축', '2019.05.01 ~ 2019.12.31', '마바원', '(주)라마바', '대리',
                             'SW개발>응용SW개발'], score=0.7),
        label('', 100, 220),
        make_row(260, [10, 900], [[('위 사실을 증명합니다.', 0), ('2024년 5월 7일', 0)]]),
    ]
    return Page(number=2, width=1000, height=1400, rows=rows)


class CertificateParsing(TestCase):
    def test_reads_every_section_across_pages(self):
        result = kosa.parse_pages([first_page(), second_page()])
        record = result['record']
        self.assertEqual({key: record[key] for key in ('name', 'birthDate', 'company', 'issueNumber', 'issuedOn', 'pages')},
                         {'name': '홍길동', 'birthDate': '1990-01-02', 'company': '(주)가나다',
                          'issueNumber': 'AB12-CD34-EF56', 'issuedOn': '2024-05-07', 'pages': 2})
        self.assertEqual([(w['verified'], w['start'], w['end'], w['company'], w['duty'], w['department'], w['position'])
                          for w in record['work']],
                         [(True, '2020-01-01', '2022-12-31', '(주)가나다', 'SW개발 > 응용SW개발', '개발팀', '과장'),
                          (False, '2015-03-01', '2019-12-31', '(주)라마바', 'SW개발 > 응용SW개발', '개발팀', '대리')])
        self.assertEqual(record['education'][0]['school'], '가나대학교')
        self.assertEqual((record['education'][0]['start'], record['education'][0]['end']), ('2009-03-01', '2013-02-20'))
        # The table continues on page 2 without its header or section label.
        self.assertEqual([(t['project'], t['start'], t['end'], t['client'], t['page']) for t in record['tech']], [
            ('2021년 통합시스템 운영 및 유지관리', '2021-01-01', '2021-12-31', '가나시', 1),   # indented wrap = a space
            ('플랫폼 고도화 사업', '2020-02-01', '2020-11-30', '다라청', 2),                   # plain wrap = no space
            ('IoT 관제 구축', '2019-05-01', '2019-12-31', '마바원', 2),
        ])
        self.assertEqual([note['tech'] for note in result['pages']], [1, 2])
        self.assertTrue(any('기술경력 1건' in warning for warning in result['warnings']), result['warnings'])

    def test_stray_column_line_does_not_shift_cells(self):
        page = first_page()
        split = [60, 130, 200, 330, 520, 720, 900]   # a watermark stroke read as a column line
        page.rows[4] = make_row(360, split, ['확인', '', '', '', '', ''])
        page.rows[4].lines += make_row(360, WORK, ['', '2020.01.01 ~ 2022.12.31', '(주)가나다', 'SW개발>응용SW개발',
                                                   '개발팀/과장']).lines
        work = kosa.parse_pages([page, second_page()])['record']['work']
        self.assertEqual((work[0]['start'], work[0]['end'], work[0]['company']), ('2020-01-01', '2022-12-31', '(주)가나다'))

    def test_header_under_the_watermark_is_not_read_as_data(self):
        page = first_page()
        # The watermark printed over the 학력 header: column names broken up, one extra column line.
        page.rows[7] = make_row(500, [60, 330, 420, 520, 720, 900], ['학교명과', '학', '술', '정', '학위신부'])
        record = kosa.parse_pages([page, second_page()])['record']
        self.assertEqual([(e['school'], e['degree']) for e in record['education']], [('가나대학교', '학사')])
        self.assertEqual(len(record['work']), 2)

    def test_personal_details_survive_a_lost_column_line(self):
        cases = {
            # the line between the name and the next label was not found
            'value joined to the next label': (
                make_row(100, [10, 130, 520, 900], ['성명', '홍길동생년월일', '1990.01.02']),
                make_row(160, [60, 130, 520, 900], ['회사명', '(주)가나다 사업자등록번호', '000-00-00000'])),
            # the line between a label and its value was not found
            'label joined to its value': (
                make_row(100, [10, 330, 520, 900], ['성명 홍길동', '생년월일', '1990.01.02']),
                make_row(160, [60, 520, 900], ['회사명 (주)가나다 사업자등록번호', '000-00-00000'])),
            'no column line at all': (
                make_row(100, [10, 900], ['성명 홍길동 생년월일 1990.01.02']),
                make_row(160, [60, 900], ['회사명 (주)가나다 사업자등록번호 000-00-00000'])),
        }
        for name, (person, workplace) in cases.items():
            with self.subTest(name):
                page = first_page()
                page.rows[0], page.rows[1] = person, workplace
                record = kosa.parse_pages([page, second_page()])['record']
                self.assertEqual((record['name'], record['birthDate'], record['company']),
                                 ('홍길동', '1990-01-02', '(주)가나다'))
                self.assertEqual(len(record['work']), 2)

    def test_column_heading_is_not_taken_for_the_workplace(self):
        heading = make_row(300, WORK, ['확인여부', '근무기간', '회사명', '담당업무', '부서/직위'])
        self.assertEqual(kosa.personal_details(kosa.split_cells(heading)), {})
        blank = make_row(160, [60, 130, 330, 520, 900], ['회사명', '', '사업자등록번호', '000-00-00000'])
        self.assertEqual(kosa.personal_details(kosa.split_cells(blank)), {})

    def test_hidden_line_and_stray_line_in_one_row(self):
        # Under the watermark one column line is missed and a stroke is taken for another:
        # the row still has seven cells, in the wrong places.
        page = first_page()
        wrong = [60, 330, 470, 490, 600, 730, 800, 900]
        page.rows[11] = Row(top=760, bottom=820, left=60, right=900, bounds=wrong, lines=page.rows[11].lines)
        tech = kosa.parse_pages([page, second_page()])['record']['tech'][0]
        self.assertEqual((tech['verified'], tech['project'], tech['start'], tech['end'], tech['client']),
                         (True, '2021년 통합시스템 운영 및 유지관리', '2021-01-01', '2021-12-31', '가나시'))

    def test_single_row_continued_on_the_next_page(self):
        # With one row on the page there is no inner ruling line, so the row reaches
        # across the empty cell that holds the section label on the first page.
        only = make_row(100, TECH, ['확인', '플랫폼 고도화 사업', '2020.02.01 ~ 2020.11.30', '다라청', '(주)가나다', '과장',
                                    'IT품질관리>IT품질관리'])
        only.left, only.bounds = 10, [10] + TECH
        closing = make_row(260, [10, 900], [[('위 사실을 증명합니다.', 0), ('2024년 5월 7일', 0)]])
        result = kosa.parse_pages([first_page(), Page(number=2, width=1000, height=1400, rows=[only, closing])])
        self.assertEqual([(t['project'], t['start'], t['end'], t['page']) for t in result['record']['tech']],
                         [('2021년 통합시스템 운영 및 유지관리', '2021-01-01', '2021-12-31', 1),
                          ('플랫폼 고도화 사업', '2020-02-01', '2020-11-30', 2)])
        self.assertFalse([warning for warning in result['warnings'] if '열을 나누지' in warning], result['warnings'])

    def test_unreadable_period_is_flagged_not_guessed(self):
        page = first_page()
        page.rows[4] = make_row(360, WORK, ['확인', '2020.01.01 ~', '(주)가나다', 'SW개발>응용SW개발', '개발팀/과장'])
        result = kosa.parse_pages([page, second_page()])
        entry = result['record']['work'][0]
        self.assertEqual((entry['start'], entry['end']), ('2020-01-01', ''))
        self.assertTrue(entry['issues'])
        self.assertTrue(any('근무경력 1건' in warning for warning in result['warnings']))

    def test_dropped_row_is_reported(self):
        page = second_page()
        page.loose.append(loose('2018.01.01 ~ 2018.06.30', 700))   # printed, but not inside any table row
        warnings = kosa.parse_pages([first_page(), page])['warnings']
        self.assertTrue(any('2쪽' in warning and '날짜' in warning for warning in warnings), warnings)

    def test_missing_last_page_is_reported(self):
        warnings = kosa.parse_pages([first_page()])['warnings']
        self.assertTrue(any('발급일' in warning for warning in warnings), warnings)

    def test_other_documents_are_refused(self):
        page = Page(number=1, width=1000, height=1400, loose=[loose('거래명세서', 50), loose('합계 1,000원', 90)])
        with self.assertRaises(ValueError):
            kosa.parse_pages([page])


class CareerGrade(TestCase):
    def months(self, *periods):
        return kosa.career_months([{'verified': v, 'start': s, 'end': e} for v, s, e in periods])

    def test_whole_months_and_days(self):
        self.assertEqual(self.months((True, '2020-01-01', '2020-12-31')), 12)
        self.assertEqual(self.months((True, '2016-04-11', '2021-12-03')), 67)
        self.assertEqual(self.months((True, '2020-01-01', '2020-01-20')), 0)

    def test_overlap_counts_once_and_unverified_is_left_out(self):
        self.assertEqual(self.months((True, '2020-01-01', '2020-12-31'), (True, '2020-07-01', '2021-06-30')), 18)
        self.assertEqual(self.months((True, '2020-01-01', '2020-12-31'), (False, '2021-01-01', '2021-12-31')), 12)
        self.assertEqual(self.months((True, '', '2021-12-31'), (True, '2021-13-01', '2021-12-31')), 0)

    def test_grade_boundaries(self):
        self.assertEqual([kosa.grade_for(m) for m in (0, 35, 36, 71, 72, 107, 108, 400)],
                         ['초급', '초급', '중급', '중급', '고급', '고급', '특급', '특급'])

    def test_summary_uses_verified_work_career(self):
        summary = kosa.with_summary({'work': [{'verified': True, 'start': '2015-01-01', 'end': '2020-12-31'}],
                                     'tech': [{'verified': True, 'start': '2019-01-01', 'end': '2019-12-31'}]})
        self.assertEqual((summary['workMonths'], summary['techMonths'], summary['grade']), (72, 12, '고급'))


def record(name='테스트 KOSA-1', **changes):
    data = {
        'name': name, 'birthDate': '1990-01-02', 'company': '테스트 소속', 'issueNumber': 'TEST-0000-0001',
        'issuedOn': '2024-05-07', 'pages': 2,
        'work': [{'verified': True, 'start': '2014-01-01', 'end': '2020-12-31', 'company': '테스트 소속',
                  'duty': 'SW개발 > 응용SW개발', 'department': '개발팀', 'position': '과장'}],
        'tech': [{'verified': True, 'project': '테스트 사업', 'start': '2019-01-01', 'end': '2019-12-31',
                  'client': '테스트 발주처', 'company': '테스트 소속', 'position': '과장', 'duty': 'SW개발 > 응용SW개발'}],
        'licenses': [], 'education': [], 'training': [], 'awards': [],
    }
    data.update(changes)
    return data


async def send_raw(client, path, data, declared=None):
    """POST bytes as a PDF upload through the in-process client."""
    cookie = '; '.join(f'{key}={value}' for key, value in client.cookies.items())
    scope = {
        'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'http_version': '1.1',
        'method': 'POST', 'scheme': 'https', 'path': path, 'raw_path': path.encode('ascii'),
        'query_string': b'', 'root_path': '', 'server': ('workspace.test', 443), 'client': ('127.0.0.1', 45000),
        'headers': [(b'host', b'workspace.test'), (b'content-type', b'application/pdf'),
                    (b'content-length', str(len(data) if declared is None else declared).encode('ascii')),
                    (b'cookie', cookie.encode('latin-1'))],
    }
    messages, sent, done = [], False, asyncio.Event()

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {'type': 'http.request', 'body': data, 'more_body': False}
        await done.wait()
        return {'type': 'http.disconnect'}

    async def send(message):
        messages.append(message)
        if message['type'] == 'http.response.body' and not message.get('more_body'):
            done.set()

    await asyncio.wait_for(client.app(scope, receive, send), timeout=60)
    status = next(message['status'] for message in messages if message['type'] == 'http.response.start')
    body = b''.join(message.get('body', b'') for message in messages if message['type'] == 'http.response.body')
    return status, json.loads(body)


class Workspace(IsolatedAsyncioTestCase):
    setUp = base.TestWorkspaceAccess.setUp
    start_workspace = base.TestWorkspaceAccess.start_workspace
    call = base.TestWorkspaceAccess.call
    login = base.TestWorkspaceAccess.login
    admin = base.TestWorkspaceAccess.admin
    department = base.TestWorkspaceAccess.department
    get_profile = base.TestWorkspaceAccess.get_profile


class CertificateSaving(Workspace):
    async def test_guest_and_bad_uploads_are_refused(self):
        await self.start_workspace()
        for path, payload in (('/api/kosa/apply', {'personId': 1, 'record': record()}),
                              ('/api/kosa/summary', {'work': []}), ('/api/kosa/recognize', None),
                              ('/api/projects', {})):
            await self.call(self.guest, 'POST', path, 401, payload)
        admin = await self.admin()
        status, body = await send_raw(admin, '/api/kosa/recognize', b'not a pdf at all')
        self.assertEqual(status, 422, body)
        self.assertIn('PDF', body['detail'])
        status, _ = await send_raw(admin, '/api/kosa/recognize', b'%PDF-1.4', declared=21 * 1024 * 1024)
        self.assertEqual(status, 413)
        status, _ = await send_raw(admin, '/api/kosa/recognize', b'')
        self.assertEqual(status, 422)

    async def test_screen_is_told_what_reads_the_pages(self):
        await self.start_workspace()
        await self.call(self.guest, 'GET', '/api/kosa/engine', 401)
        admin = await self.admin()
        person = await self.call(admin, 'POST', '/api/people', 201, profile('KOSA-1'))
        request = {'personId': person['id'], 'record': record()}
        with patch.dict(os.environ, {'NVIDIA_API_KEY': ''}):   # the key left empty: nothing leaves this computer
            self.assertEqual(await self.call(admin, 'GET', '/api/kosa/engine', 200),
                             {'engine': 'PP-OCRv5', 'remote': False, 'host': ''})
            saved = await self.call(admin, 'POST', '/api/kosa/apply', 200, request)
            self.assertEqual(saved['kosa']['engine'], 'PP-OCRv5')
        with patch.dict(os.environ, {'NVIDIA_API_KEY': 'not-a-real-key', 'NVIDIA_OCR_URL': ''}):
            self.assertEqual(await self.call(admin, 'GET', '/api/kosa/engine', 200),
                             {'engine': 'NVIDIA nemotron-ocr-v2', 'remote': True, 'host': 'ai.api.nvidia.com'})
            saved = await self.call(admin, 'POST', '/api/kosa/apply', 200, request)
            self.assertEqual(saved['kosa']['engine'], 'NVIDIA nemotron-ocr-v2')

    async def test_summary_matches_saved_grade(self):
        await self.start_workspace()
        admin = await self.admin()
        summary = await self.call(admin, 'POST', '/api/kosa/summary', 200, record())
        self.assertEqual(summary, {'workMonths': 84, 'techMonths': 12, 'careerMonths': 84, 'grade': '고급'})
        await self.call(admin, 'POST', '/api/kosa/summary', 200, {'work': 'x', 'tech': [3, None]})

    async def test_apply_updates_person_and_keeps_typed_careers(self):
        await self.start_workspace()
        admin = await self.admin()
        owner, _ = await self.department(admin)
        outsider, _ = await self.department(admin, 'dept-b', OTHER)
        person = await self.call(admin, 'POST', '/api/people', 201, profile('KOSA-1'))
        self.assertNotIn('kosa', person)
        request = {'personId': person['id'], 'record': record()}
        await self.call(outsider, 'POST', '/api/kosa/apply', 403, request)
        saved = await self.call(owner, 'POST', '/api/kosa/apply', 200, request)
        self.assertEqual(saved['certificateStatus'], '인식 완료')
        self.assertEqual((saved['kosa']['grade'], saved['kosa']['careerMonths']), ('고급', 84))
        self.assertEqual(saved['kosa']['tech'][0]['project'], '테스트 사업')
        self.assertEqual([(c['workplace'], c['source'], c['verified']) for c in saved['careers']],
                         [('테스트 소속', kosa.SOURCE, True), ('이전 테스트 소속', '직접 입력', False)])
        self.assertEqual((saved['company'], saved['department'], saved['position']),
                         (person['company'], person['department'], person['position']))

        # A newer certificate replaces the earlier one instead of piling up.
        longer = record(work=[{**record()['work'][0], 'start': '2010-01-01'}])
        again = await self.call(owner, 'POST', '/api/kosa/apply', 200, {'personId': person['id'], 'record': longer})
        self.assertEqual(len(again['careers']), 2)
        self.assertEqual(again['kosa']['grade'], '특급')

        # Editing the person keeps the certificate, and it cannot be forged through the form.
        edited = await self.call(owner, 'PUT', f"/api/people/{person['id']}", 200,
                                 {**profile('KOSA-1'), 'position': '수정 직책', 'careers': again['careers'],
                                  'kosa': {'work': [], 'grade': '초급'}})
        self.assertEqual((edited['position'], edited['kosa']['grade']), ('수정 직책', '특급'))
        self.assertEqual((await self.get_profile(owner, person['id']))['kosa']['grade'], '특급')
        self.assertNotIn('kosa', await self.get_profile(outsider, person['id']))

    async def test_name_mismatch_needs_confirmation(self):
        await self.start_workspace()
        admin = await self.admin()
        person = await self.call(admin, 'POST', '/api/people', 201, profile('KOSA-1'))
        other_name = {'personId': person['id'], 'record': record(name='다른 이름')}
        problem = await self.call(admin, 'POST', '/api/kosa/apply', 409, other_name)
        self.assertIn('성명', problem['detail'])
        self.assertNotIn('kosa', await self.get_profile(admin, person['id']))
        await self.call(admin, 'POST', '/api/kosa/apply', 200, {**other_name, 'confirmNameMismatch': True})
        await self.call(admin, 'POST', '/api/kosa/apply', 404, {'personId': 987654, 'record': record()})

    async def test_new_person_from_certificate(self):
        await self.start_workspace()
        admin = await self.admin()
        owner, _ = await self.department(admin)
        new = {'employeeId': 'KOSA-NEW', 'department': OWN, 'position': '테스트 직책', 'company': ''}
        await self.call(owner, 'POST', '/api/kosa/apply', 403,
                        {'newPerson': {**new, 'department': OTHER}, 'record': record()})
        created = await self.call(owner, 'POST', '/api/kosa/apply', 200, {'newPerson': new, 'record': record()})
        self.assertEqual((created['name'], created['company'], created['kosa']['grade']),
                         ('테스트 KOSA-1', '테스트 소속', '고급'))
        self.assertEqual(created['assignments'], [])
        await self.call(owner, 'POST', '/api/kosa/apply', 409, {'newPerson': new, 'record': record()})
        await self.call(owner, 'POST', '/api/kosa/apply', 422, {'record': record()})
        await self.call(owner, 'POST', '/api/kosa/apply', 422,
                        {'personId': created['id'], 'newPerson': new, 'record': record()})

    async def test_bad_records_are_rejected(self):
        await self.start_workspace()
        admin = await self.admin()
        person = await self.call(admin, 'POST', '/api/people', 201, profile('KOSA-1'))
        work = record()['work'][0]
        for broken in (record(name=' '), record(work=[{**work, 'end': '2013-12-31'}]),
                       record(work=[{**work, 'start': '2014-02-30'}]), record(work=[{**work, 'company': ''}]),
                       record(work=[{**work, 'verified': 'yes'}]), record(issuedOn='2024/05/07')):
            await self.call(admin, 'POST', '/api/kosa/apply', 422, {'personId': person['id'], 'record': broken})
        self.assertNotIn('kosa', await self.get_profile(admin, person['id']))


class ProjectRegistration(Workspace):
    def project(self, members, **changes):
        return {'category': 'SI', 'agency': 'NIA', 'project': '테스트 신규 사업', 'start': '2199-03-01', 'end': '2199-08-31',
                'members': members, **changes}

    async def test_members_get_the_project_with_their_own_mm(self):
        await self.start_workspace()
        admin = await self.admin()
        first = await self.call(admin, 'POST', '/api/people', 201, profile('PRJ-1'))
        second = await self.call(admin, 'POST', '/api/people', 201, profile('PRJ-2', OTHER))
        saved = await self.call(admin, 'POST', '/api/projects', 201, self.project(
            [{'personId': first['id'], 'monthlyMM': 0.5}, {'personId': second['id'], 'monthlyMM': 1}]))
        self.assertEqual([person['id'] for person in saved], [first['id'], second['id']])
        self.assertEqual(saved[0]['assignments'], [{
            'category': 'SI', 'agency': 'NIA', 'project': '테스트 신규 사업', 'start': '2199-03-01', 'end': '2199-08-31',
            'monthlyMM': 0.5, 'monthCount': 6, 'overrides': {}}])
        self.assertEqual((await self.get_profile(admin, second['id']))['assignments'][0]['monthlyMM'], 1)
        totals = await self.call(admin, 'GET', '/api/statistics?month=2199-03&category=SI&agency=NIA', 200)
        self.assertEqual(totals, [{'month': '2199-03', 'category': 'SI', 'agency': 'NIA', 'headcount': 2, 'monthlyMM': 1.5}])
        # The same person cannot be put on the same project twice for an overlapping period.
        again = await self.call(admin, 'POST', '/api/projects', 409, self.project(
            [{'personId': first['id'], 'monthlyMM': 0.1}], start='2199-08-01', end='2199-12-31'))
        self.assertIn(first['name'], again['detail'])
        # A 연구과제 of the same agency and name is another project.
        research = await self.call(admin, 'POST', '/api/projects', 201, self.project(
            [{'personId': first['id'], 'monthlyMM': 0.1}], category='연구과제', agency='기타'))
        self.assertEqual([(item['category'], item['agency']) for item in research[0]['assignments']],
                         [('SI', 'NIA'), ('연구과제', '기타')])
        await self.call(admin, 'POST', '/api/projects', 201, self.project(
            [{'personId': first['id'], 'monthlyMM': 0.1}], category='연구과제'))

    async def test_over_capacity_saves_nobody(self):
        await self.start_workspace()
        admin = await self.admin()
        free = await self.call(admin, 'POST', '/api/people', 201, profile('PRJ-FREE'))
        busy = await self.call(admin, 'POST', '/api/people', 201, profile('PRJ-BUSY', OWN, [
            {'category': 'SI', 'agency': '서울시', 'project': '기존 과제', 'start': '2199-01-01', 'end': '2199-12-31',
             'monthlyMM': 0.8, 'monthCount': 12, 'overrides': {}}]))
        problem = await self.call(admin, 'POST', '/api/projects', 422, self.project(
            [{'personId': free['id'], 'monthlyMM': 0.5}, {'personId': busy['id'], 'monthlyMM': 0.3}]))
        self.assertIn(busy['name'], problem['detail'])
        self.assertIn('2199-03', problem['detail'])
        self.assertEqual((await self.get_profile(admin, free['id']))['assignments'], [])
        self.assertEqual(len((await self.get_profile(admin, busy['id']))['assignments']), 1)
        await self.call(admin, 'POST', '/api/projects', 201, self.project(
            [{'personId': free['id'], 'monthlyMM': 0.5}, {'personId': busy['id'], 'monthlyMM': 0.2}]))

    async def test_department_account_registers_only_its_own_people(self):
        await self.start_workspace()
        admin = await self.admin()
        owner, _ = await self.department(admin)
        mine = await self.call(admin, 'POST', '/api/people', 201, profile('PRJ-MINE'))
        theirs = await self.call(admin, 'POST', '/api/people', 201, profile('PRJ-THEIRS', OTHER))
        await self.call(owner, 'POST', '/api/projects', 403, self.project(
            [{'personId': mine['id'], 'monthlyMM': 0.5}, {'personId': theirs['id'], 'monthlyMM': 0.5}]))
        self.assertEqual((await self.get_profile(admin, mine['id']))['assignments'], [])
        saved = await self.call(owner, 'POST', '/api/projects', 201,
                                self.project([{'personId': mine['id'], 'monthlyMM': 0.5}]))
        self.assertEqual(saved[0]['employeeId'], 'PRJ-MINE')

    async def test_invalid_projects_are_rejected(self):
        await self.start_workspace()
        admin = await self.admin()
        person = await self.call(admin, 'POST', '/api/people', 201, profile('PRJ-1'))
        member = {'personId': person['id'], 'monthlyMM': 0.5}
        for broken in (self.project([]), self.project([member, member]), self.project([{**member, 'monthlyMM': 0}]),
                       self.project([{**member, 'monthlyMM': 1.2}]), self.project([member], project='  '),
                       self.project([member], agency='없는 기관'), self.project([member], category='기타'),
                       self.project([member], category='SI', agency='연구과제'), self.project([member], start='2199-09-01'),
                       self.project([{**member, 'personId': '1'}])):
            await self.call(admin, 'POST', '/api/projects', 422, broken)
        await self.call(admin, 'POST', '/api/projects', 404, self.project([{'personId': 987654, 'monthlyMM': 0.5}]))
        self.assertEqual((await self.get_profile(admin, person['id']))['assignments'], [])
