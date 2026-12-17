"""Text recognition by an OCR model that NVIDIA hosts (build.nvidia.com).

It is used in place of the PP-OCRv5 models on this computer when NVIDIA_API_KEY is set
(see .env.example). The page images are then sent to NVIDIA_OCR_URL. They show the
personal details printed on a certificate, so nothing is sent while the key is empty,
and the screen says which of the two is reading.

Request and response follow NVIDIA's API reference for the model:

    POST {"input": [{"type": "image_url", "url": "data:image/jpeg;base64,..."}],
          "merge_levels": ["word"]}
    200  {"data": [{"index": 0, "text_detections": [
             {"text_prediction": {"text": "...", "confidence": 0.99},
              "bounding_box": {"points": [{"x": 0.1, "y": 0.2}, ...]}}]}]}

x and y are shares of the width and height of the image that was sent.

How a page is sent decides how well it is read, because the model brings every image to
its own size first. Measured with made-up dates drawn in a table at the size print has on
a 200 DPI scan, as dates right in a hundred:

    the whole page in one image                                   75
    a strip as wide as the page                                   80
    pieces about 640 pixels across, 12 pixels of white round them  97
    one table cell or one row sent alone, so that it is enlarged   30 to 50
    pieces up to 480 pixels in the middle of a white square of 640 99.9

So a page is cut into pieces of about 480 pixels along the lines of its tables and between
its lines of text, and each piece is sent in the middle of a white square: text near the
edge of an image is misread, and so is text the model has to enlarge. Print smaller than
on a 200 DPI scan (14 pixels high in place of 17) came out at 95 to 98 in a hundred.
"""
import base64
import json
import math
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

DEFAULT_URL = 'https://ai.api.nvidia.com/v1/cv/nvidia/nemotron-ocr-v2'
STATUS_URL = 'https://api.nvcf.nvidia.com/v2/nvcf/pexec/status/'   # where NVIDIA answers a request it queued
TILE_SIDE = 480          # pixels: about the longer side of the pieces a page is sent in
SLACK = 1.15             # a piece up to this many times the tile is not cut again
PARALLEL = 3             # pieces sent at the same time
INLINE_LIMIT = 1_000_000  # base64 characters of one image. NVIDIA's sample code stops at 180,000; the service took 1,500,000
JPEG_QUALITY = 90
LOWER_QUALITY = (75, 60, 40)   # tried in turn for a piece that is too long and too low to halve
MARGIN = 48              # pixels of white left round a piece at least: text near the edge of an image is misread
FRAME = 640              # pixels: side of the white square a piece is sent on, so that a small piece is not enlarged
MIN_STRIP = 40           # pixels: a piece is not cut lower than this, one line of text
MIN_TILE = 200           # pixels: nor narrower than this
RULE = 60                # pixels: a straight run of print this long is a ruling line, not text
GAP = 8                  # pixels: a blank this wide from top to bottom of a strip may be cut if a column line runs in it
WIDE = 40                # pixels: a blank this wide may be cut without one; a narrower one may be the space between two words
SPECK = 4                # pixels: a dot of print no larger than this is dust on the scan, not text
SPARSE = 20              # pixels of print: a piece with less is empty and is not sent
LOOSE = 1.5              # a box this many times as wide as its text needs has lost part of the text: it is read again
REREADS = 8              # such boxes read again on one page at most
DOUBT = 0.5              # confidence given to one that is no better the second time, so that the row is checked by eye
TIMEOUT = 60             # seconds for one request
ATTEMPTS = 6             # tries for a request the server asks to repeat: about a minute of waiting in all
LOCAL_HOSTS = ('localhost', '127.0.0.1', '::1')

_without_merge = set()   # addresses whose model does not take "merge_levels"


class ApiError(Exception):
    """The hosted OCR could not be used; the message is shown to the user."""


def api_key():
    return os.environ.get('NVIDIA_API_KEY', '').strip()


def endpoint():
    return os.environ.get('NVIDIA_OCR_URL', '').strip() or DEFAULT_URL


def enabled():
    return bool(api_key())


def describe():
    """Name of the model and the host the pages are sent to, for the screen."""
    parts = urlsplit(endpoint())
    model = parts.path.rstrip('/').rsplit('/', 1)[-1]
    return {'engine': f'NVIDIA {model}' if model else 'NVIDIA OCR', 'remote': True, 'host': parts.hostname or ''}


