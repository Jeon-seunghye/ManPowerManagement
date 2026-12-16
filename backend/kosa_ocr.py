"""Scanned KOSA certificate pages -> table rows of recognised text.

Recognition uses the PP-OCRv5 detection and Korean recognition models, run through
RapidOCR on ONNX Runtime (PaddlePaddle itself has no build for this Python yet).
Everything runs on this machine; the PDF is never written to disk or sent anywhere.
"""
import threading
from dataclasses import dataclass, field
from typing import List, Optional

RENDER_DPI = 200
MAX_PAGES = 20
MAX_BYTES = 20 * 1024 * 1024
MAX_SIDE = 3600
DARK = 130          # text is darker than this; the watermark and ruling lines are lighter
SPACE_RATIO = 0.37  # a gap wider than this share of the glyph height separates two words


class RecognitionError(Exception):
    """The file cannot be read as a certificate; the message is shown to the user."""


@dataclass
class Line:
    text: str
    score: float
    x0: float
    y0: float
    x1: float
    y1: float
    ink_left: float = 0.0   # x of the first dark pixel, more exact than the detection box
    ink_right: float = 0.0  # x just past the last dark pixel
    height: float = 0.0     # glyph height in pixels
    ink: float = 1.0        # share of the box that is black print; the watermark alone has none
    chars: list = field(default_factory=list, repr=False)   # (character, centre x), used once

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


@dataclass
class Row:
    """One table row: the area between two ruling lines, with its column boundaries."""
    top: float
    bottom: float
    left: float
    right: float
    bounds: List[float]
    lines: List[Line] = field(default_factory=list)


@dataclass
class Page:
    number: int
    width: int
    height: int
    rows: List[Row] = field(default_factory=list)
    loose: List[Line] = field(default_factory=list)   # text outside every table row
    rotated: int = 0                                   # degrees the scan had to be turned
    skew: float = 0.0


_engine = None
_engine_lock = threading.Lock()
_work_lock = threading.Lock()   # PDFium is not thread-safe; recognise one file at a time


def _load_engine():
    global _engine
    with _engine_lock:
        if _engine is None:
            try:
                from rapidocr import EngineType, LangDet, LangRec, ModelType, OCRVersion, RapidOCR
                _engine = RapidOCR(params={
                    'Global.log_level': 'error',
                    # The angle classifier flips short Korean cells upside down; whole-page
                    # orientation is checked separately in _recognise_upright.
                    'Global.use_cls': False,
                    'Global.max_side_len': 4000,
                    'Global.text_score': 0.3,
                    'Global.return_word_box': True,
                    'Global.return_single_char_box': True,
                    'Det.engine_type': EngineType.ONNXRUNTIME,
                    'Det.lang_type': LangDet.CH,
                    'Det.model_type': ModelType.MOBILE,
                    'Det.ocr_version': OCRVersion.PPOCRV5,
                    'Rec.engine_type': EngineType.ONNXRUNTIME,
                    'Rec.lang_type': LangRec.KOREAN,
                    'Rec.model_type': ModelType.MOBILE,
                    'Rec.ocr_version': OCRVersion.PPOCRV5,
                })
            except Exception as exc:  # missing package, or the first-run model download failed
                raise RecognitionError(
                    'PP-OCRv5 인식 엔진을 준비하지 못했습니다. 처음 한 번은 모델을 내려받기 위해 '
                    '인터넷 연결이 필요합니다.') from exc
        return _engine


def read_pdf(data: bytes) -> List[Page]:
    """Render and recognise every page of a scanned PDF."""
    if len(data) > MAX_BYTES:
        raise RecognitionError('PDF 파일은 20MB 이하만 인식할 수 있습니다.')
    if not data[:1024].lstrip().startswith(b'%PDF-'):
        raise RecognitionError('PDF 파일이 아닙니다. 스캔한 경력증명서 PDF를 선택해 주세요.')
    import pypdfium2 as pdfium
    with _work_lock:
        try:
            document = pdfium.PdfDocument(data)
            count = len(document)
        except Exception:
            raise RecognitionError('PDF를 열 수 없습니다. 암호가 걸려 있거나 손상된 파일인지 확인해 주세요.') from None
        try:
            if count == 0:
                raise RecognitionError('PDF에 페이지가 없습니다.')
            if count > MAX_PAGES:
                raise RecognitionError(f'PDF는 {MAX_PAGES}쪽 이하만 인식할 수 있습니다. (현재 {count}쪽)')
            engine = _load_engine()
            pages = []
            for index in range(count):
                page = document[index]
                width, height = page.get_size()
                scale = min(RENDER_DPI / 72, MAX_SIDE / max(width, height, 1))
                bitmap = page.render(scale=scale)
                image = _as_bgr(bitmap.to_numpy()).copy()   # the bitmap's memory is freed below
                bitmap.close()
                page.close()
                pages.append(_read_page(engine, image, index + 1))
            return pages
        finally:
            document.close()


