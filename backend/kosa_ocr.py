"""Scanned KOSA certificate pages -> table rows of recognised text.

Recognition uses the PP-OCRv5 detection and Korean recognition models, run through
RapidOCR on ONNX Runtime (PaddlePaddle itself has no build for this Python yet).
Everything runs on this machine; the PDF is never written to disk or sent anywhere.
"""
import threading
from dataclasses import dataclass, field
from typing import List, Optional

from . import nvidia_ocr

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
    spaced: bool = False    # the recogniser kept the word spaces, so none are restored from the pixels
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


LOCAL_ENGINE = 'PP-OCRv5'
REMOTE = object()   # stands for the hosted recogniser where the local engine is expected
_engine = None
_engine_lock = threading.Lock()
_work_lock = threading.Lock()   # PDFium is not thread-safe; recognise one file at a time


def engine_info():
    """Which recogniser reads the pages, and the host they are sent to when it is not this computer."""
    if nvidia_ocr.enabled():
        return nvidia_ocr.describe()
    return {'engine': LOCAL_ENGINE, 'remote': False, 'host': ''}


def _load_engine():
    """The hosted recogniser when an API key is set, otherwise the models on this computer."""
    return REMOTE if nvidia_ocr.enabled() else _local_engine()


def _local_engine():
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

    def levelled(image):
        """The page turned by the few degrees that make its lines run straight."""
        height, width = image.shape[:2]
        angle = _skew_angle(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
        if abs(angle) < 0.15:
            return image, 0.0
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
        return cv2.warpAffine(image, matrix, (width, height), flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255)), angle

    # Levelling comes first so that an upright page is recognised once only: with the hosted
    # recogniser every pass is paid for.
    bgr, skew = levelled(bgr)
    bgr, quarter, lines = _recognise_upright(engine, bgr)
    if quarter in (1, 3):   # a page that lay on its side is levelled again now that it stands
        bgr, again = levelled(bgr)
        if again:
            skew, lines = again, _recognise(engine, bgr)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    page = Page(number=number, width=int(gray.shape[1]), height=int(gray.shape[0]),
                rotated=quarter * 90, skew=round(float(skew), 2))
    page.rows, page.loose = _layout(bgr, np.ascontiguousarray(gray), lines)
    darkness = bgr.max(axis=2)   # black print only: the coloured watermark stays bright in one channel
    for line in page.loose:
        _measure_ink(darkness, line)
    for row in page.rows:
        for line in row.lines:
            # Print belongs to the row it stands in. The watermark's letters are taller than a
            # row: measured over their whole box they would borrow the print of the rows above
            # and below, and pass for text.
            _measure_ink(darkness, line, row.top + 2, row.bottom - 1)
    everything = page.loose + [line for row in page.rows for line in row.lines]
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
    if engine is REMOTE:
        return _recognise_remote(bgr)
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


def _recognise_remote(bgr):
    """Text lines from the hosted recogniser, which gives one box for a word or a line."""
    try:
        found = nvidia_ocr.read(bgr)
    except nvidia_ocr.ApiError as exc:
        raise RecognitionError(str(exc)) from None
    lines = []
    for words, score, x0, y0, x1, y1 in found:
        for text, left, right in _apart(words, x0, x1, 0.3 * (y1 - y0)):
            mark = score if any(char.isalnum() for char in text) else 1.0   # a lone "~" or "-" is often given
            line = Line(text=text, score=mark, x0=left, y0=y0, x1=right, y1=y1, spaced=True)   # a low mark
            line.chars = _spread_chars(text, left, right)
            lines.append(line)
    return lines


def _char_widths(text):
    """Korean letters are taken as about twice as wide as digits and Latin letters."""
    return [0.3 if char in ' |' else 1.0 if ord(char) >= 0x1100 else 0.55 for char in text]


def _apart(text, left, right, inset):
    """A box cut where the recogniser read a column line of the table as a bar: [(text, left, right)].

    The text on either side of such a line belongs to two cells. Each part ends a little
    short of where the line is thought to be, so that it lies in its own cell.
    """
    widths = _char_widths(text)
    step = (right - left) / max(sum(widths), 1e-6)
    parts, start, begin, x = [], 0, left, left
    for index, (char, width) in enumerate(zip(text + '|', widths + [0.0])):
        if char == '|':
            part = text[start:index].strip()
            if part:
                first = begin + (inset if start else 0)
                last = right if index == len(text) else x - inset
                parts.append((part, first, max(last, first + 1)))
            start, begin = index + 1, x + width * step
        x += width * step
    return parts


