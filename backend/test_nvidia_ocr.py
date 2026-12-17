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


def frame(top, bottom, left, right):
    """Side of the white square a piece is sent on, and where on it the piece lies."""
    side = max(nvidia_ocr.FRAME, right - left + 2 * nvidia_ocr.MARGIN, bottom - top + 2 * nvidia_ocr.MARGIN)
    return side, (side - (right - left)) // 2, (side - (bottom - top)) // 2


def box(text, confidence, x0, y0, x1, y1):
    """One detection as the service returns it; the corners are shares of the image."""
    return {'text_prediction': {'text': text, 'confidence': confidence},
            'bounding_box': {'points': [{'x': x0, 'y': y0}, {'x': x1, 'y': y0}, {'x': x1, 'y': y1}, {'x': x0, 'y': y1}]}}


CANNED = [box('가나다 12', 0.9, 0.1, 0.25, 0.3, 0.75)]


def blank(height, width):
    return np.full((height, width, 3), 255, np.uint8)


def write(image, top, left, right, lines=1):
    """Stand-in for lines of text: black letters 18 pixels square and 5 apart, the lines 30 apart."""
    for line in range(lines):
        for x in range(left, right - 18, 23):
            image[top + 30 * line:top + 30 * line + 18, x:x + 18] = 0
    return image


def noise(height, width):
    return np.random.default_rng(5).integers(0, 256, (height, width, 3), dtype=np.uint8)


def two_columns(gap=(760, 840), line=True):
    """A page of two columns of text, with or without the line of a table between them."""
    image = blank(1500, 1600)
    write(image, 60, 60, gap[0], lines=46)
    write(image, 60, gap[1], 1540, lines=46)
    if line:
        image[40:1460, 800:802] = 0
    return image


