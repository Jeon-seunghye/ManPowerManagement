"""HTTP interface for the personnel dashboard."""
import json
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
import sys
from typing import Any, List, Optional
from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
# Also support `uvicorn main:app --app-dir backend` in addition to `backend.main:app`.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import envfile
envfile.load()   # settings such as the NVIDIA API key, from the .env file beside run.bat
from backend.career_metadata import preserve_career_metadata
from backend import kosa, kosa_ocr
from backend.models import (Agency, Career, Category, MonthlyStatistic, Person, PersonInput, ProjectInput,
                            check_month, employee_key, model_dict, month_index)
from backend.storage import database, init_db, insert_person, json_text, read_person, rebuild_statistics
from backend.allocation import graded, require_capacity, require_department, visible_profile
from backend.authentication import auth_router, current_user, init_auth
from backend.accounts import accounts_router
@asynccontextmanager
async def lifespan(_app):
    init_db()
    init_auth()
    yield
app = FastAPI(lifespan=lifespan)
app.include_router(auth_router)
app.include_router(accounts_router)

@app.middleware('http')
async def privacy_headers(request: Request, call_next):
    if request.method not in ('OPTIONS', 'GET', 'HEAD') and request.headers.get('sec-fetch-site') == 'cross-site':
        return JSONResponse({'detail': '현재 워크스페이스에서 요청해 주세요.'}, status_code=403)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response
@app.exception_handler(RequestValidationError)
async def validation_error(_request, exc):
    # Do not echo submitted personnel data or raw non-finite numbers in error bodies.
    return JSONResponse(status_code=422, content={'detail': [
        {key: error[key] for key in ('loc', 'msg', 'type') if key in error}
        for error in exc.errors()
    ]})
@app.get('/api/health')
def health():
    return {'ok': True}
@app.get('/api/people')
def get_people(user=Depends(current_user)):
    with database() as db:
        return [visible_profile(read_person(row), user) for row in db.execute('SELECT id, profile FROM personnel ORDER BY id')]
def person_profile(person):
    return {key: value for key, value in model_dict(person).items() if key != 'id'}
def handle_duplicate(exc):
    if getattr(exc, 'sqlite_errorname', '') == 'SQLITE_CONSTRAINT_UNIQUE' or 'personnel.employee_key' in str(exc):
        raise HTTPException(status_code=409, detail='이미 등록된 사번입니다.') from None
    raise exc
@app.post('/api/people', response_model=Person, response_model_exclude_none=True, status_code=201)
def create_person(person: PersonInput, user=Depends(current_user)):
    profile = person_profile(person)
    require_department(user, profile['department'])
    require_capacity(profile)
    try:
        with database(write=True) as db:
            person_id = insert_person(db, profile)
            rebuild_statistics(db)
    except sqlite3.IntegrityError as exc:
        handle_duplicate(exc)
    return {**profile, 'id': person_id}