def _spread_chars(text, left, right):
    """Where each character of a box probably stands, for cutting a box that a column line crosses.

    The hosted recogniser does not say, so the box is shared out by the usual widths.
    """
    widths = _char_widths(text)
    step = (right - left) / max(sum(widths), 1e-6)
    centres, x = [], left
    for char, width in zip(text, widths):
        if char != ' ':
            centres.append((char, x + width * step / 2))
        x += width * step
    return centres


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


def _measure_ink(gray, line, top=0, bottom=None):
    """Find the dark pixels of a line: exact left edge, glyph height, and word spaces.

    Only the part of its box between top and bottom is looked at.
    """
    import numpy as np
    height, width = gray.shape
    x0, x1 = max(0, int(line.x0)), min(width, int(line.x1) + 1)
    y0 = max(0, int(line.y0), int(top))
    y1 = min(height, int(line.y1) + 1, height if bottom is None else int(bottom))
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
    if not line.spaced:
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
                 chars=line.chars[:count], spaced=line.spaced),
            Line(text=line.text[cut:].strip(), score=line.score, x0=edge + 1, y0=line.y0, x1=line.x1, y1=line.y1,
                 chars=line.chars[count:], spaced=line.spaced)]


def _rules(binary, scale):
    """Horizontal ruling lines as [left, right, y] pieces."""
    import cv2
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(70 * scale)), 1))
    opened = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
    count, _, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
    return [(float(x), float(x + w), y + h / 2) for x, y, w, h, _area in stats[1:count] if h <= 14 * scale]


def _merge(segments, tolerance, gap):
    """Join pieces of the same ruling line that text or the watermark broke apart.

    Pieces are first grouped by where the line runs, then joined end to end. Two
    lines at the same position stay separate when the space between them is wider
    than the gap.
    """
    groups = []
    for piece in sorted(segments, key=lambda item: item[2]):
        if groups and piece[2] - groups[-1][0][2] <= tolerance:
            groups[-1].append(piece)
        else:
            groups.append([piece])
    merged = []
    for group in groups:
        current = None
        for start, end, position in sorted(group, key=lambda item: item[0]):
            if current is not None and start - current[1] <= gap:
                weight, length = current[1] - current[0], end - start
                current[2] = (current[2] * weight + position * length) / max(1.0, weight + length)
                current[1] = max(current[1], end)
            else:
                current = [start, end, position]
                merged.append(current)
    return merged


def _strokes(present, offset):
    """(centre, width) of every unbroken run of marked positions."""
    found, start = [], None
    for index, marked in enumerate(list(present) + [False]):
        if marked and start is None:
            start = index
        elif not marked and start is not None:
            found.append((offset + (start + index - 1) / 2, index - start))
            start = None
    return found


