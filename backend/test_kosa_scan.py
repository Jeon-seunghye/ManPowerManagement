"""End-to-end recognition of a drawn certificate: PDF -> PP-OCRv5 -> table -> record.

python -m unittest -v backend.test_kosa_scan      (about a minute; needs the OCR packages)
The certificate is drawn here with made-up data, then bent the way scanners bend paper:
turned upside down, turned sideways, tilted, greyed and blurred. A second drawing carries
what the printed form adds: the watermark over the tables, and a table that runs off the
foot of the page under the barcode.
"""
import io
import os
import unittest
from unittest.mock import patch

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    import rapidocr  # noqa: F401
    import pypdfium2  # noqa: F401
except ImportError:   # pragma: no cover
    Image = None

FONT = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', 'malgun.ttf')
LEFT, LABEL, RIGHT = 110, 190, 1544
WORK = [LABEL, 320, 640, 960, 1300, RIGHT]
TECH = [LABEL, 320, 640, 900, 1080, 1260, 1360, RIGHT]
WORK_ROWS = [
    ('확인', '2020.01.01 ~ 2022.12.31', '(주)가나다', 'SW개발>응용SW개발', '개발팀/과장'),
    ('확인', '2015.03.02 ~ 2019.12.31', '(주)라마바', 'SW개발>응용SW개발', '개발팀/대리'),
]
TECH_ROWS = [
    ('확인', ['2021년 통합정보시스템', ' 운영 및 유지관리 3차'], '2021.01.01 ~ 2021.12.31', '가나시청', '(주)가나다', '과장',
     'IT품질관리>IT품질관리'),
    ('확인', ['공공데이터 플랫', '폼 고도화 사업'], '2020.02.03 ~ 2020.11.30', '다라청', '(주)가나다', '과장',
     'IT품질관리>IT품질관리'),
    ('확인', ['민원 포털 구축'], '2019.05.01 ~ 2019.12.31', '마바공사', '(주)라마바', '대리', 'SW개발>응용SW개발'),
    ('확인', ['도서관 누리집 개편'], '2018.01.02 ~ 2018.06.29', '사아도서관', '(주)라마바', '대리', 'SW개발>응용SW개발'),
    ('확인', ['통계 분석 체계 구축'], '2016.04.01 ~ 2017.03.31', '자차원', '(주)라마바', '사원', 'SW개발>응용SW개발'),
]


