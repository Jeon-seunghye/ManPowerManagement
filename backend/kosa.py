"""KOSA 소프트웨어기술자 경력증명서: recognised table rows -> career record, months, grade."""
import re
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import List, Optional

from pydantic import BaseModel, Field, StrictBool, StrictStr, root_validator, validator

from .models import check_date

SOURCE = 'KOSA 경력증명서'
ENGINE = 'PP-OCRv5'

# 기술등급: KOSA에서 확인된 근무경력 합계(겹치는 기간은 한 번만)가 아래 개월 수 이상일 때.
# 3·6·9년 기준이며, 기준을 바꾸려면 이 표만 고치면 됩니다.
GRADES = (('특급', 108), ('고급', 72), ('중급', 36), ('초급', 0))
LOW_CONFIDENCE = 0.85

TABLES = {
    'work': ('확인여부', '근무기간', '회사명', '담당업무', '부서/직위'),
    'licenses': ('종목및등급', '등록번호', '취득일', '발급기관'),
    'education': ('학교명', '학과(전공)', '수학기간', '학위'),
    'training': ('기간', '과정', '수료번호', '교육기관'),
    'awards': ('수여일', '종류', '상훈기관', '근거'),
    'tech': ('확인여부', '참여사업명', '참여기간', '발주자', '소속사', '직위', '담당업무'),
}
LABELS = {'근무경력': 'work', '기술자격': 'licenses', '학력': 'education', '교육': 'training',
          '상훈': 'awards', '기술경력': 'tech'}
PERSONAL = {'성명': 'name', '생년월일': 'birthDate', '회사명': 'company'}
PERSONAL_KEYS = set(PERSONAL) | {'사업자등록번호', '전화번호', '업종', '소재지'}
PRINTED_AFTER = {'성명': '생년월일', '회사명': '사업자등록번호'}   # the label that follows each value in its row
NOT_A_VALUE = PERSONAL_KEYS | {header for headers in TABLES.values() for header in headers}
SECTION_NAMES = {'work': '근무경력', 'tech': '기술경력', 'licenses': '기술자격',
                 'education': '학력', 'training': '교육', 'awards': '상훈'}


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------
def squash(text):
    return re.sub(r'\s+', '', text or '')


def cell_text(lines):
    """Join the printed lines of one table cell.

    The certificate wraps text at any character. A wrapped line that begins with a
    space is printed slightly indented against the first line, so that is the only
    place a space is added; a space left at the end of a line cannot be seen at all.
    """
    visual = []
    for line in sorted(lines, key=lambda item: item.cy):
        last = visual[-1][-1] if visual else None
        if last and abs(last.cy - line.cy) <= 0.5 * max(last.height, line.height, 1):
            visual[-1].append(line)
        else:
            visual.append([line])
    parts = []
    for group in visual:
        group.sort(key=lambda item: item.x0)
        parts.append((' '.join(item.text for item in group), min(item.ink_left for item in group),
                      max(item.height for item in group)))
    if not parts:
        return ''
    base = parts[0][1]
    text = parts[0][0]
    for content, left, height in parts[1:]:
        indented = 0.2 * height <= left - base <= 0.6 * height
        text += (' ' if indented else '') + content
    return text.strip()


class Cell:
    def __init__(self, lines):
        self.text = cell_text(lines)
        self.score = min((line.score for line in lines), default=1.0)


def split_cells(row, bounds=None):
    bounds = bounds or row.bounds
    groups = [[] for _ in bounds[1:]]
    for line in row.lines:
        index = sum(1 for edge in bounds[1:-1] if line.cx > edge)
        groups[index].append(line)
    return [Cell(group) for group in groups]


DATE = re.compile(r'(\d{4})\D{1,3}(\d{1,2})\D{1,3}(\d{1,2})')
PRINTED_DATE = re.compile(r'(?<!\d)\d{4}\s*\.\s*\d{1,2}\s*\.\s*\d{1,2}(?!\d)')


