"""Recognition through NVIDIA's hosted OCR, against a stand-in server on this computer.

python -m unittest -v backend.test_nvidia_ocr
No request leaves the machine and no real key is used: the stand-in speaks the request
and response format of NVIDIA's API reference, and reads the images with the local models.
"""
import base64
import json
import os
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import numpy as np

from backend import envfile, kosa, kosa_ocr, nvidia_ocr
from backend import test_kosa_scan as drawn

KEY = 'test-key-not-a-real-one'
CANNED = [{'text_prediction': {'text': '가나다 12', 'confidence': 0.9},
           'bounding_box': {'points': [{'x': 0.1, 'y': 0.25}, {'x': 0.3, 'y': 0.25}, {'x': 0.3, 'y': 0.75}, {'x': 0.1, 'y': 0.75}]}}]


class StandIn(ThreadingHTTPServer):
    """Answers like the hosted OCR; the switches reproduce what the real service can do."""
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), Handler)
        self.calls = []            # (authorization, had merge_levels, image height) of every request
        self.busy = 0              # answer this many requests with 429 first
        self.largest = None        # refuse request bodies longer than this with 413
        self.knows_merge = True    # False: refuse "merge_levels" with 422, as another model might
        self.read_images = ''      # 'lines' or 'words': recognise the image; otherwise answer with CANNED
        self.url = f'http://127.0.0.1:{self.server_address[1]}/v1/cv/nvidia/nemotron-ocr-v2'
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def answer(self, status, body, headers=()):
        data = json.dumps(body).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        import cv2
        server = self.server
        raw = self.rfile.read(int(self.headers.get('Content-Length', '0')))
        if self.headers.get('Authorization') != 'Bearer ' + KEY:
            return self.answer(401, {'detail': 'Unauthorized'})
        if server.largest is not None and len(raw) > server.largest:
            return self.answer(413, {'detail': 'Payload Too Large'})
        if server.busy > 0:
            server.busy -= 1
            return self.answer(429, {'detail': 'Too Many Requests'}, [('Retry-After', '1')])
        body = json.loads(raw)
        if 'merge_levels' in body and not server.knows_merge:
            return self.answer(422, {'detail': 'merge_levels: extra fields not permitted'})
        url = body['input'][0]['url']
        assert url.startswith('data:image/jpeg;base64,'), url[:40]
        image = cv2.imdecode(np.frombuffer(base64.b64decode(url.split(',', 1)[1]), np.uint8), cv2.IMREAD_COLOR)
        height, width = image.shape[:2]
        server.calls.append((self.headers.get('Authorization'), 'merge_levels' in body, height))
        found = CANNED
        if server.read_images:
            lines = kosa_ocr._recognise(kosa_ocr._local_engine(), image)
            if server.read_images == 'words':
                lines = as_words(image, lines)
            found = [{'text_prediction': {'text': line.text, 'confidence': line.score},
                      'bounding_box': {'points': [{'x': x / width, 'y': y / height} for x, y in (
                          (line.x0, line.y0), (line.x1, line.y0), (line.x1, line.y1), (line.x0, line.y1))]}}
                     for line in lines]
        self.answer(200, {'model': 'nvidia/nemotron-ocr-v2', 'data': [{'index': 0, 'text_detections': found}],
                          'usage': {'images_size_mb': 0.1}})


def as_words(image, lines):
    """Cut each line the local model read into its words, as the hosted model answers for merge level "word"."""
    import cv2
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    words = []
    for line in lines:
        centres = [x for _char, x in line.chars]
        kosa_ocr._measure_ink(gray, line)   # puts the word spaces back, which the local model leaves out
        parts = line.text.split()
        if len(parts) < 2 or sum(map(len, parts)) != len(centres):
            words.append(line)
            continue
        half, start = (line.x1 - line.x0) / len(centres) / 2, 0
        for part in parts:
            xs = centres[start:start + len(part)]
            start += len(part)
            words.append(kosa_ocr.Line(text=part, score=line.score, x0=max(line.x0, xs[0] - half), y0=line.y0,
                                       x1=min(line.x1, xs[-1] + half), y1=line.y1))
    return words


