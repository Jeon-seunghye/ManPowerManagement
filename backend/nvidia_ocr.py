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
"""
import base64
import json
import math
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

DEFAULT_URL = 'https://ai.api.nvidia.com/v1/cv/nvidia/nemotron-ocr-v2'
STATUS_URL = 'https://api.nvcf.nvidia.com/v2/nvcf/pexec/status/'   # where NVIDIA answers a request it queued
INLINE_LIMIT = 180_000   # NVIDIA's sample code refuses a longer base64 image, so a page goes in strips
JPEG_QUALITY = 85
LOWER_QUALITY = (70, 55, 40)   # tried in turn for a strip that is too long and too low to halve
MIN_STRIP = 120          # pixels: a strip is not cut shorter than this
OVERLAP = 3              # pixels of the cut row that both strips keep
TIMEOUT = 60             # seconds for one request
ATTEMPTS = 4             # tries for a request the server asks to repeat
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


def _inline_limit():
    try:
        return max(20_000, int(os.environ.get('NVIDIA_OCR_INLINE_LIMIT', '') or INLINE_LIMIT))
    except ValueError:
        return INLINE_LIMIT


def read(bgr):
    """Recognise one page image. Returns [(text, confidence, x0, y0, x1, y1)] in its pixels."""
    import cv2
    import numpy as np
    url, key = endpoint(), api_key()
    parts = urlsplit(url)
    if parts.scheme != 'https' and not (parts.scheme == 'http' and parts.hostname in LOCAL_HOSTS):
        raise ApiError('NVIDIA_OCR_URL은 https:// 로 시작하는 주소여야 합니다. .env 파일을 확인해 주세요.')
    height, width = bgr.shape[:2]
    limit = _inline_limit()
    printed = (cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) < 200).mean(axis=1)   # share of each pixel row that is printed
    found = []

    def encode(top, bottom, quality=JPEG_QUALITY):
        done, data = cv2.imencode('.jpg', np.ascontiguousarray(bgr[top:bottom]), [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not done:
            raise ApiError('쪽 이미지를 JPEG로 만들지 못했습니다.')
        return base64.b64encode(data.tobytes()).decode('ascii')

    def strip(top, bottom, image=None, depth=0):
        image = image or encode(top, bottom)
        halves = bottom - top >= 2 * MIN_STRIP + 2 * OVERLAP and depth < 6
        if len(image) > limit and not halves:   # a dense strip that cannot be cut again: send it less sharp
            for quality in LOWER_QUALITY:
                image = encode(top, bottom, quality)
                if len(image) <= limit:
                    break
        detections = _detect(url, key, image) if len(image) <= limit else None
        if detections is None:   # too large to send in one piece: halve it where no text is cut
            if not halves:
                raise ApiError('쪽 이미지가 NVIDIA API가 한 번에 받는 크기를 넘습니다. 해상도를 낮춰 스캔하거나 '
                               '.env의 NVIDIA_OCR_INLINE_LIMIT 값을 확인해 주세요.')
            cut = _quiet_row(printed, top, bottom, (top + bottom) // 2, (bottom - top) // 4)
            strip(top, cut + OVERLAP, depth=depth + 1)
            strip(cut - OVERLAP, bottom, depth=depth + 1)
            return
        for text, score, points in detections:
            xs, ys = [x for x, _y in points], [y for _x, y in points]
            across = width if max(xs) <= 1.5 else 1.0          # shares of the image, as documented;
            down = bottom - top if max(ys) <= 1.5 else 1.0     # pixels are taken as they are
            found.append((text, score, min(xs) * across, top + min(ys) * down, max(xs) * across, top + max(ys) * down))

    whole = encode(0, height)
    pieces = max(1, math.ceil(len(whole) / (0.9 * limit)))
    pieces = min(pieces, max(1, height // (MIN_STRIP + 2 * OVERLAP)))
    if pieces == 1:
        strip(0, height, whole)
        return found
    nominal = height / pieces
    cuts = [0]
    for index in range(1, pieces):
        cut = _quiet_row(printed, cuts[-1], height, int(round(index * nominal)), int(nominal // 4))
        if cut - cuts[-1] >= MIN_STRIP and height - cut >= MIN_STRIP:
            cuts.append(cut)
    cuts.append(height)
    for top, bottom in zip(cuts, cuts[1:]):
        strip(max(0, top - OVERLAP), min(height, bottom + OVERLAP))
    return found


def _quiet_row(printed, top, bottom, ideal, reach):
    """The pixel row near ideal that no text crosses: a ruling line, or else the middle of a blank gap."""
    import numpy as np
    low = max(top + MIN_STRIP, ideal - max(20, reach))
    high = min(bottom - MIN_STRIP, ideal + max(20, reach))
    if high <= low:
        return min(max(ideal, top + 1), bottom - 1)
    window = np.asarray(printed[low:high])
    rules = np.flatnonzero(window >= 0.5)   # a ruling line fills its row; text never crosses one
    if len(rules):
        return low + int(rules[np.argmin(np.abs(rules - (ideal - low)))])
    blank = window <= float(window.min()) + 0.002
    best, start = None, None
    for index, quiet in enumerate(list(blank) + [False]):
        if quiet and start is None:
            start = index
        elif not quiet and start is not None:
            centre = (start + index - 1) // 2
            rank = (index - start, -abs(centre - (ideal - low)))   # the widest gap, then the nearest
            if best is None or rank > best[0]:
                best = (rank, centre)
            start = None
    return low + best[1]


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
    pause = 2.0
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
            time.sleep(min(30.0, asked if asked > 0 else pause))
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
