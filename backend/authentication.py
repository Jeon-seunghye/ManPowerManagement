"""Session authentication, password hashing, and login throttling."""
import hashlib
import hmac
import re
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from .storage import database
SESSION_COOKIE = 'wb_session'
SESSION_DAYS = 14
THROTTLE_WINDOW_SECONDS = 60
THROTTLE_MAX_ATTEMPTS = 10
BOOTSTRAP_PATH = '/workspace/data/.bootstrap-admin'
ADMIN_PASSWORD_ENV = 'WORKBASE_ADMIN_PASSWORD'
auth_router = APIRouter()
# ---------------------------------------------------------------------------
# Password utilities
# ---------------------------------------------------------------------------
def _hash_password(password: str, salt: Optional[str] = None) -> str:
    if salt is None:
        salt = secrets.token_hex(32)
    dk = hashlib.pbkdf2_hmac(
        'sha256', password.encode('utf-8'), salt.encode('utf-8'), 260000
    )
    return f'pbkdf2:sha256:260000:{salt}:{dk.hex()}'
def _verify_password(password: str, stored: str) -> bool:
    try:
        _, algo, iterations_str, salt, dk_hex = stored.split(':', 4)
        dk = hashlib.pbkdf2_hmac(
            algo, password.encode('utf-8'), salt.encode('utf-8'), int(iterations_str)
        )
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False
# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------
def _now_utc() -> datetime:
    return datetime.now(timezone.utc)
def _now_iso() -> str:
    return _now_utc().isoformat()
def _session_expiry() -> str:
    return (_now_utc() + timedelta(days=SESSION_DAYS)).isoformat()