def _setting(name, default):
    try:
        return int(os.environ.get(name, '') or default)
    except ValueError:
        return default


def _inline_limit():
    return max(20_000, _setting('NVIDIA_OCR_INLINE_LIMIT', INLINE_LIMIT))


def _tile_side():
    """About the longer side of a piece in pixels; 0 sends a page whole."""
    side = _setting('NVIDIA_OCR_TILE', TILE_SIDE)
    return 0 if side <= 0 else max(2 * MIN_TILE, side)


def _parallel():
    return min(8, max(1, _setting('NVIDIA_OCR_PARALLEL', PARALLEL)))


def read(bgr):
    """Recognise one page image. Returns [(text, confidence, x0, y0, x1, y1)] in its pixels."""
    import cv2
    import numpy as np
    url, key = endpoint(), api_key()
    parts = urlsplit(url)
    if parts.scheme != 'https' and not (parts.scheme == 'http' and parts.hostname in LOCAL_HOSTS):
        raise ApiError('NVIDIA_OCR_URL은 https:// 로 시작하는 주소여야 합니다. .env 파일을 확인해 주세요.')
    limit = _inline_limit()
    height, width = bgr.shape[:2]
    text, upright = _print(bgr)

    def frame(top, bottom, left, right):
        """Side of the white square a piece is sent on, and where on it the piece lies."""
        side = max(FRAME, right - left + 2 * MARGIN, bottom - top + 2 * MARGIN)
        return side, (side - (right - left)) // 2, (side - (bottom - top)) // 2

    def encode(top, bottom, left, right, quality=JPEG_QUALITY):
        side, across, down = frame(top, bottom, left, right)
        image = np.full((side, side, 3), 255, np.uint8)
        image[down:down + bottom - top, across:across + right - left] = bgr[top:bottom, left:right]
        done, data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not done:
            raise ApiError('쪽 이미지를 JPEG로 만들지 못했습니다.')
        return base64.b64encode(data.tobytes()).decode('ascii')

    def send(top, bottom, left, right, depth=0):
        """The text of one piece; one the service finds too long is halved between two lines of text."""
        image = encode(top, bottom, left, right)
        halves = bottom - top >= 2 * MIN_STRIP and depth < 6
        if len(image) > limit and not halves:   # dense and too low to cut again: send it less sharp
            for quality in LOWER_QUALITY:
                image = encode(top, bottom, left, right, quality)
                if len(image) <= limit:
                    break
        detections = _detect(url, key, image) if len(image) <= limit else None
        if detections is None:
            if not halves:
                raise ApiError('쪽 이미지가 NVIDIA API가 한 번에 받는 크기를 넘습니다. 해상도를 낮춰 스캔하거나 '
                               '.env의 NVIDIA_OCR_INLINE_LIMIT 값을 확인해 주세요.')
            middle = _quiet_row(text, top, bottom, left, right)
            return send(top, middle, left, right, depth + 1) + send(middle, bottom, left, right, depth + 1)
        found = []
        side, across, down = frame(top, bottom, left, right)
        for words, score, points in detections:
            xs, ys = [x for x, _y in points], [y for _x, y in points]
            wide = side if max(xs) <= 1.5 else 1.0   # shares of the image, as documented;
            high = side if max(ys) <= 1.5 else 1.0   # pixels are taken as they are
            found.append((words, score, left - across + min(xs) * wide, top - down + min(ys) * high,
                          left - across + max(xs) * wide, top - down + max(ys) * high))
        return found

    pieces = [_trim(text, top, bottom, left, right) for top, bottom, left, right in _pieces(text, upright, _tile_side())
              if int(text[top:bottom, left:right].sum()) >= SPARSE]
    if not pieces:
        return []
    pool = ThreadPoolExecutor(min(_parallel(), len(pieces)))
    try:
        answers = [pool.submit(send, *piece) for piece in pieces]
        found = [box for answer in answers for box in answer.result()]
        # The model sometimes marks a whole line and returns half of it, one of the two dates of a
        # period for instance. Such a box is wider than its text needs; cut out alone it is read in full.
        loose = sorted((index for index, box in enumerate(found) if _slack(box) >= LOOSE),
                       key=lambda index: -_slack(found[index]))[:REREADS]
        closer = [pool.submit(send, max(0, int(found[index][3]) - 4), min(height, int(found[index][5]) + 5),
                              max(0, int(found[index][2]) - 4), min(width, int(found[index][4]) + 5)) for index in loose]
        for index, answer in zip(loose, closer):
            words, score = found[index][:2]
            second = answer.result()
            if sum(_room(box[0]) for box in second) >= 1.3 * _room(words):
                found[index] = None
                found += second
            else:
                found[index] = (words, min(score, DOUBT)) + found[index][2:]
        return [box for box in found if box is not None]
    finally:
        pool.shutdown(wait=False, cancel_futures=True)   # after an error the pieces still waiting are not sent