def find_dates(text):
    found = []
    for year, month, day in DATE.findall(text or ''):
        try:
            found.append(date(int(year), int(month), int(day)).isoformat())
        except ValueError:
            continue
    if not found:   # the dots were lost: 20160411 or 2016041120211203
        digits = re.sub(r'\D', '', text or '')
        if len(digits) in (8, 16):
            for start in range(0, len(digits), 8):
                chunk = digits[start:start + 8]
                try:
                    found.append(date(int(chunk[:4]), int(chunk[4:6]), int(chunk[6:])).isoformat())
                except ValueError:
                    return []
    return found


def _spaced(label):
    return r'\s*'.join(re.escape(char) for char in label)


def personal_details(cells):
    """성명, 생년월일 and 회사명 printed in one row of the form, as {field: text}.

    Each label and each value normally has a cell of its own. When the scan lost a
    column line, a value comes joined to its label ("성명 홍길동") or to the label
    after it ("홍길동생년월일"), so the row is read as running text between the
    labels the form prints.
    """
    text = '\n'.join(cell.text for cell in cells)   # one line for each cell
    found = {}
    for label, after in PRINTED_AFTER.items():
        mark = re.search(r'(?:^|\n)[ \t]*' + _spaced(label), text)
        if not mark:
            continue
        rest = text[mark.end():]
        stop = re.search(_spaced(after), rest)
        if stop:
            value = rest[:stop.start()]
        else:   # the rest of the label's cell, or else the cell after it
            rest = rest.lstrip(' \t:：')
            value = (rest[1:] if rest.startswith('\n') else rest).split('\n', 1)[0]
        value = ' '.join(value.split())
        if value and squash(value) not in NOT_A_VALUE:
            found[PERSONAL[label]] = value
    mark = re.search(_spaced('생년월일'), text)
    born = find_dates(text[mark.end():]) if mark else []
    if born:
        found['birthDate'] = born[0]
    return found


def clean_duty(text):
    return re.sub(r'\s*>\s*', ' > ', text or '').strip()


def clean_title(text):
    return re.sub(r'(?<![A-Za-z])loT(?![a-z])', 'IoT', text or '')   # a capital I is read as l


def header_of(texts):
    """Which table a header row belongs to, tolerating a cell the watermark spoiled."""
    filled = [text for text in texts if text]
    if any(char.isdigit() for text in filled for char in text):
        return None   # every data row carries a date; no header does
    best, best_hits = None, 0
    for key, headers in TABLES.items():
        hits = sum(1 for text in filled if any(
            header in text or SequenceMatcher(None, text, header).ratio() >= 0.8 for header in headers))
        if hits > best_hits:
            best, best_hits = key, hits
    return best if best_hits >= 2 and best_hits * 2 >= len(filled) else None