def _token_key(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()
def _cookie_path(request):
    # Scope a preview installation's cookie to that workspace, not sibling apps.
    ref = request.headers.get('referer', '')
    try:
        match = re.match(r'^(/v2/preview/[A-Za-z0-9_-]+)/', urlsplit(ref).path)
    except ValueError:
        match = None
    return (match.group(1) if match else '') + '/api'
# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------
def _user_dict(row) -> dict:
    return {
        'id': row['id'],
        'username': row['username'],
        'role': row['role'],
        'department': row['department'],
        'active': bool(row['active']),
    }
# ---------------------------------------------------------------------------
# Bootstrap / schema init
# ---------------------------------------------------------------------------
def init_auth():
    """Create auth tables and bootstrap the first admin account."""
    bootstrap_path = os.environ.get('BOOTSTRAP_ADMIN_PATH', BOOTSTRAP_PATH)
    with database(write=True) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            role TEXT NOT NULL CHECK(role IN ('admin', 'department')),
            department TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )''')
        db.execute('''CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at TEXT NOT NULL
        )''')
        db.execute('''CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            attempt_at TEXT NOT NULL,
            success INTEGER NOT NULL DEFAULT 0
        )''')
        # Bootstrap: create the first admin only when no admin exists.
        admin_row = db.execute(
            "SELECT id FROM users WHERE role = 'admin' LIMIT 1"
        ).fetchone()
        if admin_row is not None:
            return
        password = os.environ.get(ADMIN_PASSWORD_ENV, '').strip()
        write_file = not password
        if not password:
            password = secrets.token_urlsafe(20)
        db.execute(
            'INSERT OR IGNORE INTO users '
            '(username, role, department, active, password_hash, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            ('admin', 'admin', '', 1, _hash_password(password), _now_iso()),
        )
        if write_file:
            data_dir = os.path.dirname(os.path.abspath(bootstrap_path))
            os.makedirs(data_dir, exist_ok=True)
            fd = os.open(
                bootstrap_path,
                os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                0o600,
            )
            try:
                os.write(fd, f'admin\n{password}\n'.encode('utf-8'))
            finally:
                os.close(fd)
# ---------------------------------------------------------------------------
# Session resolution
# ---------------------------------------------------------------------------
def _get_session_user(token: str) -> Optional[dict]:
    if not token:
        return None
    now = _now_iso()
    with database() as db:
        row = db.execute(
            '''SELECT u.id, u.username, u.role, u.department, u.active
               FROM sessions s
               JOIN users u ON u.id = s.user_id
               WHERE s.token = ? AND s.expires_at > ? AND u.active = 1''',
            (_token_key(token), now),
        ).fetchone()
    return _user_dict(row) if row else None
def current_user(request: Request) -> dict:
    """FastAPI dependency — returns the authenticated user dict or raises 401."""
    token = request.cookies.get(SESSION_COOKIE, '')
    user = _get_session_user(token)
    if user is None:
        raise HTTPException(status_code=401, detail='로그인이 필요합니다.')
    return user
def admin_user(user: dict = Depends(current_user)) -> dict:
    """FastAPI dependency — requires admin role."""
    if user['role'] != 'admin':
        raise HTTPException(status_code=403, detail='관리자 권한이 필요합니다.')
    return user
# ---------------------------------------------------------------------------
# Throttling
# ---------------------------------------------------------------------------
def _check_throttle(db, username: str) -> None:
    cutoff = (_now_utc() - timedelta(seconds=THROTTLE_WINDOW_SECONDS)).isoformat()
    count = db.execute(
        'SELECT COUNT(*) FROM login_attempts '
        'WHERE username = ? AND attempt_at > ? AND success = 0',
        (username.casefold(), cutoff),
    ).fetchone()[0]
    if count >= THROTTLE_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail='로그인 시도가 너무 많습니다. 잠시 후 다시 시도해 주세요.',
        )
def _record_attempt(db, username: str, success: bool) -> None:
    db.execute(
        'INSERT INTO login_attempts (username, attempt_at, success) VALUES (?, ?, ?)',
        (username.casefold(), _now_iso(), 1 if success else 0),
    )
    cutoff = (_now_utc() - timedelta(hours=2)).isoformat()
    db.execute('DELETE FROM login_attempts WHERE attempt_at < ?', (cutoff,))
# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------
class LoginBody(BaseModel):
    username: str
    password: str
class PasswordBody(BaseModel):
    currentPassword: str
    newPassword: str
# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@auth_router.get('/api/auth/me')
def me(user: dict = Depends(current_user)):
    return user

@auth_router.get('/api/auth/session')
def initial_session(request: Request):
    """Anonymous visitors receive no account or workspace data."""
    return {'user': _get_session_user(request.cookies.get(SESSION_COOKIE, ''))}
@auth_router.post('/api/auth/login')
def login(body: LoginBody, request: Request, response: Response):
    username = body.username.strip()
    if not username or len(username) > 64 or not body.password or len(body.password) > 256:
        raise HTTPException(status_code=401, detail='아이디 또는 비밀번호가 올바르지 않습니다.')
    with database(write=True) as db:
        _check_throttle(db, username)
        row = db.execute(
            'SELECT id, username, role, department, active, password_hash '
            'FROM users WHERE username = ? COLLATE NOCASE',
            (username,),
        ).fetchone()
        if row is None or not row['active'] or not _verify_password(body.password, row['password_hash']):
            _record_attempt(db, username, False)
            db.commit()  # Keep the failed attempt when the context exits via HTTPException.
            raise HTTPException(status_code=401, detail='아이디 또는 비밀번호가 올바르지 않습니다.')
        _record_attempt(db, username, True)
        token = secrets.token_urlsafe(32)
        expires_at = _session_expiry()
        db.execute('DELETE FROM sessions WHERE expires_at <= ?', (_now_iso(),))
        db.execute(
            'INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)',
            (_token_key(token), row['id'], expires_at),
        )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite='lax',
        max_age=SESSION_DAYS * 86400,
        secure=request.url.scheme == 'https' or request.headers.get('x-forwarded-proto', '').split(',')[0].strip() == 'https',
        path=_cookie_path(request),
    )
    return _user_dict(row)
@auth_router.post('/api/auth/logout')
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE, '')
    if token:
        with database(write=True) as db:
            db.execute('DELETE FROM sessions WHERE token = ?', (_token_key(token),))
    response.delete_cookie(key=SESSION_COOKIE, path=_cookie_path(request), samesite='lax')
    return {'ok': True}
@auth_router.post('/api/auth/password')
def change_password(
    body: PasswordBody,
    request: Request,
    response: Response,
    user: dict = Depends(admin_user),
):
    """Only the administrator may change their own password; require a fresh login."""
    if not body.currentPassword or len(body.newPassword) < 10:
        raise HTTPException(
            status_code=422,
            detail='현재 비밀번호와 10자 이상의 새 비밀번호를 입력해 주세요.',
        )
    if len(body.newPassword) > 256:
        raise HTTPException(status_code=422, detail='비밀번호는 256자 이하여야 합니다.')
    if body.newPassword == body.currentPassword:
        raise HTTPException(
            status_code=422, detail='현재 비밀번호와 다른 새 비밀번호를 입력해 주세요.'
        )
    with database(write=True) as db:
        row = db.execute(
            'SELECT password_hash FROM users WHERE id = ?', (user['id'],)
        ).fetchone()
        if row is None or not _verify_password(body.currentPassword, row['password_hash']):
            raise HTTPException(status_code=401, detail='현재 비밀번호가 올바르지 않습니다.')
        db.execute(
            'UPDATE users SET password_hash = ? WHERE id = ?',
            (_hash_password(body.newPassword), user['id']),
        )
        db.execute('DELETE FROM sessions WHERE user_id = ?', (user['id'],))
    response.delete_cookie(key=SESSION_COOKIE, path=_cookie_path(request), samesite='lax')
    return {'ok': True}