def _as_bgr(image):
    import cv2
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    return image


def _read_page(engine, bgr, number) -> Page:
    import cv2
    import numpy as np
    bgr, quarter, lines = _recognise_upright(engine, bgr)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    skew = _skew_angle(gray)
    if abs(skew) >= 0.15:
        height, width = gray.shape
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), skew, 1.0)
        bgr = cv2.warpAffine(bgr, matrix, (width, height), flags=cv2.INTER_CUBIC,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        lines = _recognise(engine, bgr)
    page = Page(number=number, width=int(gray.shape[1]), height=int(gray.shape[0]),
                rotated=quarter * 90, skew=round(float(skew), 2))
    page.rows, page.loose = _layout(np.ascontiguousarray(gray), lines)
    darkness = bgr.max(axis=2)   # black print only: the coloured watermark stays bright in one channel
    everything = page.loose + [line for row in page.rows for line in row.lines]
    for line in everything:
        _measure_ink(darkness, line)
    # Pieces of the watermark are read as text too. They hold no black print, unlike
    # every real line; on a washed-out scan nothing is dropped.
    usual = float(np.median([line.ink for line in everything])) if everything else 0.0
    if usual > 0:
        keep = lambda line: line.ink >= 0.12 * usual   # noqa: E731
        page.loose = [line for line in page.loose if keep(line)]
        for row in page.rows:
            row.lines = [line for line in row.lines if keep(line)]
    return page


def _recognise(engine, bgr):
    """Run OCR and return text lines; spaces are restored later from the pixels."""
    import numpy as np
    result = engine(np.ascontiguousarray(bgr))
    if result.boxes is None or result.txts is None:
        return []
    words = result.word_results or [None] * len(result.txts)
    lines = []
    for box, text, score, chars in zip(result.boxes, result.txts, result.scores, words):
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        line = Line(text=str(text).strip(), score=float(score),
                    x0=min(xs), y0=min(ys), x1=max(xs), y1=max(ys))
        if not line.text:
            continue
        line.chars = _char_centres(chars)
        lines.append(line)
    return lines


def _char_centres(chars):
    centres = []
    for item in chars or ():
        try:
            xs = [float(point[0]) for point in item[2]]
            centres.append((str(item[0]), (min(xs) + max(xs)) / 2))
        except (TypeError, IndexError, ValueError):
            return []
    return centres


def _quality(lines):
    return sum(line.score for line in lines if line.score >= 0.85 and len(line.text) >= 2)


def _sideways(lines):
    """Text running up or down the page: the recogniser may still read it, but the table cannot be followed."""
    long = [line for line in lines if len(line.text) >= 3]
    tall = sum(1 for line in long if line.y1 - line.y0 > 1.5 * (line.x1 - line.x0))
    return len(long) >= 3 and tall * 2 > len(long)


def _recognise_upright(engine, bgr):
    """Recognise the page; when it was scanned sideways or upside down, turn it first."""
    import numpy as np
    lines = _recognise(engine, bgr)
    if _sideways(lines):
        best, turns = (-1.0, 0, bgr, lines), (1, 3)
    else:
        best = (_quality(lines), 0, bgr, lines)
        turns = (2, 1, 3) if best[0] < 4 else ()
    for quarter in turns:
        turned = np.ascontiguousarray(np.rot90(bgr, quarter))
        candidate = _recognise(engine, turned)
        quality = -1.0 if _sideways(candidate) else _quality(candidate)
        if quality > best[0] * 1.5 + 2:
            best = (quality, quarter, turned, candidate)
    return best[2], best[1], best[3]


def _skew_angle(gray):
    """Angle in degrees that levels the page, from the sharpest row-darkness profile."""
    import cv2
    import numpy as np
    height, width = gray.shape
    scale = 700 / max(width, 1)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ink = (small < 200).astype(np.float32)
    if ink.sum() < 50:
        return 0.0
    rows, cols = ink.shape
    centre = (cols / 2, rows / 2)

    def sharpness(angle):
        matrix = cv2.getRotationMatrix2D(centre, angle, 1.0)
        profile = cv2.warpAffine(ink, matrix, (cols, rows), flags=cv2.INTER_LINEAR).sum(axis=1)
        return float(np.square(np.diff(profile)).sum())

    best = max((step * 0.5 for step in range(-10, 11)), key=sharpness)
    best = max((best + step * 0.1 for step in range(-4, 5)), key=sharpness)
    return best if abs(best) < 5 and sharpness(best) > sharpness(0.0) * 1.05 else 0.0


def _measure_ink(gray, line):
    """Find the dark pixels of a line: exact left edge, glyph height, and word spaces."""
    import numpy as np
    height, width = gray.shape
    x0, x1 = max(0, int(line.x0)), min(width, int(line.x1) + 1)
    y0, y1 = max(0, int(line.y0)), min(height, int(line.y1) + 1)
    chars, line.chars = line.chars, []
    line.ink_left, line.ink_right, line.height = line.x0, line.x1, max(1.0, line.y1 - line.y0)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    ink = gray[y0:y1, x0:x1] < DARK
    ink[:, ink.sum(axis=0) >= 0.9 * ink.shape[0]] = False   # a column rule caught at the edge of the box
    ink[ink.sum(axis=1) >= 0.9 * ink.shape[1], :] = False   # a row rule caught at the top or bottom
    line.ink = float(ink.mean())
    # The box can clip the lines above and below; keep only the band holding the most print.
    # Blank rows inside a glyph (between ㅂ and ㅜ of 부) are a few pixels; lines are further apart.
    per_row = ink.sum(axis=1)
    apart = max(3, int(0.18 * ink.shape[0]))
    bands, start, last = [], None, None
    for index, amount in enumerate(per_row):
        if not amount:
            continue
        if start is not None and index - last > apart:
            bands.append((int(per_row[start:last + 1].sum()), start, last + 1))
            start = None
        if start is None:
            start = index
        last = index
    if start is None:
        return
    bands.append((int(per_row[start:last + 1].sum()), start, last + 1))
    _, band_top, band_bottom = max(bands)
    ink = ink[band_top:band_bottom]
    filled_cols = np.flatnonzero(ink.any(axis=0))
    if not len(filled_cols):
        return
    line.height = float(band_bottom - band_top)
    line.ink_left = float(x0 + filled_cols[0])
    line.ink_right = float(x0 + filled_cols[-1] + 1)
    blanks = [(current - previous - 1, x0 + (previous + current) / 2)
              for previous, current in zip(filled_cols[:-1], filled_cols[1:]) if current - previous > 1]
    # Loosely set type has wide gaps everywhere; a word space must also stand out from the usual gap.
    usual = float(np.median([width for width, _ in blanks])) if len(blanks) >= 3 else 0.0
    gaps = [centre for width, centre in blanks if width >= SPACE_RATIO * line.height and width >= 1.5 * usual]
    line.text = _restore_spaces(line.text, chars, gaps)


def _is_hangul(char):
    return '가' <= char <= '힣'


def _restore_spaces(text, chars, gaps):
    """Add the word spaces the recogniser dropped, where the image shows a wide gap.

    Only between two word characters with Korean on at least one side: digits and
    punctuation have wide side bearings that would be mistaken for spaces.
    """
    compact = text.replace(' ', '')
    if not gaps or len(chars) != len(compact) or any(a != b for (a, _), b in zip(chars, compact)):
        return text
    spaced_after = set()
    position = -1
    for char in text:
        if char == ' ':
            spaced_after.add(position)
        else:
            position += 1
    for gap in gaps:
        index = sum(1 for _, centre in chars if centre < gap) - 1
        if not 0 <= index < len(chars) - 1:
            continue
        before, after = chars[index][0], chars[index + 1][0]
        if before.isdigit() and after in '년월일차':   # "2024년", "3차": a digit's side bearing, not a space
            continue
        if before.isalnum() and after.isalnum() and (_is_hangul(before) or _is_hangul(after)):
            spaced_after.add(index)
    return ''.join(char + (' ' if index in spaced_after else '')
                   for index, (char, _) in enumerate(chars)).strip()


def _split_at(line, edge):
    """Cut a text line in two where a column line runs through it."""
    margin = 0.6 * (line.y1 - line.y0)
    compact = line.text.replace(' ', '')
    if not line.x0 + margin < edge < line.x1 - margin or len(line.chars) != len(compact):
        return [line]
    count = sum(1 for _, centre in line.chars if centre < edge)
    if not 0 < count < len(compact):
        return [line]
    cut = seen = 0
    for cut, char in enumerate(line.text):
        if char != ' ':
            if seen == count:
                break
            seen += 1
    return [Line(text=line.text[:cut].strip(), score=line.score, x0=line.x0, y0=line.y0, x1=edge - 1, y1=line.y1,
                 chars=line.chars[:count]),
            Line(text=line.text[cut:].strip(), score=line.score, x0=edge + 1, y0=line.y0, x1=line.x1, y1=line.y1,
                 chars=line.chars[count:])]


def _segments(binary, horizontal, scale):
    import cv2
    size = (max(3, int(70 * scale)), 1) if horizontal else (1, max(3, int(40 * scale)))
    opened = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size))
    count, _, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
    found = []
    for x, y, w, h, _area in stats[1:count]:
        if horizontal and h <= 14 * scale:
            found.append((float(x), float(x + w), y + h / 2))
        elif not horizontal and h >= 30 * scale and w <= 14 * scale:
            found.append((float(y), float(y + h), x + w / 2))
    return found