# ---------------------------------------------------------------------------
# Rows -> record
# ---------------------------------------------------------------------------
def parse_pages(pages):
    """Turn recognised pages into {'record', 'warnings', 'pages'}; raises ValueError if not a certificate."""
    record = {'name': '', 'birthDate': '', 'company': '', 'issueNumber': '', 'issuedOn': '',
              'pages': len(pages), 'work': [], 'tech': [], 'licenses': [], 'education': [],
              'training': [], 'awards': []}
    warnings, page_notes = [], []
    title_found = False
    headers_seen = set()
    current = None
    known = {}   # the columns each table was last read with, for the pages it continues on
    for page in pages:
        counts = {}
        dates_used = 0
        everything = list(page.loose) + [line for row in page.rows for line in row.lines]
        whole = ' '.join(line.text for line in sorted(everything, key=lambda item: (item.cy, item.cx)))
        if '경력증명서' in squash(whole):
            title_found = True
        number = re.search(r'발급번호\s*[:：]?\s*([0-9A-Za-z]+(?:\s*-\s*[0-9A-Za-z]+)+)', whole)
        if number and not record['issueNumber']:
            record['issueNumber'] = squash(number.group(1)).upper()
        for year, month, day in re.findall(r'(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일', whole):
            try:
                record['issuedOn'] = date(int(year), int(month), int(day)).isoformat()
            except ValueError:
                pass

        labels = []
        data_rows = []
        for row in page.rows:
            label = LABELS.get(squash(cell_text(row.lines))) if len(row.bounds) == 2 else None
            if label:
                labels.append((row.top, row.bottom, label))
            elif row.lines:
                data_rows.append(row)
        data_rows.sort(key=lambda item: item.top)
        # The first row beside a section label is that table's header, even when the
        # watermark printed over it leaves the column names unreadable.
        under_label = {}
        for top, bottom, key in labels:
            first = next((row for row in data_rows if top <= (row.top + row.bottom) / 2 <= bottom), None)
            if first and not any(char.isdigit() for line in first.lines for char in line.text):
                under_label[id(first)] = key
        columns = {}
        for row in data_rows:
            cells = split_cells(row)
            texts = [squash(cell.text) for cell in cells]
            header = header_of(texts) or under_label.get(id(row))
            if header:
                current = header
                headers_seen.add(header)
                columns[header] = row.bounds
                if len(row.bounds) - 1 == len(TABLES[header]):
                    known[header] = row.bounds
                continue
            middle = (row.top + row.bottom) / 2
            labelled = next((key for top, bottom, key in labels if top <= middle <= bottom), None)
            if labelled:
                current = labelled
            if current is None:
                for field, value in personal_details(cells).items():
                    if not record[field]:
                        record[field] = value
                        dates_used += field == 'birthDate'
                continue
            expected = len(TABLES[current])
            bounds = _columns_for(row, expected, _shared_bounds(data_rows, expected)
                                  + [columns.get(current), known.get(current)])
            if bounds is None:
                if len(cells) >= 3:
                    warnings.append(f'{page.number}쪽 {SECTION_NAMES[current]} 표에서 열을 나누지 못한 행이 있습니다: '
                                    f'"{" ".join(cell.text for cell in cells if cell.text)[:40]}"')
                continue   # otherwise text outside the tables, such as the closing statement
            cells = split_cells(row, bounds)
            known[current] = bounds
            entry = _entry(current, cells, page.number)
            if entry:
                record[current].append(entry)
                counts[current] = counts.get(current, 0) + 1
                dates_used += sum(1 for key in ('start', 'end', 'acquiredOn', 'date') if entry.get(key))
                dates_used += len(find_dates(entry.get('period', '')))
        dates_seen = len(PRINTED_DATE.findall(whole))
        if dates_seen > dates_used:
            warnings.append(f'{page.number}쪽에 날짜가 {dates_seen}개 인쇄되어 있는데 표로 읽은 것은 {dates_used}개입니다. '
                            '빠진 행이 없는지 원본과 대조해 주세요.')
        page_notes.append({'page': page.number, 'rotated': page.rotated, 'skew': page.skew,
                           'work': counts.get('work', 0), 'tech': counts.get('tech', 0),
                           'other': sum(v for k, v in counts.items() if k not in ('work', 'tech'))})

    if not title_found and not headers_seen:
        raise ValueError('소프트웨어기술자 경력증명서 양식을 찾지 못했습니다. KOSA에서 발급한 경력증명서 스캔본인지 확인해 주세요.')
    record['name'] = squash(record['name'])
    birth = find_dates(record['birthDate'])
    record['birthDate'] = birth[0] if birth else ''
    record['company'] = record['company'].strip()

    if not title_found:
        warnings.append('문서 제목(소프트웨어기술자 경력증명서)을 읽지 못했습니다. 첫 장이 포함되어 있는지 확인해 주세요.')
    if not record['name']:
        warnings.append('성명을 읽지 못했습니다. 반영할 인력을 직접 선택해 주세요.')
    if not record['issuedOn']:
        warnings.append('발급일을 찾지 못했습니다. 표가 끝나는 마지막 장이 빠지지 않았는지 확인해 주세요.')
    if not record['issueNumber']:
        warnings.append('발급번호를 읽지 못했습니다.')
    if not record['work'] and not record['tech']:
        warnings.append('근무경력과 기술경력을 한 건도 읽지 못했습니다. 스캔 상태를 확인해 주세요.')
    for note in page_notes:
        if note['rotated']:
            warnings.append(f"{note['page']}쪽은 {note['rotated']}도 돌아간 상태로 스캔되어 바로 세워 인식했습니다.")
    for key in ('work', 'tech'):
        flagged = sum(1 for entry in record[key] if entry['issues'] or entry['confidence'] < LOW_CONFIDENCE)
        if flagged:
            warnings.append(f'{SECTION_NAMES[key]} {flagged}건은 인식 신뢰도가 낮거나 기간을 읽지 못했습니다. 원본과 대조해 주세요.')
    return {'record': record, 'warnings': warnings, 'pages': page_notes}