@app.put('/api/people/{person_id}', response_model=Person, response_model_exclude_none=True)
def update_person(person_id: int, person: PersonInput, user=Depends(current_user)):
    if not 1 <= person_id <= 2**53 - 1:
        raise HTTPException(status_code=404, detail='해당 인력을 찾을 수 없습니다.')
    if person.id not in (None, person_id):
        raise HTTPException(status_code=422, detail='주소의 인력 식별자와 입력값이 일치하지 않습니다.')
    profile = person_profile(person)
    require_department(user, profile['department'])
    fields = person.model_fields_set if hasattr(person, 'model_fields_set') else person.__fields_set__
    try:
        with database(write=True) as db:
            row = db.execute('SELECT id, profile FROM personnel WHERE id = ?', (person_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail='해당 인력을 찾을 수 없습니다.')
            previous = read_person(row)
            require_department(user, previous['department'])
            for key in ('certificateStatus', 'isSample'):
                profile[key] = previous[key]
            if previous.get('kosa'):
                profile['kosa'] = previous['kosa']   # only a certificate can change this
            for key in ('assignments', 'careers'):
                if key not in fields:
                    profile[key] = previous[key]
            require_capacity(profile)
            if 'careers' in fields:
                preserve_career_metadata(previous['careers'], profile['careers'])
            db.execute(
                'UPDATE personnel SET employee_key = ?, profile = ? WHERE id = ?',
                (employee_key(profile['employeeId']), json_text(profile), person_id),
            )
            if profile['assignments'] != previous['assignments']:
                rebuild_statistics(db)
    except sqlite3.IntegrityError as exc:
        handle_duplicate(exc)
    return graded({**profile, 'id': person_id})


@app.post('/api/projects', status_code=201)
def create_project(project: ProjectInput, user=Depends(current_user)):
    """Register a project: every listed person gets the project as a new assignment, or nobody does."""
    months = month_index(project.end) - month_index(project.start) + 1
    saved = []
    with database(write=True) as db:
        for member in project.members:
            row = db.execute('SELECT id, profile FROM personnel WHERE id = ?', (member.personId,)).fetchone()
            if row is None:
                raise HTTPException(404, '선택한 인력을 찾을 수 없습니다. 목록을 새로 고친 뒤 다시 선택해 주세요.')
            profile = read_person(row)
            person_id = profile.pop('id')
            require_department(user, profile['department'])
            name = profile['name']
            if any(item['category'] == project.category and item['agency'] == project.agency
                   and item['project'] == project.project
                   and item['start'] <= project.end and item['end'] >= project.start
                   for item in profile['assignments']):
                raise HTTPException(409, f'{name} 님은 같은 기간에 이미 이 사업에 투입되어 있습니다.')
            profile['assignments'] = profile['assignments'] + [{
                'category': project.category, 'agency': project.agency, 'project': project.project,
                'start': project.start, 'end': project.end,
                'monthlyMM': member.monthlyMM, 'monthCount': months, 'overrides': {}}]
            try:
                require_capacity(profile)
            except HTTPException as exc:
                raise HTTPException(exc.status_code, f'{name} 님: {exc.detail}') from None
            db.execute('UPDATE personnel SET profile = ? WHERE id = ?', (json_text(profile), person_id))
            saved.append({**profile, 'id': person_id})
        rebuild_statistics(db)
    return [visible_profile(profile, user) for profile in saved]


async def read_upload(request, limit):
    declared = request.headers.get('content-length', '')
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, 'PDF 파일은 20MB 이하만 인식할 수 있습니다.')
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, 'PDF 파일은 20MB 이하만 인식할 수 있습니다.')
        chunks.append(chunk)
    return b''.join(chunks)


def recognise_certificate(data):
    return kosa.parse_pages(kosa_ocr.read_pdf(data))


@app.get('/api/kosa/engine')
def kosa_engine(user=Depends(current_user)):
    """What reads the pages: the screen says so before a certificate is sent anywhere."""
    return kosa_ocr.engine_info()