class StandIn(ThreadingHTTPServer):
    """Answers like the hosted OCR; the switches reproduce what the real service can do."""
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), Handler)
        self.calls = []            # (authorization, had merge_levels, width, height) of every image received
        self.busy = 0              # answer this many requests with 429 first
        self.largest = None        # refuse request bodies longer than this with 413
        self.knows_merge = True    # False: refuse "merge_levels" with 422, as another model might
        self.read_images = ''      # 'lines' or 'words': recognise the image with the local models
        self.answer = None         # or a function of the image's width and height that gives the detections
        self.slow_first = False    # keep the first request waiting, so that later ones are answered before it
        self.lock = threading.Lock()
        self.url = f'http://127.0.0.1:{self.server_address[1]}/v1/cv/nvidia/nemotron-ocr-v2'
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, status, body, headers=()):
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
            return self.reply(401, {'detail': 'Unauthorized'})
        if server.largest is not None and len(raw) > server.largest:
            return self.reply(413, {'detail': 'Payload Too Large'})
        if server.busy > 0:
            server.busy -= 1
            return self.reply(429, {'detail': 'Too Many Requests'}, [('Retry-After', '1')])
        body = json.loads(raw)
        if 'merge_levels' in body and not server.knows_merge:
            return self.reply(422, {'detail': 'merge_levels: extra fields not permitted'})
        url = body['input'][0]['url']
        assert url.startswith('data:image/jpeg;base64,'), url[:40]
        image = cv2.imdecode(np.frombuffer(base64.b64decode(url.split(',', 1)[1]), np.uint8), cv2.IMREAD_COLOR)
        height, width = image.shape[:2]
        with server.lock:
            first = not server.calls
            server.calls.append((self.headers.get('Authorization'), 'merge_levels' in body, width, height))
        if first and server.slow_first:
            threading.Event().wait(0.4)
        found = server.answer(width, height) if server.answer else CANNED
        if server.read_images:
            with server.lock:   # one image at a time through the local models
                lines = kosa_ocr._recognise(kosa_ocr._local_engine(), image)
                if server.read_images == 'words':
                    lines = as_words(image, lines)
            found = [box(line.text, line.score, line.x0 / width, line.y0 / height, line.x1 / width, line.y1 / height)
                     for line in lines]
        self.reply(200, {'model': 'nvidia/nemotron-ocr-v2', 'data': [{'index': 0, 'text_detections': found}],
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
        self.use(NVIDIA_API_KEY=KEY, NVIDIA_OCR_URL=self.server.url, NVIDIA_OCR_INLINE_LIMIT='', NVIDIA_OCR_MERGE='word',
                 NVIDIA_OCR_TILE='', NVIDIA_OCR_PARALLEL='1')
        self.enterContext(patch.object(nvidia_ocr.time, 'sleep'))   # no real waiting between tries
        nvidia_ocr._without_merge.clear()
        self.addCleanup(nvidia_ocr._without_merge.clear)

    def use(self, **settings):
        self.enterContext(patch.dict(os.environ, settings))

    def pieces(self, image, side=nvidia_ocr.TILE_SIDE):
        return nvidia_ocr._pieces(*nvidia_ocr._print(image), side)

    def sent(self, image):
        """The pieces of a page that are sent: those with text, without the empty paper round it."""
        text, upright = nvidia_ocr._print(image)
        return [nvidia_ocr._trim(text, top, bottom, left, right)
                for top, bottom, left, right in nvidia_ocr._pieces(text, upright, nvidia_ocr.TILE_SIDE)
                if text[top:bottom, left:right].sum() >= nvidia_ocr.SPARSE]

    def canned_at(self, top, bottom, left, right):
        """Where CANNED lies on the page when it is the answer for this piece."""
        side, across, down = frame(top, bottom, left, right)
        return (left - across + 0.1 * side, top - down + 0.25 * side, left - across + 0.3 * side, top - down + 0.75 * side)

    def assert_places(self, found, pieces):
        self.assertEqual(len(found), len(pieces))
        for (text, score, *place), piece in zip(found, pieces):
            self.assertEqual((text, score), ('가나다 12', 0.9))
            for value, expected in zip(place, self.canned_at(*piece)):
                self.assertAlmostEqual(value, expected, delta=1, msg=(place, piece))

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

    def test_small_page_goes_in_one_request_on_a_white_square(self):
        image = write(blank(300, 400), 100, 60, 340, lines=2)
        found = nvidia_ocr.read(image)
        # Not enlarged by the model, and no text near the edge of what it sees.
        self.assertEqual(self.server.calls, [('Bearer ' + KEY, True, nvidia_ocr.FRAME, nvidia_ocr.FRAME)])
        (top, bottom, left, right), = self.sent(image)
        self.assertEqual((top, bottom, left), (100, 148, 60))   # the text alone, without the paper round it
        self.assert_places(found, [(top, bottom, left, right)])   # shares of the image sent -> pixels of the page

    def test_piece_larger_than_the_square_keeps_its_margin(self):
        self.use(NVIDIA_OCR_TILE='0')
        image = write(blank(900, 400), 30, 20, 380, lines=28)
        found = nvidia_ocr.read(image)
        (top, bottom, left, right), = self.sent_whole(image)
        side = bottom - top + 2 * nvidia_ocr.MARGIN
        self.assertEqual([call[2:] for call in self.server.calls], [(side, side)])
        self.assert_places(found, [(top, bottom, left, right)])

    def sent_whole(self, image):
        text, _upright = nvidia_ocr._print(image)
        return [nvidia_ocr._trim(text, 0, image.shape[0], 0, image.shape[1])]

    def test_empty_page_and_empty_pieces_are_not_sent(self):
        self.assertEqual(nvidia_ocr.read(blank(1000, 800)), [])
        self.assertEqual(self.server.calls, [])
        image = write(blank(2000, 600), 100, 60, 540, lines=3)   # text at the top of a long page only
        self.assertEqual(len(nvidia_ocr.read(image)), 1)
        self.assertEqual(len(self.server.calls), 1)

    def test_page_is_cut_along_a_column_line_and_between_lines_of_text(self):
        image = two_columns()
        text, _upright = nvidia_ocr._print(image)
        pieces = self.pieces(image)
        self.assertGreater(len(pieces), 4)
        self.assertEqual(sum((bottom - top) * (right - left) for top, bottom, left, right in pieces), 1500 * 1600)   # all of it, once
        cuts = {right for top, bottom, left, right in pieces if left == 0 and text[top:bottom].any()}
        self.assertEqual(len(cuts), 1)
        cut = cuts.pop()
        self.assertTrue(740 < cut < 840 and not text[:, cut - 3:cut + 3].any(), cut)   # in the blank that holds the line
        for top, bottom, left, right in pieces:
            self.assertLessEqual(bottom - top, nvidia_ocr.SLACK * nvidia_ocr.TILE_SIDE)
            self.assertFalse(top and text[top].any(), top)             # between two lines of text
        self.assertEqual(self.pieces(image, 0), [(0, 1500, 0, 1600)])   # tile 0: the page whole

    def test_narrow_blank_without_a_line_is_not_cut(self):
        # Two words of one cell that stand under each other in every row leave such a blank.
        narrow = two_columns(gap=(800, 810), line=False)   # 19 pixels between the last letter and the next
        text, _upright = nvidia_ocr._print(narrow)
        self.assertEqual({(left, right) for top, bottom, left, right in self.pieces(narrow) if text[top:bottom].any()}, {(0, 1600)})
        wide = two_columns(gap=(760, 840), line=False)   # a wide one is the space between two columns
        text, _upright = nvidia_ocr._print(wide)
        self.assertTrue(all(right - left < 900 for top, bottom, left, right in self.pieces(wide) if text[top:bottom].any()))

    def test_boxes_return_to_their_place_in_the_order_of_the_page(self):
        image = two_columns()
        pieces = self.sent(image)
        self.assertGreater(len(pieces), 4)
        self.assert_places(nvidia_ocr.read(image), pieces)
        self.assertEqual(sorted(call[2:] for call in self.server.calls), sorted((frame(*piece)[0],) * 2 for piece in pieces))
        self.use(NVIDIA_OCR_PARALLEL='3')   # sent side by side, the first answered last: the order is still the page's
        self.server.slow_first = True
        self.server.calls.clear()
        self.assert_places(nvidia_ocr.read(image), pieces)

    def test_piece_too_long_to_send_is_halved(self):
        self.use(NVIDIA_OCR_TILE='0', NVIDIA_OCR_INLINE_LIMIT='250000')
        found = nvidia_ocr.read(noise(1400, 600))
        self.assertGreater(len(self.server.calls), 1)
        self.assertEqual(len(found), len(self.server.calls))
        sides = [width for _key, _merge, width, _height in self.server.calls]
        self.assertLess(max(sides), 1400)                       # each is a part of the page
        middles = [(y0 + y1) / 2 for _text, _score, _x0, y0, _x1, y1 in found]
        self.assertEqual(middles, sorted(middles))              # from the top down, each in its own place
        self.assertTrue(0 < middles[0] < 700 < middles[-1] < 1400, middles)

    def test_piece_the_server_finds_too_large_is_halved(self):
        self.use(NVIDIA_OCR_TILE='0')
        self.server.largest = 400_000
        found = nvidia_ocr.read(noise(700, 700))
        self.assertGreater(len(self.server.calls), 1)
        self.assertEqual(len(found), len(self.server.calls))

    def test_busy_server_is_asked_again(self):
        self.server.busy = 2
        self.assertEqual(len(nvidia_ocr.read(write(blank(300, 300), 100, 40, 260))), 1)
        self.assertEqual(nvidia_ocr.time.sleep.call_count, 2)

    def test_model_without_merge_levels(self):
        self.server.knows_merge = False
        page = write(blank(300, 300), 100, 40, 260)
        self.assertEqual(len(nvidia_ocr.read(page)), 1)
        self.assertEqual(len(nvidia_ocr.read(page)), 1)
        self.assertEqual([merge for _key, merge, _width, _height in self.server.calls], [False, False])   # not offered again

    def test_box_that_lost_part_of_its_text_is_read_again(self):
        # The model marked the whole period and returned one of its two dates: the box is twice as wide as that needs.
        half = [box('2021.12.31', 0.79, 0.2, 0.49, 0.8, 0.52)]
        whole = [box('2021.01.01 ~ 2021.12.31', 0.9, 0.22, 0.48, 0.78, 0.52)]
        page = write(blank(300, 600), 130, 120, 480)
        self.server.answer = lambda width, height: half if len(self.server.calls) == 1 else whole
        (text, score, x0, y0, x1, y1), = nvidia_ocr.read(page)
        self.assertEqual((text, score), ('2021.01.01 ~ 2021.12.31', 0.9))
        self.assertEqual(len(self.server.calls), 2)
        self.assertTrue(100 < x0 < 140 and 460 < x1 < 500 and 120 < y0 < y1 < 180, (x0, y0, x1, y1))   # where the first box was
        self.server.answer = lambda width, height: half   # no better alone
        (text, score, *_place), = nvidia_ocr.read(page)
        self.assertEqual((text, score), ('2021.12.31', nvidia_ocr.DOUBT))   # kept, and marked for a look

    def test_problems_are_explained(self):
        page = write(blank(300, 300), 100, 40, 260)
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

    def test_box_crossed_by_a_column_line_is_cut_between_its_characters(self):
        line = kosa_ocr.Line(text='확인 2020.01.01', score=0.9, x0=100, y0=0, x1=400, y1=30, spaced=True)
        line.chars = kosa_ocr._spread_chars(line.text, line.x0, line.x1)
        self.assertEqual([char for char, _x in line.chars], list('확인2020.01.01'))
        self.assertTrue(all(100 < x < 400 for _char, x in line.chars))
        left, right = kosa_ocr._split_at(line, 180)
        self.assertEqual((left.text, right.text, left.spaced, right.spaced), ('확인', '2020.01.01', True, True))

    def test_lone_dash_does_not_lower_the_confidence_of_its_row(self):
        self.server.answer = lambda width, height: [box('~', 0.6, 0.4, 0.45, 0.45, 0.55), box('|2020.01.01', 0.9, 0.1, 0.45, 0.35, 0.55),
                                                    box('|', 0.7, 0.05, 0.45, 0.06, 0.55)]
        lines = kosa_ocr._recognise(kosa_ocr.REMOTE, write(blank(300, 600), 130, 120, 480))
        # The line of a table read as a bar is dropped as well.
        self.assertEqual(sorted((line.text, line.score) for line in lines), [('2020.01.01', 0.9), ('~', 1.0)])

    def test_box_that_runs_over_a_column_line_read_as_a_bar_is_cut_there(self):
        parts = kosa_ocr._apart('2016.04.01~2017.03.31|자차원', 644, 977, 9)
        self.assertEqual([part for part, _left, _right in parts], ['2016.04.01~2017.03.31', '자차원'])
        (_first, left, end), (_second, begin, right) = parts
        self.assertTrue(left == 644 and right == 977 and 880 < end < 901 < begin < 925, parts)   # the line is at 901
        (part, begin, end), = kosa_ocr._apart('|사원', 100, 160, 9)
        self.assertEqual((part, round(begin), end), ('사원', 117, 160))
        self.assertEqual(kosa_ocr._apart('||', 100, 160, 9), [])

    def test_settings_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, '.env')
            with open(path, 'w', encoding='utf-8') as out:
                out.write('# comment\nNVIDIA_API_KEY = "from-file"\nNVIDIA_OCR_URL=\nPCN_TEST_ONLY=1\nPCN_TEST_QUOTED="in quotes"\nnot a setting\n')
            self.use(NVIDIA_API_KEY='already-set')
            for name in ('PCN_TEST_ONLY', 'PCN_TEST_QUOTED'):
                os.environ.pop(name, None)
                self.addCleanup(os.environ.pop, name, None)
            envfile.load(path)
            envfile.load(os.path.join(folder, 'missing'))
        self.assertEqual((os.environ['NVIDIA_API_KEY'], os.environ['PCN_TEST_ONLY'], os.environ['PCN_TEST_QUOTED']),
                         ('already-set', '1', 'in quotes'))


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
        self.enterContext(patch.dict(os.environ, {
            'NVIDIA_API_KEY': KEY, 'NVIDIA_OCR_URL': self.server.url, 'NVIDIA_OCR_INLINE_LIMIT': limit,
            'NVIDIA_OCR_MERGE': 'word', 'NVIDIA_OCR_TILE': '', 'NVIDIA_OCR_PARALLEL': ''}))
        nvidia_ocr._without_merge.clear()
        result = kosa.parse_pages(kosa_ocr.read_pdf(self.pdf))
        record = result['record']
        self.assertTrue(all(call[0] == 'Bearer ' + KEY for call in self.server.calls))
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
        record = self.recognise('words', '')
        self.assertGreater(len(self.server.calls), 6)   # each page went in pieces
        projects = [t['project'] for t in record['tech']]
        self.assertEqual([kosa.squash(project) for project in projects], [
            '2021년통합정보시스템운영및유지관리3차', '공공데이터플랫폼고도화사업', '민원포털구축', '도서관누리집개편', '통계분석체계구축'])
        # Boxes of one line are joined with the spaces between them; wrapped lines as the certificate prints them.
        # (The stand-in does not find the spaces in every short line; the hosted model returns them itself.)
        self.assertEqual(projects[:2], ['2021년 통합정보시스템 운영 및 유지관리 3차', '공공데이터 플랫폼 고도화 사업'])
        self.assertIn('도서관 누리집 개편', projects)

    def test_pieces_halved_once_more_for_a_service_that_takes_little(self):
        whole = len(self.recognise('words', '').get('tech'))
        calls = len(self.server.calls)
        record = self.recognise('words', '12000')
        self.assertGreater(len(self.server.calls), calls)   # the same pages in more, smaller requests
        self.assertEqual(len(record['tech']), whole)
        self.assertEqual([kosa.squash(t['project']) for t in record['tech']], [
            '2021년통합정보시스템운영및유지관리3차', '공공데이터플랫폼고도화사업', '민원포털구축', '도서관누리집개편', '통계분석체계구축'])


if __name__ == '__main__':
    unittest.main()