def _shared_bounds(rows, expected):
    """Column edges that two or more rows of this width agree on, the most common first."""
    groups = []
    for row in rows:
        if len(row.bounds) - 1 != expected:
            continue
        for group in groups:
            if _same_columns(group[0], row.bounds):
                group.append(row.bounds)
                break
        else:
            groups.append([row.bounds])
    return [group[0] for group in sorted(groups, key=len, reverse=True) if len(group) > 1]


def _same_columns(first, second, slack=15):
    return len(first) == len(second) and all(abs(a - b) <= slack for a, b in zip(first, second))


def _columns_for(row, expected, patterns):
    """The column edges to read a data row with, or None when its cells cannot be told apart.

    The row's own column lines are used when they match the table. Under the watermark
    a line can go unseen or a stroke be taken for one; the row is then read with the
    columns of the table's other rows, provided it spans the same width. On a page where
    the table continues with a single row, the row also takes in the empty cell that
    holds the section label on the other pages.
    """
    without_label = row.bounds[1:]
    label_is_empty = len(without_label) > 1 and all(line.cx >= without_label[0] for line in row.lines)
    for bounds in (row.bounds, without_label) if label_is_empty else (row.bounds,):
        fitting = [pattern for pattern in patterns if pattern and len(pattern) - 1 == expected
                   and abs(pattern[0] - bounds[0]) <= 25 and abs(pattern[-1] - bounds[-1]) <= 25]
        if len(bounds) - 1 == expected and (not fitting or any(_same_columns(bounds, pattern) for pattern in fitting)):
            return bounds
        if fitting:
            return fitting[0]
    return None


def _period(cell, issues, label):
    dates = find_dates(cell.text)
    if len(dates) >= 2 and dates[0] <= dates[1]:
        return dates[0], dates[1]
    issues.append(f'{label}을 읽지 못했습니다' + (f' ("{cell.text}")' if cell.text else ''))
    return (dates[0] if dates else ''), ''


def _verified(cell, issues):
    text = squash(cell.text)
    if '미확인' in text:
        return False
    if '확인' in text:
        return True
    issues.append('확인여부를 읽지 못해 미확인으로 처리했습니다')
    return False


