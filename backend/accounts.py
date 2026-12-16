"""Account management endpoints (admin only except /api/departments)."""
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .authentication import (
    _hash_password,
    _now_iso,
    _user_dict,
    admin_user,
    current_user,
)
from .storage import database

accounts_router = APIRouter()

# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------

class CreateAccountBody(BaseModel):
    username: str
    password: str
    department: str


class PatchAccountBody(BaseModel):
    active: Optional[bool] = None
    password: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _validate_username(username: str) -> str:
    username = username.strip()
    if not username or len(username) < 2 or len(username) > 64:
        raise HTTPException(
            status_code=422,
            detail='아이디는 2자 이상 64자 이하여야 합니다.',
        )
    return username


def _validate_password(password: str) -> str:
    if not password or len(password) < 10:
        raise HTTPException(
            status_code=422,
            detail='비밀번호는 10자 이상이어야 합니다.',
        )
    if len(password) > 256:
        raise HTTPException(status_code=422, detail='비밀번호는 256자 이하여야 합니다.')
    return password


def _validate_department(department: str) -> str:
    department = department.strip()
    if not department or len(department) > 100:
        raise HTTPException(
            status_code=422,
            detail='부서명을 1자 이상 100자 이하로 입력해 주세요.',
        )
    return department


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@accounts_router.get('/api/accounts')
def list_accounts(_admin: dict = Depends(admin_user)):
    """Return all users (without password hashes)."""
    with database() as db:
        rows = db.execute(
            "SELECT id, username, role, department, active FROM users ORDER BY id"
        ).fetchall()
    return [_user_dict(row) for row in rows]


@accounts_router.post('/api/accounts', status_code=201)
def create_account(body: CreateAccountBody, _admin: dict = Depends(admin_user)):
    """Create a department account. Admin may also create a new department name."""
    username = _validate_username(body.username)
    password = _validate_password(body.password)
    department = _validate_department(body.department)

    with database(write=True) as db:
        existing = db.execute(
            'SELECT id FROM users WHERE username = ? COLLATE NOCASE', (username,)
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail='이미 사용 중인 아이디입니다.',
            )
        row_id = db.execute(
            'INSERT INTO users '
            '(username, role, department, active, password_hash, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (username, 'department', department, 1, _hash_password(password), _now_iso()),
        ).lastrowid

    with database() as db:
        row = db.execute(
            'SELECT id, username, role, department, active FROM users WHERE id = ?',
            (row_id,),
        ).fetchone()
    return _user_dict(row)


@accounts_router.patch('/api/accounts/{account_id}')
def patch_account(
    account_id: int,
    body: PatchAccountBody,
    _admin: dict = Depends(admin_user),
):
    """Activate/deactivate a department account or reset its password.

    Admin account passwords are only changed through the self-service
    /api/auth/password endpoint, so admin accounts are excluded here.
    """
    if body.active is None and body.password is None:
        raise HTTPException(
            status_code=422,
            detail='변경할 항목(active 또는 password)을 하나 이상 입력해 주세요.',
        )

    with database(write=True) as db:
        row = db.execute(
            'SELECT id, username, role, department, active FROM users WHERE id = ?',
            (account_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail='해당 계정을 찾을 수 없습니다.')
        if row['role'] == 'admin':
            raise HTTPException(
                status_code=403,
                detail='관리자 계정은 이 경로에서 수정할 수 없습니다.',
            )

        if body.password is not None:
            pw = _validate_password(body.password)
            db.execute(
                'UPDATE users SET password_hash = ? WHERE id = ?',
                (_hash_password(pw), account_id),
            )
            # Invalidate all sessions for this user so the new password
            # takes effect immediately.
            db.execute('DELETE FROM sessions WHERE user_id = ?', (account_id,))

        if body.active is not None:
            db.execute(
                'UPDATE users SET active = ? WHERE id = ?',
                (1 if body.active else 0, account_id),
            )
            if not body.active:
                # Force logout of deactivated accounts.
                db.execute('DELETE FROM sessions WHERE user_id = ?', (account_id,))

        updated = db.execute(
            'SELECT id, username, role, department, active FROM users WHERE id = ?',
            (account_id,),
        ).fetchone()

    return _user_dict(updated)


@accounts_router.get('/api/departments')
def list_departments(_user: dict = Depends(current_user)):
    """Return a sorted, deduplicated list of department names from both
    the personnel table and the users table."""
    departments: set[str] = set()

    with database() as db:
        # Department names from personnel profiles.
        for row in db.execute('SELECT profile FROM personnel'):
            try:
                profile = json.loads(row['profile'])
                dept = (profile.get('department') or '').strip()
                if dept:
                    departments.add(dept)
            except Exception:
                pass

        # Department names from department-role accounts.
        for row in db.execute(
            "SELECT department FROM users WHERE role = 'department' AND department != ''"
        ):
            dept = (row['department'] or '').strip()
            if dept:
                departments.add(dept)

    return sorted(departments, key=lambda d: d.casefold())
