from datetime import date
import math
import re
import unicodedata
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, StrictBool, StrictStr, root_validator, validator

Category = Literal['SI', '연구과제']         # 분야
CATEGORIES = ('SI', '연구과제')
Agency = Literal['서울시', 'NIA', '기타']     # 기관
AGENCIES = ('서울시', 'NIA', '기타')
DATE_PATTERN = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
MONTH_PATTERN = re.compile(r'[0-9]{4}-[0-9]{2}')


def clean_text(value):
    value = value.strip()
    if not value or len(value) > 200:
        raise ValueError('공백이 아닌 200자 이하의 값을 입력해 주세요.')
    return value


def employee_key(value):
    return unicodedata.normalize('NFKC', value).casefold()


def check_date(value):
    if not DATE_PATTERN.fullmatch(value):
        raise ValueError('날짜를 YYYY-MM-DD 형식으로 입력해 주세요.')
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError('유효한 날짜를 입력해 주세요.') from None
    return value


def check_month(value):
    if not isinstance(value, str) or not MONTH_PATTERN.fullmatch(value):
        raise ValueError('월을 YYYY-MM 형식으로 입력해 주세요.')
    check_date(value + '-01')
    return value


def checked_mm(value):
    if (type(value) not in (int, float) or not 0 <= value <= 1
            or not math.isfinite(value)):
        raise ValueError('월별 M/M은 0 이상 1 이하의 숫자여야 합니다.')
    return value


def split_category(assignment):
    """An assignment in the form used before 분야 and 기관 became two values.

    '연구과제' used to be one of the agencies. Such a record becomes a 연구과제 of the agency
    '기타', because it never said which agency it was for; every other one was an SI project.
    """
    if not isinstance(assignment, dict) or 'category' in assignment:
        return assignment
    research = assignment.get('agency') == '연구과제'
    return {'category': '연구과제' if research else 'SI', **assignment, **({'agency': '기타'} if research else {})}


def month_index(iso_date):
    return int(iso_date[:4]) * 12 + int(iso_date[5:7]) - 1


def as_month(index):
    year, month = divmod(index, 12)
    return f'{year:04d}-{month + 1:02d}'


class Career(BaseModel):
    workplace: StrictStr
    role: StrictStr
    start: StrictStr
    end: StrictStr = ''
    ongoing: StrictBool = False
    source: StrictStr = '직접 입력'
    verified: StrictBool = False

    _text = validator('workplace', 'role', 'source', allow_reuse=True)(clean_text)
    _start = validator('start', allow_reuse=True)(check_date)

    @validator('end')
    def validate_end(cls, value):
        return check_date(value) if value else value

    @root_validator(skip_on_failure=True)
    def validate_period(cls, values):
        start, end = values['start'], values['end']
        if not end and not values['ongoing']:
            raise ValueError('종료된 경력에는 종료일을 입력해 주세요.')
        if end and start > end:
            raise ValueError('경력 종료일은 시작일보다 빠를 수 없습니다.')
        if values['ongoing'] and start > date.today().isoformat():
            raise ValueError('재직 중인 경력의 시작일은 오늘 이후일 수 없습니다.')
        return values


class Assignment(BaseModel):
    category: Category
    agency: Agency
    project: StrictStr
    start: StrictStr
    end: StrictStr
    monthlyMM: float
    monthCount: int
    overrides: Dict[str, float] = Field(default_factory=dict)

    @root_validator(pre=True)
    def accept_old_form(cls, values):
        return split_category(values)

    _project = validator('project', allow_reuse=True)(clean_text)
    _dates = validator('start', 'end', allow_reuse=True)(check_date)
    _mm = validator('monthlyMM', pre=True, allow_reuse=True)(checked_mm)

    @validator('monthCount', pre=True)
    def validate_count(cls, value):
        if type(value) not in (int, float) or not 1 <= value <= 1200 or value % 1:
            raise ValueError('월수는 1 이상 1200 이하의 정수여야 합니다.')
        return value

    @validator('overrides', pre=True)
    def validate_overrides(cls, value):
        if not isinstance(value, dict):
            raise ValueError('월별 조정값은 월과 M/M 값을 짝지어 입력해 주세요.')
        return {check_month(month): checked_mm(mm) for month, mm in value.items()}

    @root_validator(skip_on_failure=True)
    def validate_period(cls, values):
        start, end = values['start'], values['end']
        if start > end:
            raise ValueError('투입 종료일은 시작일보다 빠를 수 없습니다.')
        if month_index(end) - month_index(start) + 1 > 1200:
            raise ValueError('투입 기간은 최대 1200개월입니다.')
        if any(not start[:7] <= month <= end[:7] for month in values['overrides']):
            raise ValueError('월별 조정값은 투입 기간에 포함된 월에만 입력할 수 있습니다.')
        return values


class PersonInput(BaseModel):
    id: Optional[int] = None
    employeeId: StrictStr
    name: StrictStr
    company: StrictStr
    department: StrictStr
    position: StrictStr
    certificateStatus: StrictStr = '업로드 대기'
    careers: List[Career] = Field(default_factory=list)
    assignments: List[Assignment] = Field(default_factory=list)
    isSample: StrictBool = False

    _text = validator('employeeId', 'name', 'company', 'department', 'position',
                      'certificateStatus', allow_reuse=True)(clean_text)

    @validator('id', pre=True)
    def validate_id(cls, value):
        # 0 is the draft ID used for a new record. The server assigns the stored ID.
        if value is not None and (type(value) is not int or not 0 <= value <= 2**53 - 1):
            raise ValueError('올바른 인력 식별자를 입력해 주세요.')
        return value


class Person(PersonInput):
    id: int
    kosa: Optional[Dict[str, Any]] = None   # set only by applying a recognised certificate


class ProjectMember(BaseModel):
    personId: int
    monthlyMM: float

    @validator('personId', pre=True)
    def validate_person(cls, value):
        if type(value) is not int or not 1 <= value <= 2**53 - 1:
            raise ValueError('올바른 인력 식별자를 입력해 주세요.')
        return value

    @validator('monthlyMM', pre=True)
    def validate_mm(cls, value):
        if checked_mm(value) <= 0:
            raise ValueError('투입 인력의 월별 M/M은 0보다 커야 합니다.')
        return value


class ProjectInput(BaseModel):
    """A project and the people put on it; saved as one assignment per person."""
    category: Category
    agency: Agency
    project: StrictStr
    start: StrictStr
    end: StrictStr
    members: List[ProjectMember]

    @root_validator(pre=True)
    def accept_old_form(cls, values):
        return split_category(values)

    _project = validator('project', allow_reuse=True)(clean_text)
    _dates = validator('start', 'end', allow_reuse=True)(check_date)

    @validator('members')
    def validate_members(cls, value):
        if not 1 <= len(value) <= 200:
            raise ValueError('투입 인력을 1명 이상 200명 이하로 입력해 주세요.')
        if len({member.personId for member in value}) != len(value):
            raise ValueError('같은 인력이 두 번 입력되었습니다.')
        return value

    @root_validator(skip_on_failure=True)
    def validate_period(cls, values):
        start, end = values['start'], values['end']
        if start > end:
            raise ValueError('사업 종료일은 시작일보다 빠를 수 없습니다.')
        if month_index(end) - month_index(start) + 1 > 1200:
            raise ValueError('사업 기간은 최대 1200개월입니다.')
        return values


class MonthlyStatistic(BaseModel):
    month: str
    category: Category
    agency: Agency
    headcount: int
    monthlyMM: float


def model_dict(model):
    return model.model_dump() if hasattr(model, 'model_dump') else model.dict()