def _entry(section, cells, page):
    if not any(cell.text for cell in cells):
        return None
    issues = []
    confidence = round(min(cell.score for cell in cells), 2)
    common = {'page': page, 'confidence': confidence, 'issues': issues}
    if section == 'work':
        start, end = _period(cells[1], issues, '근무기간')
        department, _, position = cells[4].text.rpartition('/')
        return {'verified': _verified(cells[0], issues), 'start': start, 'end': end,
                'company': cells[2].text, 'duty': clean_duty(cells[3].text),
                'department': department.strip(), 'position': position.strip(), **common}
    if section == 'tech':
        start, end = _period(cells[2], issues, '참여기간')
        return {'verified': _verified(cells[0], issues), 'project': clean_title(cells[1].text),
                'start': start, 'end': end,
                'client': cells[3].text, 'company': cells[4].text, 'position': cells[5].text,
                'duty': clean_duty(cells[6].text), **common}
    if section == 'licenses':
        acquired = find_dates(cells[2].text)
        return {'name': cells[0].text, 'number': cells[1].text,
                'acquiredOn': acquired[0] if acquired else '', 'issuer': cells[3].text, **common}
    if section == 'education':
        dates = find_dates(cells[2].text)
        return {'school': cells[0].text, 'major': cells[1].text, 'start': dates[0] if dates else '',
                'end': dates[1] if len(dates) > 1 else '', 'degree': cells[3].text, **common}
    if section == 'training':
        return {'period': cells[0].text, 'course': cells[1].text, 'number': cells[2].text,
                'institution': cells[3].text, **common}
    awarded = find_dates(cells[0].text)
    return {'date': awarded[0] if awarded else '', 'kind': cells[1].text, 'institution': cells[2].text,
            'basis': cells[3].text, **common}


# ---------------------------------------------------------------------------
# Career length and grade
# ---------------------------------------------------------------------------
def career_months(entries, verified_only=True):
    """Whole months covered by the periods; overlapping periods count once."""
    spans = []
    for entry in entries or ():
        if verified_only and not entry.get('verified'):
            continue
        try:
            start, end = date.fromisoformat(entry['start']), date.fromisoformat(entry['end'])
        except (KeyError, TypeError, ValueError):
            continue
        if start <= end:
            spans.append((start, end + timedelta(days=1)))
    months = days = 0
    last_end = None
    for start, end in sorted(spans):
        if last_end and start < last_end:
            start = last_end
        if start >= end:
            continue
        whole = (end.year - start.year) * 12 + end.month - start.month - (1 if end.day < start.day else 0)
        months += whole
        days += (end - _add_months(start, whole)).days
        last_end = end
    return months + days // 30


def _add_months(day, months):
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    for last in (day.day, 30, 29, 28):
        try:
            return date(year, month, last)
        except ValueError:
            continue
    return date(year, month, 28)


def grade_for(months):
    return next(name for name, minimum in GRADES if months >= minimum)


def with_summary(record):
    """Add the derived months and grade; computed on read so a rule change applies to everyone."""
    if not record:
        return None
    work_months = career_months(record.get('work'))
    return {**record, 'workMonths': work_months, 'techMonths': career_months(record.get('tech')),
            'careerMonths': work_months, 'grade': grade_for(work_months)}


# ---------------------------------------------------------------------------
# Reviewed record submitted for saving
# ---------------------------------------------------------------------------
def _text(value):
    value = value.strip()
    if len(value) > 200:
        raise ValueError('각 항목은 200자 이하로 입력해 주세요.')
    return value


def _optional_date(value):
    return check_date(value) if value else value


class _Entry(BaseModel):
    @validator('*', pre=True)
    def trim(cls, value):
        return _text(value) if isinstance(value, str) else value


class _Period(_Entry):
    verified: StrictBool = False
    start: StrictStr
    end: StrictStr

    @root_validator(skip_on_failure=True)
    def validate_period(cls, values):
        check_date(values['start'])
        check_date(values['end'])
        if values['start'] > values['end']:
            raise ValueError('종료일은 시작일보다 빠를 수 없습니다.')
        return values


class KosaWork(_Period):
    company: StrictStr
    duty: StrictStr = ''
    department: StrictStr = ''
    position: StrictStr = ''

    @validator('company')
    def need_company(cls, value):
        if not value:
            raise ValueError('근무경력의 회사명을 입력해 주세요.')
        return value


class KosaTech(_Period):
    project: StrictStr
    client: StrictStr = ''
    company: StrictStr = ''
    position: StrictStr = ''
    duty: StrictStr = ''

    @validator('project')
    def need_project(cls, value):
        if not value:
            raise ValueError('기술경력의 참여사업명을 입력해 주세요.')
        return value


