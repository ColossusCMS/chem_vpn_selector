import json
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

from gsheet_desktop.sheets import (
    API_URL, SheetsError, a1, batch_get, batch_get_url, get_json, parse_batch,
    put_json, update_values, values_update_url,
    append_values, post_json, values_append_url,
)


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.do_PUT()

    def do_PUT(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.last = (self.command, self.headers["Content-Type"], body)
        self.do_GET()

    def do_GET(self):
        status = int(self.path[1:])
        data = {"ok": True} if status == 200 else {"error": {"message": f"설명 {status}"}}
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_message(self, format, *args):
        # 각 요청의 주소 대신 테스트 결과만 출력한다.
        pass


class A1Test(unittest.TestCase):
    def test_quotes_tab(self):
        self.assertEqual(a1("시트1", "A2:E"), "'시트1'!A2:E")
    def test_escapes_single_quote(self):
        self.assertEqual(a1("팀's 현황", "A2:B"), "'팀''s 현황'!A2:B")

class BatchGetUrlTest(unittest.TestCase):
    def test_url(self):
        url = batch_get_url("SID", ["'시트1'!A2:E", "'명단'!A2:B"])
        parts = urllib.parse.urlsplit(url)
        self.assertEqual(f"{parts.scheme}://{parts.netloc}{parts.path}", f"{API_URL}/SID/values:batchGet")
        self.assertEqual(urllib.parse.parse_qsl(parts.query), [
            ("ranges", "'시트1'!A2:E"), ("ranges", "'명단'!A2:B"),
            ("valueRenderOption", "FORMATTED_VALUE"), ("majorDimension", "ROWS")])

class ParseBatchTest(unittest.TestCase):
    def test_reads_rows(self):
        data = {"valueRanges": [{"range": "x", "values": [["DEV-01", "사용 가능", "-", "-"], ["DEV-02"]]},
                                {"range": "y", "values": [["hong@example.kr", "홍길동"]]}]}
        self.assertEqual(parse_batch(data, 2), [[["DEV-01", "사용 가능", "-", "-"], ["DEV-02"]],
                                                [["hong@example.kr", "홍길동"]]])
    def test_missing_values_is_empty(self):
        self.assertEqual(parse_batch({"valueRanges": [{"range": "x"}, {"range": "y"}]}, 2), [[], []])
    def test_cells_become_strings(self):
        self.assertEqual(parse_batch({"valueRanges": [{"values": [[1, True, "a"]]}]}, 1), [[["1", "True", "a"]]])
    def test_wrong_shape(self):
        for bad in ({}, {"valueRanges": []}, {"valueRanges": [{"values": "x"}]}, {"valueRanges": [{}, {}]}):
            with self.assertRaises(SheetsError) as cm: parse_batch(bad, 1)
            self.assertEqual(cm.exception.kind, "other")

class BatchGetTest(unittest.TestCase):
    def test_sends_bearer_token(self):
        calls = []
        def http_get(url, headers):
            calls.append((url, headers)); return {"valueRanges": [{"values": [["a"]]}]}
        self.assertEqual(batch_get(http_get, "TOKEN", "SID", ["'시트1'!A2:E"]), [[["a"]]])
        self.assertEqual(calls, [(batch_get_url("SID", ["'시트1'!A2:E"]), {"Authorization": "Bearer TOKEN"})])

class GetJsonTest(unittest.TestCase):
    # setUp: 127.0.0.1의 빈 포트에 테스트용 HTTP 서버를 띄운다. 경로 "/<status>"로 요청하면
    # 그 상태 코드와 {"error": {"message": "설명 <status>"}} (200이면 {"ok": true})를 돌려준다.
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), _Handler)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def url(self, path):
        return f"http://127.0.0.1:{self.server.server_port}{path}"

    def test_ok(self):
        self.assertEqual(get_json(self.url("/200"), {}), {"ok": True})
    def test_status_mapping(self):
        cases = {401: "auth", 403: "forbidden", 404: "not_found", 400: "bad_range", 429: "rate_limited", 500: "other"}
        for status, kind in cases.items():
            with self.assertRaises(SheetsError) as cm: get_json(self.url(f"/{status}"), {})
            self.assertEqual(cm.exception.kind, kind, status)
    def test_detail(self):
        with self.assertRaises(SheetsError) as cm: get_json(self.url("/400"), {})
        self.assertEqual(cm.exception.detail, "설명 400")
        with self.assertRaises(SheetsError) as cm: get_json(self.url("/500"), {})
        self.assertEqual(cm.exception.detail, "HTTP 500")
    def test_connection_refused_is_network(self):
        self.server.shutdown(); self.server.server_close()
        with self.assertRaises(SheetsError) as cm: get_json(self.url("/200"), {})
        self.assertEqual(cm.exception.kind, "network")

    def test_post_sends_json_body(self):
        self.assertEqual(post_json(self.url("/200"), {}, {"values": [["가"]]}), {"ok": True})
        self.assertEqual(self.server.last, ("POST", "application/json", {"values": [["가"]]}))

    def test_put_sends_json_body(self):
        self.assertEqual(put_json(self.url("/200"), {}, {"values": [["가"]]}), {"ok": True})
        self.assertEqual(self.server.last, ("PUT", "application/json", {"values": [["가"]]}))

    def test_put_status_mapping(self):
        for status, kind in {401: "auth", 403: "forbidden", 400: "bad_range", 500: "other"}.items():
            with self.assertRaises(SheetsError) as cm: put_json(self.url(f"/{status}"), {}, {})
            self.assertEqual(cm.exception.kind, kind, status)


class UpdateTest(unittest.TestCase):
    def test_append_url(self):
        parts = urllib.parse.urlsplit(values_append_url("SID", "'알림'!A:H"))
        self.assertEqual(urllib.parse.unquote(parts.path), "/v4/spreadsheets/SID/values/'알림'!A:H:append")
        self.assertTrue(parts.path.endswith(":append"))
        self.assertEqual(urllib.parse.parse_qsl(parts.query), [("valueInputOption", "RAW"), ("insertDataOption", "INSERT_ROWS")])
    def test_append_values_sends_rows(self):
        calls = []
        def http_post(url, headers, body):
            calls.append((url, headers, body)); return {}
        self.assertIsNone(append_values(http_post, "TOKEN", "SID", "'알림'!A:H", [["a", "b"]]))
        self.assertEqual(calls, [(values_append_url("SID", "'알림'!A:H"), {"Authorization": "Bearer TOKEN"}, {"values": [["a", "b"]]})])

    def test_url(self):
        parts = urllib.parse.urlsplit(values_update_url("SID", "'시트1'!B3:D3", "USER_ENTERED"))
        self.assertEqual(urllib.parse.unquote(parts.path), "/v4/spreadsheets/SID/values/'시트1'!B3:D3")
        self.assertNotIn("!", parts.path)
        self.assertEqual(parts.query, "valueInputOption=USER_ENTERED")

    def test_update_values_sends_rows(self):
        calls = []
        def http_put(url, headers, body):
            calls.append((url, headers, body)); return {}
        self.assertIsNone(update_values(http_put, "TOKEN", "SID", "'시트1'!E4", [["DB 점검"]], "RAW"))
        self.assertEqual(calls, [(values_update_url("SID", "'시트1'!E4", "RAW"),
                                  {"Authorization": "Bearer TOKEN"}, {"values": [["DB 점검"]]})])
