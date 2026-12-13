import json

import httpx
import pytest
from graph_checks import collect_graph_references, graph_checks

URL = "https://www.sec.gov/Archives/edgar/data/12/000000001224000001/sample.htm"
QUOTE = "Our product provides cooling for data centers."


def _document(quote=QUOTE, filed="2024-05-01", url=URL, label="AI 문맥 미확인"):
    keys = [
        "기업",
        "언급 주제",
        "공시",
        "회계 기간 종료일",
        "근거 범위",
        "원문 발췌",
        "출처",
    ]
    rows = [
        [
            "Sample Inc.  (SMPL)",
            "냉각",
            f"10-Q · {filed} 제출",
            "2024-03-31",
            label,
            quote,
            url,
        ],
        [
            "Sample Inc.  (SMPL)",
            "전력",
            "10-Q · 2024-05-01 제출",
            "2024-03-31",
            "AI 문맥 미확인",
            "Power consumption is increasing in data centers.",
            URL,
        ],
    ]
    return {
        "program": "root = Table("
        + json.dumps(keys, ensure_ascii=False)
        + ","
        + json.dumps(rows, ensure_ascii=False)
        + ")"
    }


def _client():
    allowed = []

    def handler(request):
        target = str(request.url)
        allowed.append(target)
        if target == URL:
            return httpx.Response(
                200,
                text="<p>Our product provides <b>cooling</b> for data centers.</p>"
                "<p>Power consumption is increasing in data centers.</p>",
            )
        assert target == "https://data.sec.gov/submissions/CIK0000000012.json"
        return httpx.Response(
            200,
            json={
                "name": "Sample Inc.",
                "tickers": ["SMPL"],
                "filings": {
                    "recent": {
                        "accessionNumber": ["0000000012-24-000001"],
                        "filingDate": ["2024-05-01"],
                        "reportDate": ["2024-03-31"],
                        "form": ["10-Q"],
                        "primaryDocument": ["sample.htm"],
                    }
                },
            },
        )

    return httpx.Client(transport=httpx.MockTransport(handler)), allowed


@pytest.fixture
def reference(tmp_path):
    client, allowed = _client()
    with client:
        ref = collect_graph_references(8, _document(), client)
    assert len(allowed) == 2
    (tmp_path / "sec-graph-8.json").write_text(json.dumps(ref))
    return tmp_path


def test_checks_real_metadata_and_independently_extracted_quote(reference):
    checks = graph_checks(8, _document(), "요청별 EDGAR 어휘 그래프 " + URL, reference)
    assert len(checks) == 8 and all(check["pass"] for check in checks)


@pytest.mark.parametrize(
    ("change", "axis"),
    [
        ({"quote": "Our product provides cooling to Acme Inc."}, "provenance"),
        ({"filed": "2024-04-30"}, "period"),
        (
            {
                "url": "https://example.invalid/Archives/edgar/data/12/000000001224000001/sample.htm"
            },
            "provenance",
        ),
        ({"url": URL.replace("sample.htm", "unsupported.htm")}, "provenance"),
        ({"label": "AI 표현 확인"}, "fulfillment"),
    ],
)
def test_false_quote_date_source_and_ai_labels_are_detected(reference, change, axis):
    checks = graph_checks(
        8, _document(**change), "요청별 EDGAR 어휘 그래프 " + URL, reference
    )
    assert any(check["pass"] is False and check["axis"] == axis for check in checks)


def test_collector_does_not_request_noncanonical_archive_or_wrong_primary_document():
    client, asked = _client()
    with client:
        forged = "https://www.sec.gov.evil.example/Archives/edgar/data/12/000000001224000001/sample.htm"
        another_form = URL.replace("sample.htm", "other.htm")
        reference = collect_graph_references(8, _document(url=forged), client)
        wrong_primary = collect_graph_references(8, _document(url=another_form), client)
    assert asked == [
        "https://data.sec.gov/submissions/CIK0000000012.json",
        URL,
        "https://data.sec.gov/submissions/CIK0000000012.json",
        URL,
    ]
    assert list(reference["links"]) == [URL] and list(wrong_primary["links"]) == [URL]
    assert another_form in wrong_primary["errors"]


def test_sec_declared_exhibit_is_independently_verified(tmp_path):
    index = URL.replace("sample.htm", "0000000012-24-000001-index.htm")
    doc = _document()
    doc["program"] = doc["program"].replace("10-Q ·", "8-K / EX-99.1 ·")
    requests = []

    def handler(request):
        target = str(request.url)
        requests.append(target)
        if target == index:
            prefix, filename = URL.split("https://www.sec.gov", 1)[1].rsplit("/", 1)
            return httpx.Response(
                200,
                text=f'''
                <table summary="Document Format Files"><tr><td>2</td><td>Earnings Release</td>
                <td><a href="{prefix}/{filename}">{filename}</a></td><td>EX-99.1</td></tr></table>
            ''',
            )
        if target == URL:
            return httpx.Response(
                200,
                text=f"<p>{QUOTE}</p><p>Power consumption is increasing in data centers.</p>",
            )
        assert target == "https://data.sec.gov/submissions/CIK0000000012.json"
        return httpx.Response(
            200,
            json={
                "name": "Sample Inc.",
                "tickers": ["SMPL"],
                "filings": {
                    "recent": {
                        "accessionNumber": ["0000000012-24-000001"],
                        "filingDate": ["2024-05-01"],
                        "reportDate": ["2024-03-31"],
                        "form": ["8-K"],
                        "primaryDocument": ["filing.htm"],
                    }
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        ref = collect_graph_references(8, doc, client)
    assert index in requests and URL in requests
    assert ref["links"][URL]["exhibit"] == "EX-99.1"
    (tmp_path / "sec-graph-8.json").write_text(json.dumps(ref))
    answer = "요청별 EDGAR 어휘 그래프 " + URL
    assert all(check["pass"] for check in graph_checks(8, doc, answer, tmp_path))
    doc["program"] = doc["program"].replace("EX-99.1", "EX-99.2")
    assert any(
        check["axis"] == "period" and not check["pass"]
        for check in graph_checks(8, doc, answer, tmp_path)
    )


@pytest.mark.parametrize("replacement", ["Wrong Corp.  (SMPL)", "Sample Inc.  (FAKE)"])
def test_issuer_and_symbol_must_both_match(reference, replacement):
    changed = json.loads(
        json.dumps(_document()).replace("Sample Inc.  (SMPL)", replacement)
    )
    for case in (8, 9):
        if case == 9:
            (reference / "sec-graph-9.json").write_bytes(
                (reference / "sec-graph-8.json").read_bytes()
            )
        checks = graph_checks(
            case, changed, "요청별 EDGAR 어휘 그래프 " + URL, reference
        )
        assert any(c["axis"] == "provenance" and c["pass"] is False for c in checks)