class HostedApi(unittest.TestCase):
    def setUp(self):
        self.server = StandIn()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.use(NVIDIA_API_KEY=KEY, NVIDIA_OCR_URL=self.server.url, NVIDIA_OCR_INLINE_LIMIT='', NVIDIA_OCR_MERGE='word')
        self.enterContext(patch.object(nvidia_ocr.time, 'sleep'))   # no real waiting between tries
        nvidia_ocr._without_merge.clear()
        self.addCleanup(nvidia_ocr._without_merge.clear)

    def use(self, **settings):
        self.enterContext(patch.dict(os.environ, settings))

    def noise(self, height=1400, width=900):
        return np.random.default_rng(5).integers(0, 256, (height, width, 3), dtype=np.uint8)

    def test_nothing_is_sent_without_a_key(self):
        self.use(NVIDIA_API_KEY='  ')
        self.assertEqual(kosa_ocr.engine_info(), {'engine': 'PP-OCRv5', 'remote': False, 'host': ''})
        with patch.object(kosa_ocr, '_local_engine', return_value='local') as local:
            self.assertEqual(kosa_ocr._load_engine(), 'local')
        local.assert_called_once()
        self.assertEqual(self.server.calls, [])

    def test_key_switches_to_the_hosted_model(self):
        self.assertEqual(kosa_ocr.engine_info(), {'engine': 'NVIDIA nemotron-ocr-v2', 'remote': True, 'host': '127.0.0.1'})
        self.assertIs(kosa_ocr._load_engine(), kosa_ocr.REMOTE)
        self.use(NVIDIA_OCR_URL='')
        self.assertEqual(kosa_ocr.engine_info()['host'], 'ai.api.nvidia.com')

    def test_small_page_goes_in_one_request(self):
        page = np.full((1000, 800, 3), 255, np.uint8)
        found = nvidia_ocr.read(page)
        self.assertEqual(self.server.calls, [('Bearer ' + KEY, True, 1000)])
        (text, score, x0, y0, x1, y1), = found
        self.assertEqual((text, score), ('가나다 12', 0.9))
        for value, expected in zip((x0, y0, x1, y1), (80, 250, 240, 750)):   # shares of the image -> pixels
            self.assertAlmostEqual(value, expected, delta=1)

    def test_large_page_is_sent_in_strips_and_boxes_return_to_page_position(self):
        page = self.noise()
        whole = len(base64.b64encode(__import__('cv2').imencode('.jpg', page, [1, nvidia_ocr.JPEG_QUALITY])[1]))
        self.assertGreater(whole, nvidia_ocr.INLINE_LIMIT)   # too long for one request
        found = nvidia_ocr.read(page)
        heights = [height for _key, _merge, height in self.server.calls]
        self.assertGreater(len(heights), 1)
        self.assertEqual(len(found), len(heights))
        self.assertAlmostEqual(sum(heights), 1400 + 2 * nvidia_ocr.OVERLAP * (len(heights) - 1), delta=2 * len(heights))
        top = 0.0
        for (_text, _score, x0, y0, x1, y1), height in zip(found, heights):   # the same box, one strip lower each time
            self.assertAlmostEqual(x0, 90, delta=1)
            self.assertAlmostEqual(x1, 270, delta=1)
            self.assertTrue(top + 0.2 * height <= y0 < y1 <= top + 0.8 * height + 2 * nvidia_ocr.OVERLAP, (top, y0, y1, height))
            top += height - 2 * nvidia_ocr.OVERLAP

    def test_strip_the_server_finds_too_large_is_halved(self):
        self.server.largest = 150_000
        found = nvidia_ocr.read(self.noise(700, 700))
        self.assertGreater(len(self.server.calls), 1)
        self.assertEqual(len(found), len(self.server.calls))

    def test_busy_server_is_asked_again(self):
        self.server.busy = 2
        self.assertEqual(len(nvidia_ocr.read(np.full((300, 300, 3), 255, np.uint8))), 1)
        self.assertEqual(nvidia_ocr.time.sleep.call_count, 2)

    def test_model_without_merge_levels(self):
        self.server.knows_merge = False
        page = np.full((300, 300, 3), 255, np.uint8)
        self.assertEqual(len(nvidia_ocr.read(page)), 1)
        self.assertEqual(len(nvidia_ocr.read(page)), 1)
        self.assertEqual([merge for _key, merge, _height in self.server.calls], [False, False])   # not offered again

    def test_problems_are_explained(self):
        page = np.full((300, 300, 3), 255, np.uint8)
        self.use(NVIDIA_API_KEY='wrong-key')
        with self.assertRaisesRegex(kosa_ocr.RecognitionError, 'NVIDIA API 키'):
            kosa_ocr._recognise(kosa_ocr.REMOTE, page)
        self.use(NVIDIA_API_KEY=KEY)
        self.server.busy = 99
        with self.assertRaisesRegex(nvidia_ocr.ApiError, '요청 한도'):
            nvidia_ocr.read(page)
        self.use(NVIDIA_OCR_URL='http://example.com/v1/cv/nvidia/nemotron-ocr-v2')   # the key must not travel unencrypted
        with self.assertRaisesRegex(nvidia_ocr.ApiError, 'https'):
            nvidia_ocr.read(page)
        with socket.socket() as unused:
            unused.bind(('127.0.0.1', 0))
            closed = unused.getsockname()[1]
        self.use(NVIDIA_OCR_URL=f'http://127.0.0.1:{closed}/v1/ocr')
        with self.assertRaisesRegex(nvidia_ocr.ApiError, '연결하지 못했습니다'):
            nvidia_ocr.read(page)

    def test_cut_falls_on_a_ruling_line_or_in_a_blank_gap(self):
        printed = np.full(1000, 0.08)          # text everywhere
        printed[430:434] = 0.01                 # a narrow gap
        printed[540:560] = 0.01                 # a wide gap
        self.assertTrue(540 <= nvidia_ocr._quiet_row(printed, 0, 1000, 500, 100) < 560)
        printed[470:472] = 0.8                  # a ruling line
        self.assertIn(nvidia_ocr._quiet_row(printed, 0, 1000, 500, 100), (470, 471))

    def test_box_crossed_by_a_column_line_is_cut_between_its_characters(self):
        line = kosa_ocr.Line(text='확인 2020.01.01', score=0.9, x0=100, y0=0, x1=400, y1=30, spaced=True)
        line.chars = kosa_ocr._spread_chars(line.text, line.x0, line.x1)
        self.assertEqual([char for char, _x in line.chars], list('확인2020.01.01'))
        self.assertTrue(all(100 < x < 400 for _char, x in line.chars))
        left, right = kosa_ocr._split_at(line, 180)
        self.assertEqual((left.text, right.text, left.spaced, right.spaced), ('확인', '2020.01.01', True, True))

    def test_settings_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, '.env')
            with open(path, 'w', encoding='utf-8') as out:
                out.write('# comment\nNVIDIA_API_KEY = "from-file"\nNVIDIA_OCR_URL=\nPCN_TEST_ONLY=1\nnot a setting\n')
            self.use(NVIDIA_API_KEY='already-set')
            os.environ.pop('PCN_TEST_ONLY', None)
            self.addCleanup(os.environ.pop, 'PCN_TEST_ONLY', None)
            envfile.load(path)
            envfile.load(os.path.join(folder, 'missing'))
        self.assertEqual((os.environ['NVIDIA_API_KEY'], os.environ['PCN_TEST_ONLY']), ('already-set', '1'))


