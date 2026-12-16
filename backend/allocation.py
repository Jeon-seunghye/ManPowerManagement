"""Person-month limits apply across all agencies, never across different people."""
from collections import defaultdict
from decimal import Decimal, localcontext
from fastapi import HTTPException
from .kosa import with_summary
from .models import as_month, month_index


def overallocated_months(assignments):
    totals = defaultdict(Decimal)
    # A float JSON value can use a very small exponent; never round away an excess.
    with localcontext() as ctx:
        ctx.prec = 360
        for item in assignments:
            overrides = item.get('overrides') or {}
            base = Decimal(str(item['monthlyMM']))
            for index in range(month_index(item['start']), month_index(item['end']) + 1):
                key = as_month(index)
                totals[key] += Decimal(str(overrides[key])) if key in overrides else base
        return {k: (v - 1) * 100 for k, v in sorted(totals.items()) if v > 1}


def require_capacity(profile):
    excess = overallocated_months(profile['assignments'])
    if excess:
        month, amount = next(iter(excess.items()))
        amount_text = format(amount, 'f')
        if '.' in amount_text:
            amount_text = amount_text.rstrip('0').rstrip('.')
        raise HTTPException(422, f'{month}의 전체 투입률이 100%를 {amount_text}%p 초과합니다. '
                                  f'초과 월 {len(excess)}건의 배정을 조정해 주세요.')


def require_department(user, department):
    if user['role'] != 'admin' and user['department'] != department:
        raise HTTPException(403, '소속 부서의 인력만 등록하거나 수정할 수 있습니다.')


def visible_profile(profile, user):
    if user['role'] != 'admin' and user['department'] != profile['department']:
        return {k: profile[k] for k in ('id', 'name', 'department', 'assignments')}
    return {**graded(profile), 'hasOverAllocation': bool(overallocated_months(profile['assignments']))}


def graded(profile):
    """The profile with its certificate's career months and grade worked out for display."""
    if not profile.get('kosa'):
        return profile
    return {**profile, 'kosa': with_summary(profile['kosa'])}