def _room(words):
    """Width a text needs, in letter heights: a Korean letter is about as wide as it is high, a digit half that."""
    return sum(0.3 if char == ' ' else 1.0 if ord(char) >= 0x1100 else 0.55 for char in words)


def _slack(box):
    """How many times wider a box is than its text needs; 0 for a box too short to tell."""
    words, _score, x0, y0, x1, y1 = box
    if len(words.replace(' ', '')) < 4 or y1 <= y0:
        return 0.0
    return (x1 - x0) / (_room(words) * (y1 - y0))


def _print(bgr):
    """Where the text of a page is, and where its upright lines are, as two arrays of 0 and 1.

    Text is the print without ruling lines and dust. Print is what is clearly nearer to the
    ink than to the paper: the pale watermark behind a certificate is not, and neither is
    the grey rim of a letter; type that is faint all over still is, because the ink is
    measured on the page. The upright lines are looked for in everything that is not paper,
    since the column lines of a table are often thin and grey.
    """
    import cv2
    import numpy as np
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    ink, paper = np.percentile(gray[::2, ::2], (0.05, 90))
    dark = (gray < min(200.0, max(60.0, ink + 0.4 * (paper - ink)))).astype(np.uint8)
    faint = (gray < paper - 0.15 * (paper - ink)).astype(np.uint8)
    tall, flat = np.ones((RULE, 1), np.uint8), np.ones((1, RULE), np.uint8)
    upright = cv2.morphologyEx(cv2.morphologyEx(faint, cv2.MORPH_CLOSE, np.ones((5, 1), np.uint8)), cv2.MORPH_OPEN, tall)
    text = dark & (1 - (cv2.morphologyEx(dark, cv2.MORPH_OPEN, tall) | cv2.morphologyEx(dark, cv2.MORPH_OPEN, flat)))
    _count, labels, stats, _centres = cv2.connectedComponentsWithStats(text, connectivity=8)
    text[(stats[:, cv2.CC_STAT_AREA] <= SPECK)[labels]] = 0
    return text, upright