def _merge(segments, tolerance, gap):
    """Join pieces of the same ruling line that text or the watermark broke apart."""
    merged = []
    for start, end, position in sorted(segments, key=lambda item: (round(item[2] / tolerance), item[0])):
        last = merged[-1] if merged else None
        if last and abs(last[2] - position) <= tolerance and start - last[1] <= gap:
            weight = last[1] - last[0]
            last[2] = (last[2] * weight + position * (end - start)) / max(1.0, weight + end - start)
            last[1] = max(last[1], end)
        else:
            merged.append([start, end, position])
    return merged


def _layout(gray, lines):
    """Split the page into table rows using its ruling lines, and file each text line."""
    import cv2
    height, width = gray.shape
    scale = max(width, height) / 2340
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 8)
    tolerance = 8 * scale
    rules = [rule for rule in _merge(_segments(binary, True, scale), tolerance, 40 * scale)
             if rule[1] - rule[0] >= 0.4 * width]
    rules.sort(key=lambda rule: rule[2])
    distinct = []
    for rule in rules:   # a thick rule can be found twice
        if distinct and rule[2] - distinct[-1][2] <= tolerance:
            distinct[-1][0] = min(distinct[-1][0], rule[0])
            distinct[-1][1] = max(distinct[-1][1], rule[1])
        else:
            distinct.append(rule)
    rules = distinct
    if len(rules) < 2:
        return [], sorted(lines, key=lambda line: (line.cy, line.cx))

    def touches_rule(x, y):
        return any(abs(rule[2] - y) <= 12 * scale and rule[0] - tolerance <= x <= rule[1] + tolerance
                   for rule in rules)

    # Watermark strokes also look like vertical lines; real column lines run rule to rule.
    columns = [(top, bottom, x) for top, bottom, x in _merge(_segments(binary, False, scale), tolerance, 12 * scale)
               if touches_rule(x, top) and touches_rule(x, bottom)]

    table_left = min(rule[0] for rule in rules)
    rows = []
    for upper, lower in zip(rules, rules[1:]):
        top, bottom = upper[2], lower[2]
        left, right = max(upper[0], lower[0]), min(upper[1], lower[1])
        if bottom - top < 14 * scale or right - left < 0.3 * width:
            continue
        middle = (top + bottom) / 2
        xs = sorted(x for start, end, x in columns
                    if start <= middle <= end and left + 15 * scale < x < right - 15 * scale)
        bounds = [left]
        for x in xs:
            if x - bounds[-1] > tolerance:
                bounds.append(x)
        rows.append(Row(top=top, bottom=bottom, left=left, right=right, bounds=bounds + [right]))

    # A section label ("기술경력") sits in a tall cell left of several rows.
    full = [rule for rule in rules if rule[0] <= table_left + 40 * scale]
    for upper, lower in zip(full, full[1:]):
        inner = [row for row in rows if upper[2] - 1 <= row.top and row.bottom <= lower[2] + 1
                 and row.left > table_left + 40 * scale]
        if inner:
            edge = min(row.left for row in inner)
            rows.append(Row(top=upper[2], bottom=lower[2], left=table_left, right=edge,
                            bounds=[table_left, edge]))

    loose = []
    for line in lines:
        home = None
        for row in rows:
            if row.top <= line.cy <= row.bottom and row.left - tolerance <= line.cx <= row.right + tolerance:
                if home is None or row.bottom - row.top < home.bottom - home.top:
                    home = row
        if home is None:
            loose.append(line)
            continue
        pieces = [line]
        for edge in home.bounds[1:-1]:   # the detector can join the text of two neighbouring cells
            pieces[-1:] = _split_at(pieces[-1], edge)
        home.lines.extend(pieces)
    rows.sort(key=lambda row: (row.top, row.left))
    loose.sort(key=lambda line: (line.cy, line.cx))
    return rows, loose