class KosaLicense(_Entry):
    name: StrictStr = ''
    number: StrictStr = ''
    acquiredOn: StrictStr = ''
    issuer: StrictStr = ''
    _date = validator('acquiredOn', allow_reuse=True)(_optional_date)


class KosaEducation(_Entry):
    school: StrictStr = ''
    major: StrictStr = ''
    start: StrictStr = ''
    end: StrictStr = ''
    degree: StrictStr = ''
    _dates = validator('start', 'end', allow_reuse=True)(_optional_date)


class KosaTraining(_Entry):
    period: StrictStr = ''
    course: StrictStr = ''
    number: StrictStr = ''
    institution: StrictStr = ''


class KosaAward(_Entry):
    date: StrictStr = ''
    kind: StrictStr = ''
    institution: StrictStr = ''
    basis: StrictStr = ''
    _date = validator('date', allow_reuse=True)(_optional_date)


class KosaRecord(_Entry):
    name: StrictStr
    birthDate: StrictStr = ''
    company: StrictStr = ''
    issueNumber: StrictStr = ''
    issuedOn: StrictStr = ''
    pages: int = 1
    work: List[KosaWork] = Field(default_factory=list)
    tech: List[KosaTech] = Field(default_factory=list)
    licenses: List[KosaLicense] = Field(default_factory=list)
    education: List[KosaEducation] = Field(default_factory=list)
    training: List[KosaTraining] = Field(default_factory=list)
    awards: List[KosaAward] = Field(default_factory=list)

    _dates = validator('birthDate', 'issuedOn', allow_reuse=True)(_optional_date)

    @validator('name')
    def need_name(cls, value):
        if not value:
            raise ValueError('증명서의 성명을 입력해 주세요.')
        return value

    @validator('pages', pre=True)
    def validate_pages(cls, value):
        if type(value) is not int or not 1 <= value <= 20:
            raise ValueError('쪽수가 올바르지 않습니다.')
        return value

    @validator('work', 'tech', 'licenses', 'education', 'training', 'awards')
    def limit_rows(cls, value):
        if len(value) > 300:
            raise ValueError('한 항목에 300건까지만 저장할 수 있습니다.')
        return value


class NewPerson(_Entry):
    employeeId: StrictStr
    department: StrictStr
    position: StrictStr
    company: StrictStr = ''

    @validator('employeeId', 'department', 'position')
    def required(cls, value):
        if not value:
            raise ValueError('사번, 부서, 직책을 모두 입력해 주세요.')
        return value


class KosaApply(BaseModel):
    personId: Optional[int] = None
    newPerson: Optional[NewPerson] = None
    confirmNameMismatch: StrictBool = False
    record: KosaRecord

    @validator('personId', pre=True)
    def validate_person(cls, value):
        if value is not None and (type(value) is not int or not 1 <= value <= 2**53 - 1):
            raise ValueError('올바른 인력 식별자를 입력해 주세요.')
        return value

    @root_validator(skip_on_failure=True)
    def one_target(cls, values):
        if (values.get('personId') is None) == (values.get('newPerson') is None):
            raise ValueError('반영할 기존 인력 또는 새 인력 정보 중 하나를 지정해 주세요.')
        return values


def careers_from(record):
    """근무경력 rows as the workspace's career entries."""
    return [{'workplace': work['company'], 'role': work['duty'] or work['position'] or '담당업무 미기재',
             'start': work['start'], 'end': work['end'], 'ongoing': False,
             'source': SOURCE, 'verified': work['verified']} for work in record['work']]


def merge_into(profile, record, recognized_at, engine=ENGINE):
    """Replace what an earlier certificate supplied; keep careers the user typed in."""
    typed = [career for career in profile.get('careers', []) if career.get('source') != SOURCE]
    profile['careers'] = careers_from(record) + typed
    profile['certificateStatus'] = '인식 완료'
    profile['kosa'] = {**record, 'recognizedAt': recognized_at, 'engine': engine}
    return profile