@app.post('/api/kosa/recognize')
async def recognize_kosa(request: Request, user=Depends(current_user)):
    """Read a scanned KOSA career certificate. Nothing is saved; the result is for review."""
    data = await read_upload(request, kosa_ocr.MAX_BYTES)
    if not data:
        raise HTTPException(422, 'PDF 파일을 선택해 주세요.')
    try:
        result = await run_in_threadpool(recognise_certificate, data)
    except (kosa_ocr.RecognitionError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None
    result['record'] = kosa.with_summary(result['record'])
    result['grades'] = [{'grade': name, 'months': months} for name, months in kosa.GRADES]
    result['lowConfidence'] = kosa.LOW_CONFIDENCE
    result['engine'] = kosa_ocr.engine_info()
    return result


@app.post('/api/kosa/summary')
def summarize_kosa(periods: Any = Body(...), user=Depends(current_user)):
    """Career months and grade for the periods on the review screen, before anything is saved."""
    if not isinstance(periods, dict):
        raise HTTPException(422, '근무경력과 기술경력을 JSON 객체로 입력해 주세요.')
    rows = {key: [row for row in (periods.get(key) or [])[:300] if isinstance(row, dict)]
            if isinstance(periods.get(key), list) else [] for key in ('work', 'tech')}
    summary = kosa.with_summary(rows)
    return {key: summary[key] for key in ('workMonths', 'techMonths', 'careerMonths', 'grade')}


@app.post('/api/kosa/apply', response_model=Person, response_model_exclude_none=True)
def apply_kosa(request: kosa.KosaApply, user=Depends(current_user)):
    """Save a reviewed certificate onto one person; careers typed in by hand are kept."""
    record = model_dict(request.record)
    recognized_at = datetime.now().astimezone().isoformat(timespec='seconds')
    engine = kosa_ocr.engine_info()['engine']
    try:
        for career in kosa.careers_from(record):
            Career(**career)
    except ValueError:
        raise HTTPException(422, '근무경력의 회사명과 기간을 다시 확인해 주세요.') from None
    try:
        with database(write=True) as db:
            if request.personId is None:
                new = request.newPerson
                require_department(user, new.department)
                profile = kosa.merge_into({
                    'employeeId': new.employeeId, 'name': record['name'],
                    'company': new.company or record['company'] or '소속 미기재',
                    'department': new.department, 'position': new.position,
                    'certificateStatus': '업로드 대기', 'careers': [], 'assignments': [], 'isSample': False,
                }, record, recognized_at, engine)
                person_id = insert_person(db, profile)
            else:
                row = db.execute('SELECT id, profile FROM personnel WHERE id = ?', (request.personId,)).fetchone()
                if row is None:
                    raise HTTPException(404, '해당 인력을 찾을 수 없습니다.')
                profile = read_person(row)
                person_id = profile.pop('id')
                require_department(user, profile['department'])
                if kosa.squash(profile['name']) != kosa.squash(record['name']) and not request.confirmNameMismatch:
                    raise HTTPException(409, '증명서의 성명과 선택한 인력의 이름이 다릅니다. '
                                             '다른 사람의 증명서가 아닌지 확인해 주세요.')
                profile = kosa.merge_into(profile, record, recognized_at, engine)
                db.execute('UPDATE personnel SET profile = ? WHERE id = ?', (json_text(profile), person_id))
    except sqlite3.IntegrityError as exc:
        handle_duplicate(exc)
    return graded({**profile, 'id': person_id})
@app.get('/api/filters')
def get_filters(user=Depends(current_user)):
    with database() as db:
        row = db.execute('SELECT value FROM app_settings WHERE name = ?', (f"filters:{user['id']}",)).fetchone()
        if row is None and user['role'] == 'admin':
            row = db.execute('SELECT value FROM app_settings WHERE name = ?', ('filters',)).fetchone()
        return json.loads(row['value']) if row else {}
@app.put('/api/filters')
def put_filters(filters: Any = Body(...), user=Depends(current_user)):
    if not isinstance(filters, dict):
        raise HTTPException(status_code=422, detail='필터는 JSON 객체로 입력해 주세요.')
    try:
        value = json_text(filters)
    except (TypeError, ValueError, RecursionError):
        raise HTTPException(status_code=422, detail='필터에 올바른 JSON 값을 입력해 주세요.') from None
    with database(write=True) as db:
        db.execute(
            'INSERT INTO app_settings (name, value) VALUES (?, ?) '
            'ON CONFLICT(name) DO UPDATE SET value = excluded.value',
            (f"filters:{user['id']}", value),
        )
    return filters
@app.get('/api/statistics', response_model=List[MonthlyStatistic])
def get_statistics(month: Optional[str] = None, category: Optional[Category] = None,
                   agency: Optional[Agency] = None, user=Depends(current_user)):
    """Return saved totals; optionally restrict them to an ISO month, a 분야 and/or a 기관."""
    if month is not None:
        try:
            check_month(month)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
    sql = '''SELECT month, category, agency, headcount, monthly_mm AS monthlyMM
             FROM monthly_statistics WHERE 1 = 1'''
    parameters = []
    if month is not None:
        sql += ' AND month = ?'
        parameters.append(month)
    if category is not None:
        sql += ' AND category = ?'
        parameters.append(category)
    if agency is not None:
        sql += ' AND agency = ?'
        parameters.append(agency)
    sql += (" ORDER BY month, CASE category WHEN 'SI' THEN 0 ELSE 1 END,"
            " CASE agency WHEN '서울시' THEN 0 WHEN 'NIA' THEN 1 ELSE 2 END")
    with database() as db:
        return [dict(row) for row in db.execute(sql, parameters)]