def _pieces(text, upright, side):
    """The pieces a page is sent in, as [(top, bottom, left, right)] from the top down.

    The page is cut into strips between two lines of text or along a ruling line, and each
    strip from top to bottom along the column lines that run through it, or through a wide
    blank. A strip is made as high as it can be up to a tile while its pieces stay about as
    narrow as a tile, so tables with different columns end up in different strips. A stretch
    with no place to cut, lines of text that run across the page, goes as wide as it is.
    """
    import numpy as np
    height, width = text.shape
    if not side:
        return [(0, height, 0, width)]
    # Print and line in each column down to a row, to sum any strip at once.
    above, lined = text.cumsum(axis=0, dtype=np.int32), upright.cumsum(axis=0, dtype=np.int32)
    # Rows where a strip may end: in the blank between two lines of text, or just past the text
    # at either end of a longer blank, so that empty paper does not ride along with it.
    stops = sorted({y for first, past in _runs(~text.any(axis=1)) if past - first >= 2
                    for y in (first + 1, (first + past) // 2, past - 1) if 0 < y < height})

    def columns(top, bottom):
        """The strip cut from top to bottom wherever it can be: [(left, right)]."""
        ink = above[bottom - 1] - (above[top - 1] if top else 0)
        ruled = 2 * (lined[bottom - 1] - (lined[top - 1] if top else 0)) >= bottom - top   # a line down half of it or more
        found = []

        def cut(left, right):
            parts = math.ceil((right - left) / (SLACK * side))
            place = _quiet_column(ink, ruled, left, right, parts) if parts >= 2 else None
            if place is None:
                found.append((left, right))
            else:
                cut(left, place)
                cut(place, right)

        cut(0, width)
        return found

    def widest_text(top, bottom):
        """Width of the text in the widest piece of a strip: the paper beside the text is not sent."""
        ink = above[bottom - 1] - (above[top - 1] if top else 0)
        spans = [np.flatnonzero(ink[left:right]) for left, right in columns(top, bottom)]
        return max(int(span[-1] - span[0] + 1) if len(span) else 0 for span in spans)

    pieces, top = [], 0
    while top < height:
        reach = [y for y in stops if top + MIN_STRIP <= y <= top + side and height - y >= MIN_STRIP]
        if height - top <= SLACK * side:
            reach.append(height)
        if not reach:   # print without a break for more than a tile, a picture perhaps: cut it anyway
            bottom = top + side if height - top - side >= MIN_STRIP else height
        else:
            widest = {y: widest_text(top, y) for y in reach}
            narrow = max(SLACK * side, 1.1 * min(widest.values()))   # what no strip from here can do is not asked for
            bottom = max(y for y in reach if widest[y] <= narrow)
        pieces += [(top, bottom, left, right) for left, right in columns(top, bottom)]
        top = bottom
    return pieces


def _trim(text, top, bottom, left, right):
    """The piece without the empty paper round its text."""
    import numpy as np
    rows = np.flatnonzero(text[top:bottom, left:right].any(axis=1))
    columns = np.flatnonzero(text[top:bottom, left:right].any(axis=0))
    if not len(rows):
        return top, bottom, left, right
    return top + int(rows[0]), top + int(rows[-1]) + 1, left + int(columns[0]), left + int(columns[-1]) + 1


def _runs(blank):
    """(first, one past the last) of every run of true values."""
    import numpy as np
    edges = np.flatnonzero(np.diff(np.concatenate(([0], np.asarray(blank, dtype=np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _quiet_column(ink, ruled, left, right, parts):
    """x where a strip can be cut from top to bottom without cutting text, or None if there is none.

    ink is the print in each column of the strip, ruling lines left out; ruled says which
    columns hold an upright line. A cut is made in a blank that holds such a line, the column
    line of a table, or in a wide blank. A narrow blank with no line in it may be the space
    between two words of one cell that happen to stand under each other, as the two dates of
    a period do in every row.

    The strip is to become `parts` pieces: the blank nearest to where an even cut would fall
    is taken. One in the outer fifth of the strip is of no use, it would leave nearly all of
    it in one piece.
    """
    width = right - left
    ideal = left + width * (parts // 2) / parts
    low, high = left + max(MIN_TILE, width // 5), right - max(MIN_TILE, width // 5)
    best = None
    for first, past in _runs(ink[low:high] == 0) if high - low >= GAP else ():
        if past - first < GAP or not (past - first >= WIDE or ruled[low + first:low + past].any()):
            continue
        place = int(min(max(ideal, low + first + GAP // 2), low + past - GAP // 2))   # GAP/2 clear of the print
        if best is None or abs(place - ideal) < abs(best - ideal):
            best = place
    return best


def _quiet_row(text, top, bottom, left, right):
    """The row nearest the middle of a piece that lies between two lines of text; the middle if there is none."""
    middle = (top + bottom) // 2
    low, high = top + MIN_STRIP // 2, bottom - MIN_STRIP // 2
    rows = [low + (first + past) // 2 for first, past in _runs(~text[low:high, left:right].any(axis=1))] if high > low else []
    return min(rows, key=lambda row: abs(row - middle)) if rows else middle


def _detect(url, key, image):
    """Text in one base64 JPEG as [(text, confidence, [(x, y), ...])]; None if the server finds it too large."""
    body = {'input': [{'type': 'image_url', 'url': 'data:image/jpeg;base64,' + image}]}
    merge = os.environ.get('NVIDIA_OCR_MERGE', 'word').strip()
    if merge and url not in _without_merge:
        body['merge_levels'] = [merge]   # the smallest pieces: each must fall into one table cell
    status, reply = _send(url, key, body)
    if status == 422 and 'merge_levels' in body:   # another model at this address may not know the option
        del body['merge_levels']
        status, reply = _send(url, key, body)
        if status == 200:
            _without_merge.add(url)
    if status == 413:
        return None
    if status != 200 or not isinstance(reply, dict):
        raise ApiError(_explain(status, reply))
    found = []
    for item in reply.get('data') or []:
        for detection in (item or {}).get('text_detections') or []:
            try:
                prediction = detection.get('text_prediction') or {}
                text = str(prediction.get('text') or '').strip()
                points = [(float(point['x']), float(point['y']))
                          for point in (detection.get('bounding_box') or {}).get('points') or []]
                confidence = prediction.get('confidence')
                score = 1.0 if confidence is None else min(1.0, max(0.0, float(confidence)))
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            if text and len(points) >= 2:
                found.append((text, score, points))
    return found


def _send(url, key, body):
    """POST the request, waiting and trying again when the server is busy. Returns (status, reply)."""
    data = json.dumps(body).encode('utf-8')
    headers = {'Authorization': 'Bearer ' + key, 'Accept': 'application/json', 'Content-Type': 'application/json'}
    pause = 2.0   # doubled each time: 2, 4, 8, 16 and 30 seconds
    for attempt in range(ATTEMPTS):
        last = attempt + 1 == ATTEMPTS
        try:
            status, reply, answer = _http(url, headers, data)
            waited = 0.0
            while status == 202 and answer.get('nvcf-reqid') and waited < 3 * TIMEOUT:   # queued: ask for the result
                time.sleep(1.0)
                waited += 1.0
                status, reply, answer = _http(STATUS_URL + answer['nvcf-reqid'], headers, None)
        except (urllib.error.URLError, TimeoutError, OSError):
            if last:
                raise ApiError('NVIDIA API에 연결하지 못했습니다. 인터넷 연결과 사내 방화벽·프록시 설정을 확인해 주세요.') from None
            status, reply, answer = None, None, {}
        if status in (None, 429, 500, 502, 503, 504) and not last:
            try:
                asked = float(answer.get('retry-after', ''))
            except ValueError:
                asked = 0.0
            time.sleep(min(60.0, asked) if asked > 0 else min(30.0, pause))
            pause *= 2
            continue
        return status, reply
    return status, reply


def _http(url, headers, data):
    request = urllib.request.Request(url, data=data, headers=headers, method='POST' if data is not None else 'GET')
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            status, raw, answer = response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        with error:
            status, raw, answer = error.code, error.read(), error.headers
    try:
        reply = json.loads(raw.decode('utf-8')) if raw else None
    except (UnicodeDecodeError, ValueError):
        reply = raw[:300].decode('utf-8', 'replace')
    return status, reply, {name.lower(): value for name, value in (answer.items() if answer else ())}


def _explain(status, reply):
    detail = ''
    if isinstance(reply, dict):
        detail = str(reply.get('detail') or reply.get('message') or reply.get('title') or '')
    elif isinstance(reply, str):
        detail = reply
    detail = f' ({detail[:200]})' if detail else ''
    if status == 401:
        return 'NVIDIA API 키가 올바르지 않습니다. .env 파일의 NVIDIA_API_KEY를 확인해 주세요.'
    if status == 402:
        return 'NVIDIA API 크레딧이 부족합니다. build.nvidia.com에서 남은 크레딧을 확인해 주세요.'
    if status == 403:
        return 'NVIDIA API 키에 이 모델을 호출할 권한이 없습니다.' + detail
    if status == 404:
        return 'NVIDIA API 주소를 찾을 수 없습니다. .env 파일의 NVIDIA_OCR_URL을 확인해 주세요.'
    if status == 422:
        return 'NVIDIA API가 요청 형식을 받아들이지 않았습니다.' + detail
    if status == 429:
        return 'NVIDIA API 요청 한도를 넘었습니다. 잠시 후 다시 인식해 주세요.'
    if status == 200:
        return 'NVIDIA API의 응답을 읽지 못했습니다.' + detail
    return f'NVIDIA API가 응답하지 않습니다(HTTP {status}). 잠시 후 다시 인식해 주세요.' + detail
