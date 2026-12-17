"""Fictional dashboard examples; dates are relative to first installation."""
from calendar import monthrange
from datetime import date, timedelta
from random import Random

from .models import as_month, month_index


NAMES = (
    '김민준', '이서연', '박지훈', '최유진', '정도윤', '강수빈',
    '조현우', '윤지우', '장서준', '임하은', '한지민', '오예린',
    '서건우', '신채원', '권태윤', '황지안', '안유나', '송도현',
    '전민서', '홍은우', '문하린', '배수현', '백시우', '남윤서',
)
COMPANIES = ('디지털혁신연구소', '한빛데이터랩', '미래전략연구원')
DEPARTMENTS = ('IT전략팀', '데이터분석팀', '연구개발팀', '서비스기획팀', '사업관리팀', '플랫폼개발팀')
POSITIONS = ('책임연구원', '선임연구원', '연구원', '프로젝트 매니저', '수석연구원')
CAREER_ROLES = ('데이터 모델링', '공공 서비스 기획', '플랫폼 운영', '기술 정책 연구', '사업 관리', '소프트웨어 개발')
PROJECTS = (
    ('스마트시티 데이터 통합', '디지털행정 개선', '공공데이터 서비스 고도화', '시민 서비스 이용 분석'),
    ('공공데이터 품질관리', 'AI 학습데이터 구축', '디지털 공공서비스 개선', '데이터 활용 실증'),
    ('공공 AI 활용 연구', '데이터 표준화 연구', '지역 디지털 전환 연구', '데이터 거버넌스 연구'),
)
GROUPS = (('SI', '서울시'), ('SI', 'NIA'), ('연구과제', ''))   # 분야 and 기관 of the three groups of examples
RESEARCH_AGENCIES = ('기타', 'NIA', '서울시')                 # a 연구과제 can be for any agency
AGENCY_ORDER = (
    0, 1, 2, 0, 0, 1, 2, 0, 1, 0, 0, 2,
    0, 1, 0, 2, 1, 0, 1, 0, 2, 0, 1, 0,
)
START_LAGS = (
    (5, 5, 5, 4, 4, 3, 3, 2, 1, 1, 0, 0),
    (5, 5, 4, 3, 2, 1, 0),
    (5, 3, 2, 1, 0),
)


def month_date(index, day):
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day, monthrange(year, month)[1]))


def assignment(group, ordinal, project, start, end, mm, overrides=None):
    start, end = start.isoformat(), end.isoformat()
    category, agency = GROUPS[group]
    return {
        'category': category, 'agency': agency or RESEARCH_AGENCIES[ordinal % len(RESEARCH_AGENCIES)],
        'project': project, 'start': start, 'end': end,
        'monthCount': month_index(end) - month_index(start) + 1,
        'monthlyMM': mm, 'overrides': overrides or {},
    }


def career(workplace, role, start, end=None):
    return {
        'workplace': workplace, 'role': role, 'start': start.isoformat(),
        'end': end.isoformat() if end else '', 'ongoing': end is None,
        'source': '직접 입력', 'verified': False,
    }


def sample_people(today=None):
    today = today or date.today()
    current = month_index(today.isoformat())
    rng = Random(1827)
    indexes = [0, 0, 0]
    for index, (name, agency) in enumerate(zip(NAMES, AGENCY_ORDER)):
        ordinal = indexes[agency]
        indexes[agency] += 1
        lag = START_LAGS[agency][ordinal]
        start = min(today, month_date(current - lag, rng.randint(1, 25)))
        remaining = (5, 12, 23)[index] if index < 3 else rng.randint(40, 167)
        end = today + timedelta(days=remaining)
        mm = rng.choice(((0.65, 0.75, 0.85, 1.0), (0.45, 0.55, 0.7, 0.85),
                         (0.25, 0.35, 0.45, 0.55))[agency])
        overrides = {}
        if lag > 0 and index % 4 == 0:
            overrides[as_month(current - lag)] = round(mm * 0.6, 2)
        if lag > 2 and index % 5 == 1:
            overrides[as_month(current - 2)] = round(mm * 0.7, 2)
        active = assignment(agency, ordinal, PROJECTS[agency][ordinal % 4], start, end, mm, overrides)

        # Historical rows contribute to different months and can be for another agency.
        hist_agency = (agency + (index % 3 == 1)) % len(GROUPS)
        hist_end_month = current - max(2 + index % 4, lag + 1)
        hist_start_month = hist_end_month - (1 + index % 3)
        historical = assignment(
            hist_agency, ordinal, PROJECTS[hist_agency][(ordinal + 2) % 4] + ' 사전과제',
            month_date(hist_start_month, rng.randint(2, 16)),
            month_date(hist_end_month, rng.randint(14, 26)),
            rng.choice((0.15, 0.2, 0.25, 0.35, 0.4)),
        )

        company = COMPANIES[(index // 3 + index % 3) % len(COMPANIES)]
        department = DEPARTMENTS[index if index < 3 else (index * 5 + 1) % len(DEPARTMENTS)]
        position = POSITIONS[index if index < 3 else (index * 3 + 1) % len(POSITIONS)]
        joined = month_date(current - (15 + index * 13 % 82), rng.randint(1, 28))
        careers = []
        if index % 6 != 5:
            past_start = month_date(month_index(joined.isoformat()) - (15 + index * 7 % 41), 9)
            past_end = joined + timedelta(days=11) if index % 4 == 0 else joined - timedelta(days=1 + index % 18)
            careers.append(career(COMPANIES[(index + 1) % len(COMPANIES)], CAREER_ROLES[index % 6], past_start, past_end))
            if index % 5 in (0, 2):
                first_start = month_date(month_index(past_start.isoformat()) - (10 + index % 18), 6)
                careers.insert(0, career('모의 융합기술센터', CAREER_ROLES[(index + 3) % 6], first_start, past_start - timedelta(days=5)))
        careers.append(career(company, position, joined))

        yield {
            'employeeId': f'DEMO-{index + 1:03d}', 'name': name, 'company': company,
            'department': department, 'position': position,
            'certificateStatus': '업로드 대기', 'isSample': True,
            'careers': careers, 'assignments': [active, historical],
        }