def _layout(bgr, gray, lines):
    """Split the page into table rows using its ruling lines, and file each text line."""
    import cv2
    import numpy as np
    height, width = gray.shape
    scale = max(width, height) / 2340
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 8)
    tolerance = 8 * scale
    rules = [rule for rule in _merge(_rules(binary, scale), tolerance, 40 * scale)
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

    # Column lines are the vertical strokes taller than any letter. Small breaks left by
    # the scanner are closed first, and each stroke is widened so that a line leaning a
    # pixel across a tall row still counts as one.
    closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(5 * scale)))))
    upright = cv2.morphologyEx(closed, cv2.MORPH_OPEN,
                               cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(30 * scale)))))
    upright = cv2.dilate(upright, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 1))) > 0
    colour = bgr.max(axis=2).astype(np.int16) - bgr.min(axis=2)
    thin = 2 + 6 * scale   # a ruled line; the big grey letters of the watermark have thicker strokes
    hairline = 2 + 4 * scale

    def printed_in_colour(x, top, bottom):
        """The emblem of the watermark is printed in colour; the form's own lines are grey."""
        left, right = max(0, int(x) - 1), min(width, int(x) + 2)
        ink = binary[top:bottom, left:right] > 0
        return bool(ink.any()) and float(np.median(colour[top:bottom, left:right][ink])) > 10

    def column_marks(top, bottom, left, right):
        """Thin upright strokes crossing the whole height of a row, as (x, plain, depth).

        A plain stroke is a hairline in black ink with nothing printed against it; depth is
        how much darker it is than the paper on both sides. Anything else may still be a
        column line, under the watermark, or a stroke of the watermark itself.
        """
        y0, y1 = int(round(top + 3 * scale)), int(round(bottom - 3 * scale))
        x0, x1 = int(left + 15 * scale), int(right - 15 * scale)
        if y1 - y0 < 4 or x1 <= x0:
            return []
        covered = upright[y0:y1, x0:x1].mean(axis=0) >= 0.85
        found = []
        for x, wide in _strokes(covered, x0):
            if wide > thin:
                continue
            centre = int(round(x))
            lo, hi = max(0, centre - 8), min(width, centre + 9)
            across = (binary[y0:y1, lo:hi] > 0).sum(axis=1)
            slender = float(np.mean((across >= 1) & (across <= hairline))) >= 0.8
            profile = gray[y0:y1, lo:hi].mean(axis=0)
            middle = profile[max(0, centre - 1 - lo):centre + 2 - lo].min()
            depth = float(min(profile[:3].mean(), profile[-3:].mean()) - middle)
            found.append((x, slender and not printed_in_colour(x, y0, y1), depth))
        return found

    def open_end(rule, limit):
        """Where the table under a rule stops, when that is short of the next rule.

        A table that continues on the next page has no closing line: its last row is cut
        off by the barcode block printed at the foot of the page. Some bars of the barcode
        carry on from the column lines, so the cut is found where the page turns from a
        few column lines into many bars, or else where the column lines stop together.
        """
        y = int(round(rule[2] + 4 * scale))
        limit = int(min(height, limit))
        if limit - y < 18 * scale:
            return None
        x0, x1 = max(0, int(rule[0])), min(width, int(rule[1]) + 1)
        ends = []
        for x, wide in _strokes(upright[y, x0:x1], x0):
            if wide > thin:
                continue
            below = upright[y:limit, int(round(x))]
            end = y + (len(below) if below.all() else int(np.argmin(below)))
            if not printed_in_colour(x, y, max(y + 1, end)):
                ends.append(end)
        if len(ends) < 2 or sum(1 for end in ends if end >= limit - tolerance) >= 2:
            return None   # no table below the rule, or column lines that reach the next rule
        crowded = np.flatnonzero(upright[y:limit, x0:x1].mean(axis=1) >= 0.15)
        if len(crowded):
            end = float(y + crowded[0])
        else:
            end = float(np.median(ends))
            agree = sum(1 for value in ends if abs(value - end) <= tolerance)
            if agree < 2 or agree * 2 <= len(ends):
                return None
        return end if end - rule[2] >= 18 * scale and end <= limit - 25 * scale else None

    table_left = min(rule[0] for rule in rules)
    cut_off = set()   # ids of the closing lines added for rows that run off the page
    closing = []
    for index, rule in enumerate(rules):
        following = rules[index + 1][2] if index + 1 < len(rules) else height
        end = open_end(rule, following)
        if end is not None:
            closing.append([table_left, rule[1], end])
            cut_off.add(id(closing[-1]))
    rules = sorted(rules + closing, key=lambda rule: rule[2])

    rows, marks = [], []
    for upper, lower in zip(rules, rules[1:]):
        if id(upper) in cut_off:
            continue   # below a cut-off row there is the barcode, not a table row
        top, bottom = upper[2], lower[2]
        # A row is as wide as the rule above it, less the label cell when the rule below
        # starts further in. What closes the last row of a page may be shorter than the row.
        left, right = max(upper[0], lower[0]), upper[1]
        if id(lower) in cut_off:
            left = upper[0]
        if bottom - top < 14 * scale or right - left < 0.3 * width:
            continue
        rows.append(Row(top=top, bottom=bottom, left=left, right=right, bounds=[left, right]))
        marks.append(column_marks(top, bottom, left, right))

    # A stroke that is plainly a ruled line is a column edge. A doubtful one counts only
    # where the same table has a plain line at that place in another row: the line runs on
    # under the watermark, while a stroke of the watermark stands alone.
    full = [rule for rule in rules if rule[0] <= table_left + 40 * scale]
    depths = [depth for found in marks for _x, _plain, depth in found]
    usual = float(np.median(depths)) if depths else 0.0
    tables = [sum(1 for rule in full if rule[2] <= (row.top + row.bottom) / 2) for row in rows]
    certain = {}
    for table, found in zip(tables, marks):
        certain.setdefault(table, []).extend(x for x, plain, depth in found if plain and depth >= 0.5 * usual)
    for row, table, found in zip(rows, tables, marks):
        for x, _plain, _depth in found:
            if x - row.bounds[-2] > tolerance and any(abs(x - line) <= tolerance for line in certain[table]):
                row.bounds.insert(-1, x)

    # A section label ("기술경력") sits in a tall cell left of several rows.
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