def draw_pages():
    font = ImageFont.truetype(FONT, 22)
    title = ImageFont.truetype(FONT, 40)

    def page():
        image = Image.new('RGB', (1654, 2339), 'white')
        return image, ImageDraw.Draw(image)

    def rule(draw, y, left=LEFT):
        draw.line([(left, y), (RIGHT, y)], fill='black', width=2)

    def row(draw, top, bounds, cells, height):
        for x in bounds[1:-1]:
            draw.line([(x, top), (x, top + height)], fill='black', width=2)
        for index, cell in enumerate(cells):
            for number, text in enumerate(cell if isinstance(cell, list) else [cell]):
                shift = 7 if text.startswith(' ') else 0   # a wrapped line that begins with a space
                draw.text((bounds[index] + 8 + shift, top + 12 + 30 * number), text.strip(), font=font, fill='black')
        rule(draw, top + height, bounds[0])
        return top + height

    def section(draw, top, bottom, name):
        draw.line([(LABEL, top), (LABEL, bottom)], fill='black', width=2)
        rule(draw, top)
        rule(draw, bottom)
        draw.text((LEFT + 6, (top + bottom) // 2 - 14), name, font=ImageFont.truetype(FONT, 17), fill='black')

    def frame(draw, top, bottom):
        for x in (LEFT, RIGHT):
            draw.line([(x, top), (x, bottom)], fill='black', width=2)

    first, draw = page()
    draw.text((LEFT, 90), '발급번호 : TEST-1234-ABCD-5678', font=font, fill='black')
    draw.text((480, 150), '소프트웨어기술자 경력증명서', font=title, fill='black')
    y = 260
    rule(draw, y)
    y = row(draw, y, [LEFT, 320, 760, 960, RIGHT], ['성명', '홍길동', '생년월일', '1990.01.02'], 60)
    start = y
    y = row(draw, y, [LABEL, 400, 860, 1100, RIGHT], ['회사명', '(주)가나다', '사업자등록번호', '000-00-00000'], 60)
    section(draw, start, y, '현근무처')
    start = y
    y = row(draw, y, WORK, ['확인여부', '근무기간', '회사명', '담당업무', '부서/직위'], 54)
    for cells in WORK_ROWS:
        y = row(draw, y, WORK, list(cells), 60)
    section(draw, start, y, '근무경력')
    start = y
    y = row(draw, y, TECH, ['확인여부', '참여사업명', '참여기간', '발주자', '소속사', '직위', '담당업무'], 54)
    for cells in TECH_ROWS[:3]:
        y = row(draw, y, TECH, list(cells), 84)
    section(draw, start, y, '기술경력')
    frame(draw, 260, y)

    second, draw = page()
    y = 200
    rule(draw, y)
    for cells in TECH_ROWS[3:]:
        y = row(draw, y, TECH, list(cells), 84)
    section(draw, 200, y, '')
    draw.text((300, y + 40), '위와 같이 소프트웨어기술자의 경력을 증명합니다.', font=font, fill='black')
    draw.text((700, y + 90), '2024년 5월 7일', font=font, fill='black')
    rule(draw, y + 160)
    frame(draw, 200, y + 160)
    return [first, second]


def draw_printed_form():
    """Two pages as the issuing site prints them, which is harder to read than a bare table."""
    font = ImageFont.truetype(FONT, 22)
    four = [LABEL, 640, 960, 1300, RIGHT]

    def rule(draw, y, left=LEFT):
        draw.line([(left, y), (RIGHT, y)], fill='black', width=2)

    def row(draw, top, bounds, cells, height, closed=True):
        for x in bounds[1:-1]:
            draw.line([(x, top), (x, top + height)], fill='black', width=2)
        for index, cell in enumerate(cells):
            for number, text in enumerate(cell if isinstance(cell, list) else [cell]):
                draw.text((bounds[index] + 8, top + 10 + 30 * number), text, font=font, fill='black')
        if closed:
            rule(draw, top + height, bounds[0])
        return top + height

    def section(draw, top, bottom, name, closed=True):
        draw.line([(LABEL, top), (LABEL, bottom)], fill='black', width=2)
        rule(draw, top)
        if closed:
            rule(draw, bottom)
        draw.text((LEFT + 6, (top + bottom) // 2 - 14), name, font=ImageFont.truetype(FONT, 17), fill='black')

    first = Image.new('RGB', (1654, 2339), 'white')
    draw = ImageDraw.Draw(first)
    # The watermark lies under the print: a coloured emblem across a column line of the
    # 근무경력 table, and pale letters taller than the empty 기술자격 row they cross.
    draw.ellipse((240, 440, 420, 620), fill=(176, 194, 230))
    draw.pieslice((240, 440, 420, 620), 180, 360, fill=(236, 188, 188))
    draw.text((560, 580), '과학기술정보통신부', font=ImageFont.truetype(FONT, 72), fill=(196, 196, 196))

    draw.text((LEFT, 90), '발급번호 : TEST-1234-ABCD-5678', font=font, fill='black')
    draw.text((480, 150), '소프트웨어기술자 경력증명서', font=ImageFont.truetype(FONT, 40), fill='black')
    y = 260
    rule(draw, y)
    y = row(draw, y, [LEFT, 320, 760, 960, RIGHT], ['성명', '홍길동', '생년월일', '1990.01.02'], 60)
    start = y
    y = row(draw, y, [LABEL, 400, 860, 1100, RIGHT], ['회사명', '(주)가나다', '사업자등록번호', '000-00-00000'], 60)
    section(draw, start, y, '현근무처')
    start = y
    y = row(draw, y, WORK, ['확인여부', '근무기간', '회사명', '담당업무', '부서/직위'], 54)
    for cells in WORK_ROWS:
        y = row(draw, y, WORK, list(cells), 60)
    section(draw, start, y, '근무경력')
    start = y
    y = row(draw, y, four, ['종목 및 등급', '등록번호', '취득일', '발급기관'], 44)
    y = row(draw, y, four, ['', '', '', ''], 40)
    section(draw, start, y, '기술자격')
    start = y
    y = row(draw, y, four, ['학교명', '학과(전공)', '수학기간', '학위'], 44)
    y = row(draw, y, four, ['가나대학교', '컴퓨터공학과', '2009.03.02~2013.02.20', '학사'], 44)
    section(draw, start, y, '학력')
    start = y
    y = row(draw, y, TECH, ['확인여부', '참여사업명', '참여기간', '발주자', '소속사', '직위', '담당업무'], 54)
    for cells in TECH_ROWS[:3]:
        y = row(draw, y, TECH, list(cells), 84)
    # The table goes on to the next page. Its last row here has no closing line: the
    # barcode block printed at the foot of the page covers the lower half of it.
    cut = y + 46
    row(draw, y, TECH, list(TECH_ROWS[3]), 84, closed=False)
    section(draw, start, cut, '기술경력', closed=False)
    for x in (LEFT, RIGHT):
        draw.line([(x, 260), (x, cut)], fill='black', width=2)
    draw.rectangle((0, cut, 1654, 2339), fill='white')
    bars = np.random.default_rng(3)
    x = 260
    while x < 1400:
        wide = int(bars.integers(1, 5))
        draw.rectangle((x, cut + 30, x + wide, cut + 200), fill='black')
        x += wide + int(bars.integers(2, 7))
    draw.line([(260, cut + 260), (RIGHT, cut + 260)], fill='black', width=2)

    second = Image.new('RGB', (1654, 2339), 'white')
    draw = ImageDraw.Draw(second)
    y = 200
    rule(draw, y)
    y = row(draw, y, TECH, list(TECH_ROWS[4]), 84)
    section(draw, 200, y, '')
    draw.text((300, y + 40), '위와 같이 소프트웨어기술자의 경력을 증명합니다.', font=font, fill='black')
    draw.text((700, y + 90), '2024년 5월 7일', font=font, fill='black')
    rule(draw, y + 160)
    for x in (LEFT, RIGHT):
        draw.line([(x, 200), (x, y + 160)], fill='black', width=2)
    return [first, second]


def as_pdf(pages):
    buffer = io.BytesIO()
    pages[0].save(buffer, format='PDF', save_all=True, append_images=pages[1:], resolution=200)
    return buffer.getvalue()


def scanned(image, tilt):
    """Grey paper, a slight tilt, soft focus and sensor noise."""
    image = image.rotate(tilt, resample=Image.BICUBIC, fillcolor='white').filter(ImageFilter.GaussianBlur(0.7))
    pixels = np.asarray(image).astype(np.int16)
    noise = np.random.default_rng(7).normal(0, 6, pixels.shape[:2])[..., None]
    return Image.fromarray(np.clip(pixels * 0.93 + 8 + noise, 0, 255).astype(np.uint8))


@unittest.skipUnless(Image is not None and os.path.exists(FONT), 'OCR packages or the Korean font are missing')
class DrawnCertificate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # These tests read with the models on this computer, whatever key the .env file holds.
        cls.enterClassContext(patch.dict(os.environ, {'NVIDIA_API_KEY': ''}))
        cls.pages = draw_pages()

    def recognise(self, pages):
        from backend import kosa, kosa_ocr
        return kosa.parse_pages(kosa_ocr.read_pdf(as_pdf(pages)))

    def check(self, result, *, turned=0):
        record = result['record']
        self.assertEqual((record['name'], record['birthDate'], record['company'], record['issuedOn'], record['pages']),
                         ('홍길동', '1990-01-02', '(주)가나다', '2024-05-07', 2))
        self.assertEqual(record['issueNumber'], 'TEST-1234-ABCD-5678')
        self.assertEqual([(w['verified'], w['start'], w['end'], w['company'], w['department'], w['position'])
                          for w in record['work']],
                         [(True, '2020-01-01', '2022-12-31', '(주)가나다', '개발팀', '과장'),
                          (True, '2015-03-02', '2019-12-31', '(주)라마바', '개발팀', '대리')])
        self.assertEqual([(t['start'], t['end'], t['page']) for t in record['tech']],
                         [('2021-01-01', '2021-12-31', 1), ('2020-02-03', '2020-11-30', 1), ('2019-05-01', '2019-12-31', 1),
                          ('2018-01-02', '2018-06-29', 2), ('2016-04-01', '2017-03-31', 2)])
        self.assertEqual([t['client'] for t in record['tech']], ['가나시청', '다라청', '마바공사', '사아도서관', '자차원'])
        self.assertEqual([note['rotated'] for note in result['pages']], [turned, turned])
        return record

    def test_clean_pages(self):
        from backend import kosa
        result = self.check(self.recognise(self.pages))
        self.assertEqual([t['project'] for t in result['tech']], [
            '2021년 통합정보시스템 운영 및 유지관리 3차', '공공데이터 플랫폼 고도화 사업', '민원 포털 구축',
            '도서관 누리집 개편', '통계 분석 체계 구축'])
        summary = kosa.with_summary(result)
        self.assertEqual((summary['workMonths'], summary['grade']), (94, '고급'))   # 57개월 30일 + 36개월

    def test_upside_down_scan(self):
        result = self.recognise([page.rotate(180) for page in self.pages])
        self.check(result, turned=180)
        self.assertTrue(any('돌아간' in warning for warning in result['warnings']))

    def test_sideways_scan(self):
        self.check(self.recognise([page.rotate(90, expand=True) for page in self.pages]), turned=270)

    def test_tilted_grey_scan(self):
        result = self.recognise([scanned(page, tilt) for page, tilt in zip(self.pages, (1.3, -0.9))])
        self.check(result)
        self.assertTrue(all(abs(note['skew']) >= 0.5 for note in result['pages']), result['pages'])

    def test_printed_form_with_watermark_and_a_table_cut_off_by_the_barcode(self):
        result = self.recognise([scanned(page, 0) for page in draw_printed_form()])
        record = result['record']
        self.assertEqual((record['name'], record['birthDate'], record['company']), ('홍길동', '1990-01-02', '(주)가나다'))
        self.assertEqual([(w['verified'], w['start'], w['end'], w['company']) for w in record['work']],
                         [(True, '2020-01-01', '2022-12-31', '(주)가나다'), (True, '2015-03-02', '2019-12-31', '(주)라마바')])
        self.assertEqual(record['licenses'], [])   # the watermark's letters are not a licence
        self.assertEqual([(e['school'], e['start'], e['end']) for e in record['education']],
                         [('가나대학교', '2009-03-02', '2013-02-20')])
        # The fourth row is the one under the barcode; the fifth is alone on the second page.
        self.assertEqual([(t['start'], t['end'], t['client'], t['page']) for t in record['tech']],
                         [('2021-01-01', '2021-12-31', '가나시청', 1), ('2020-02-03', '2020-11-30', '다라청', 1),
                          ('2019-05-01', '2019-12-31', '마바공사', 1), ('2018-01-02', '2018-06-29', '사아도서관', 1),
                          ('2016-04-01', '2017-03-31', '자차원', 2)])
        self.assertFalse([warning for warning in result['warnings'] if '열을 나누지' in warning or '날짜가' in warning],
                         result['warnings'])

    def test_unreadable_file(self):
        from backend import kosa_ocr
        for data in (b'%PDF-1.4 broken', b'plain text'):
            with self.assertRaises(kosa_ocr.RecognitionError):
                kosa_ocr.read_pdf(data)
        blank = as_pdf([Image.new('RGB', (1654, 2339), 'white')])
        from backend import kosa
        with self.assertRaises(ValueError):
            kosa.parse_pages(kosa_ocr.read_pdf(blank))
