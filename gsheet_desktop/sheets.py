import json
from collections.abc import Callable
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen


API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
HttpGet = Callable[[str, dict[str, str]], dict]
HttpPut = Callable[[str, dict[str, str], dict], dict]
HttpPost = Callable[[str, dict[str, str], dict], dict]


class SheetsError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        # 원본 예외에는 시트 주소가 들어갈 수 있어 화면에는 분류와 안전한 설명만 전달한다.
        super().__init__(kind)
        self.kind = kind
        self.detail = detail


def a1(tab: str, cells: str) -> str:
    # A1 표기에서 '탭 이름'!A2:E는 2행부터 마지막 행까지 A~E열을 뜻한다.
    # 공백이나 작은따옴표도 탭 이름의 일부로 읽히도록 인용한다.
    escaped = tab.replace("'", "''")
    return f"'{escaped}'!{cells}"


def batch_get_url(spreadsheet_id: str, ranges: list[str]) -> str:
    # 파일을 가리키는 ID는 경로에 넣고, 읽을 범위마다 ranges를 반복한다.
    # 표시된 값을 행 단위로 받으면 시트에 보이는 날짜와 시간 모양도 유지된다.
    query = urlencode({
        "ranges": ranges,
        "valueRenderOption": "FORMATTED_VALUE",
        "majorDimension": "ROWS",
    }, doseq=True)
    return f"{API_URL}/{quote(spreadsheet_id, safe='')}/values:batchGet?{query}"


def parse_batch(data: dict, count: int) -> list[list[list[str]]]:
    # 응답 순서로 현황과 명단을 구별하므로 하나라도 빠지면 전체 결과를 버린다.
    ranges = data.get("valueRanges") if isinstance(data, dict) else None
    if not isinstance(ranges, list) or len(ranges) != count:
        raise SheetsError("other")
    result = []
    for entry in ranges:
        if not isinstance(entry, dict):
            raise SheetsError("other")
        # 범위가 통째로 비어 있을 때는 구글이 values 항목을 생략한다.
        rows = entry.get("values", [])
        if not isinstance(rows, list) or not all(isinstance(row, list) for row in rows):
            raise SheetsError("other")
        result.append([[str(cell) for cell in row] for row in rows])
    return result


def batch_get(http_get: HttpGet, token: str, spreadsheet_id: str,
              ranges: list[str]) -> list[list[list[str]]]:
    # 여러 범위를 한 번의 GET으로 읽는다. 접근 토큰은 주소에 남기지 않는다.
    url = batch_get_url(spreadsheet_id, ranges)
    data = http_get(url, {"Authorization": f"Bearer {token}"})
    return parse_batch(data, len(ranges))


def values_update_url(spreadsheet_id: str, range_a1: str, input_option: str) -> str:
    # 쓰기는 범위를 경로에 넣으므로 탭 이름과 기호까지 한 덩어리로 인코딩한다.
    path = f"{quote(spreadsheet_id, safe='')}/values/{quote(range_a1, safe='')}"
    return f"{API_URL}/{path}?{urlencode({'valueInputOption': input_option})}"


def update_values(http_put: HttpPut, token: str, spreadsheet_id: str, range_a1: str,
                  rows: list[list[str]], input_option: str = "USER_ENTERED") -> None:
    # values.update는 지정한 칸의 값만 바꾼다. USER_ENTERED는 직접 입력하듯
    # 날짜 등을 해석하고 RAW는 '='로 시작하는 이유도 글자 그대로 저장한다.
    url = values_update_url(spreadsheet_id, range_a1, input_option)
    http_put(url, {"Authorization": f"Bearer {token}"}, {"values": rows})


def values_append_url(spreadsheet_id: str, range_a1: str) -> str:
    # 새 줄의 번호를 직접 고르면 다른 사람의 기록과 겹칠 수 있다. append로
    # 표 끝에 줄을 삽입하고 시각과 ID가 날짜나 숫자로 변환되지 않게 한다.
    path = f"{quote(spreadsheet_id, safe='')}/values/{quote(range_a1, safe='')}:append"
    return f"{API_URL}/{path}?valueInputOption=RAW&insertDataOption=INSERT_ROWS"


def append_values(http_post: HttpPost, token: str, spreadsheet_id: str, range_a1: str,
                  rows: list[list[str]]) -> None:
    url = values_append_url(spreadsheet_id, range_a1)
    http_post(url, {"Authorization": f"Bearer {token}"}, {"values": rows})


def _http_error(error: HTTPError, url: str, headers: dict[str, str]) -> SheetsError:
    kinds = {400: "bad_range", 401: "auth", 403: "forbidden", 404: "not_found", 429: "rate_limited"}
    kind = kinds.get(error.code, "other")
    if kind == "other":
        return SheetsError(kind, f"HTTP {error.code}")
    if error.code not in (400, 403, 404):
        return SheetsError(kind)

    try:
        message = json.load(error)["error"]["message"]
    except (ValueError, KeyError, TypeError, OSError, HTTPException):
        return SheetsError(kind)
    if not isinstance(message, str):
        return SheetsError(kind)

    # 구글이 오류 설명에 요청 값을 되풀이했더라도 ID와 토큰은 노출하지 않는다.
    token = headers.get("Authorization", "").removeprefix("Bearer ")
    sheet_id = urlsplit(url).path.partition("/spreadsheets/")[2].partition("/")[0]
    for value in (token, sheet_id, unquote(sheet_id)):
        if value:
            message = message.replace(value, "…")
    return SheetsError(kind, message[:200])


def get_json(url: str, headers: dict[str, str]) -> dict:
    return _request_json(Request(url, method="GET"), headers)


def put_json(url: str, headers: dict[str, str], body: dict) -> dict:
    return _send_json("PUT", url, headers, body)


def post_json(url: str, headers: dict[str, str], body: dict) -> dict:
    return _send_json("POST", url, headers, body)


def _send_json(method: str, url: str, headers: dict[str, str], body: dict) -> dict:
    request = Request(url, data=json.dumps(body).encode("utf-8"), method=method)
    request.add_header("Content-Type", "application/json")
    return _request_json(request, headers)


def _request_json(request: Request, headers: dict[str, str]) -> dict:
    for name, value in headers.items():
        # 다른 주소로 리디렉션되더라도 인증 헤더가 따라가지 않게 한다.
        request.add_unredirected_header(name, value)
    try:
        with urlopen(request, timeout=15) as response:
            data = json.load(response)
    except HTTPError as error:
        with error:
            raise _http_error(error, request.full_url, headers) from None
    except (OSError, HTTPException):
        raise SheetsError("network") from None
    except ValueError:
        raise SheetsError("other") from None
    if not isinstance(data, dict):
        raise SheetsError("other")
    return data