@unittest.skipUnless(drawn.Image is not None and os.path.exists(drawn.FONT), 'OCR packages or the Korean font are missing')
class DrawnCertificateThroughTheHostedApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf = drawn.as_pdf(drawn.draw_pages())

    def recognise(self, answer, limit):
        self.server = StandIn()
        self.server.read_images = answer
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.enterContext(patch.dict(os.environ, {'NVIDIA_API_KEY': KEY, 'NVIDIA_OCR_URL': self.server.url,
                                                  'NVIDIA_OCR_INLINE_LIMIT': limit, 'NVIDIA_OCR_MERGE': 'word'}))
        nvidia_ocr._without_merge.clear()
        result = kosa.parse_pages(kosa_ocr.read_pdf(self.pdf))
        record = result['record']
        self.assertTrue(all(key == 'Bearer ' + KEY for key, _merge, _height in self.server.calls))
        self.assertEqual((record['name'], record['birthDate'], record['company'], record['issuedOn'], record['pages']),
                         ('홍길동', '1990-01-02', '(주)가나다', '2024-05-07', 2))
        self.assertEqual([(w['verified'], w['start'], w['end'], w['company'], w['department'], w['position'])
                          for w in record['work']],
                         [(True, '2020-01-01', '2022-12-31', '(주)가나다', '개발팀', '과장'),
                          (True, '2015-03-02', '2019-12-31', '(주)라마바', '개발팀', '대리')])
        self.assertEqual([(t['start'], t['end'], t['client'], t['page']) for t in record['tech']],
                         [('2021-01-01', '2021-12-31', '가나시청', 1), ('2020-02-03', '2020-11-30', '다라청', 1),
                          ('2019-05-01', '2019-12-31', '마바공사', 1), ('2018-01-02', '2018-06-29', '사아도서관', 2),
                          ('2016-04-01', '2017-03-31', '자차원', 2)])
        self.assertFalse([warning for warning in result['warnings'] if '열을 나누지' in warning or '날짜가' in warning],
                         result['warnings'])
        self.assertEqual((kosa.with_summary(record)['workMonths'], kosa.with_summary(record)['grade']), (94, '고급'))
        return record

    def test_word_boxes_with_their_spaces(self):
        record = self.recognise('words', '')   # the limit of NVIDIA's sample code
        self.assertGreater(len(self.server.calls), 2)   # a page does not fit into one request
        self.assertEqual([t['project'] for t in record['tech']], [
            '2021년 통합정보시스템 운영 및 유지관리 3차', '공공데이터 플랫폼 고도화 사업', '민원 포털 구축',
            '도서관 누리집 개편', '통계 분석 체계 구축'])

    def test_line_boxes_from_many_small_strips(self):
        record = self.recognise('lines', '60000')
        self.assertGreater(len(self.server.calls), 8)   # several strips for each page
        # The stand-in passes on what the local model reads, which has no word spaces.
        self.assertEqual([kosa.squash(t['project']) for t in record['tech']], [
            '2021년통합정보시스템운영및유지관리3차', '공공데이터플랫폼고도화사업', '민원포털구축', '도서관누리집개편', '통계분석체계구축'])


if __name__ == '__main__':
    unittest.main()
