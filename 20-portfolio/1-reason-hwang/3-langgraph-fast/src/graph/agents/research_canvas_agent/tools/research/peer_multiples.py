"""Compute peer P/S only from comparable, point-in-time verified inputs."""

import asyncio
import math
import re
from datetime import date, timedelta
from urllib.parse import quote, urlsplit

from domains.research_canvas.data import ResearchCanvasDataError
from graph.shared.tools.yahoo_finance import PriceProviderError

from ...schemas import ClosingPriceQuery

_COMPANYFACTS = re.compile(r"/api/xbrl/companyfacts/CIK(\d{10})\.json")
_SHARE_BASES = {"cover", "coverClassSum", "balanceSheet"}


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 < value <= 1e18


def _sec_path(url):
    if not isinstance(url, str):
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.query or parsed.fragment:
        return None
    return parsed.netloc, parsed.path


def _issuer(company):
    source = _sec_path(company.get("link"))
    if (
        source
        and source[0] == "data.sec.gov"
        and (match := _COMPANYFACTS.fullmatch(source[1]))
    ):
        return str(int(match[1]))
    return None


def _filing(url, issuer):
    source = _sec_path(url)
    return bool(
        source
        and source[0] == "www.sec.gov"
        and re.fullmatch(
            rf"/Archives/edgar/data/{issuer}/\d{{18}}/[\w.-]+\.html?", source[1]
        )
    )


def _same_period_rows(company, target):
    keys = {(row["start"], row["end"]) for row in target}
    rows = [
        row for row in company.get("rows", ()) if (row["start"], row["end"]) in keys
    ]
    return sorted(rows, key=lambda row: row["end"])


def _eligible(company, target, as_of, *, exact_share_date):
    issuer = _issuer(company)
    if not issuer:
        return None, "발행사 SEC 원자료 미확인"
    if company.get("currency", "USD") != "USD":
        return None, "종가와 같은 USD 매출 자료 미확인"
    if company.get("stale") or "충돌" in company.get("audit", {}).values():
        return None, "최신 공시가 누락됐거나 원문 대조 충돌이 남아 있습니다"
    if len(target) != 4:
        return None, "공통 4분기 부족"
    try:
        rows = _same_period_rows(company, target)
        period_dates = [
            (date.fromisoformat(r["start"]), date.fromisoformat(r["end"])) for r in rows
        ]
        if (
            len(rows) != 4
            or any(
                not 78 <= (end - start).days + 1 <= 100 for start, end in period_dates
            )
            or any(
                period_dates[i][1] + timedelta(days=1) != period_dates[i + 1][0]
                for i in range(3)
            )
        ):
            return None, "대상 기업과 정확히 같은 연속 4개 분기의 매출 미확인"
        for row, (_, end) in zip(rows, period_dates, strict=True):
            if not end <= date.fromisoformat(row["filed"]) <= as_of:
                return None, "종가 기준일에 이용할 수 있었던 동일 기간 매출 미확인"
            if (
                row.get("unit", "USD") != "USD"
                or not _positive(row["sales"])
                or not any(_filing(url, issuer) for url in row.get("links", ()))
            ):
                return None, "공시 원문이 연결된 동일 기간 USD 매출 미확인"
        basis = company.get("share_basis")
        if not (
            isinstance(basis, dict)
            and basis.get("basis") in _SHARE_BASES
            and _positive(basis.get("shares"))
            and _filing(basis.get("url"), issuer)
        ):
            return (
                None,
                "공시 기준일의 발행유통 보통주 수 미확인 · 기간 가중 희석 주식 수는 대용하지 않습니다",
            )
        share_date = date.fromisoformat(basis["asOf"])
        filed = date.fromisoformat(basis["filed"])
        if not period_dates[-1][1] <= share_date <= filed <= as_of:
            return None, "가격 기준일까지 제출된 발행유통 보통주 수 미확인"
        if exact_share_date and share_date != as_of:
            return (
                None,
                f"종가 당일 발행유통 보통주 수 미확인 · 최근 공시 주식 수 기준일 {share_date}",
            )
    except (KeyError, TypeError, ValueError):
        return None, "공시 관측일 또는 자료 형식 미확인"
    return (rows, basis), None


def _close(bar, as_of):
    return (
        bar.get("time") == as_of.isoformat()
        and _positive(bar.get("close"))
        and not (
            bar.get("partial") or bar.get("is_partial") or bar.get("complete") is False
        )
    )


async def _peer_close(read, symbol, as_of):
    try:
        snapshot = await asyncio.wait_for(
            read(ClosingPriceQuery(ticker=symbol, count=2)), timeout=4
        )
        if (
            snapshot.get("error")
            or snapshot.get("symbol", "").upper() != symbol
            or (
                snapshot.get("currency") != "USD"
                or snapshot.get("auto_adjust") is not False
            )
        ):
            return None, "동일 티커의 USD 미조정 종가 미확인"
        bar = snapshot["bars"][-1]
        if not _close(bar, as_of):
            return None, f"{as_of} 동일 거래일의 완료 종가 미확인"
        return bar["close"], None
    except (
        TimeoutError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        ResearchCanvasDataError,
        PriceProviderError,
    ):
        return None, "동일 거래일 종가 조회 실패"


def _verified_note(company, share_data, price, as_of):
    rows, shares = share_data
    symbol = company["symbol"]
    period = f"{rows[0]['start']}~{rows[-1]['end']}"
    sales = sum(row["sales"] for row in rows)
    market_cap = price * shares["shares"]
    ratio = market_cap / sales
    title = (
        f"{symbol} P/S {ratio:,.3f}배 · {as_of} 완료 미조정 종가 {price:,.2f} USD/주 × "
        f"{shares['asOf']} 공시 발행유통 보통주 {shares['shares']:,.0f}주 "
        f"(제출 {shares['filed']}) = 시가총액 {market_cap / 1e6:,.2f}백만 USD. "
        f"공통 TTM 매출 {sales / 1e6:,.2f}백만 USD ({period})."
    )
    sources = [
        [
            f"{symbol} {as_of} 완료 종가",
            f"https://finance.yahoo.com/quote/{quote(symbol, safe='')}/history/",
        ],
        [f"{symbol} {shares['asOf']} 공시 보통주", shares["url"]],
        [f"{symbol} 공통 4분기 매출 원자료", company["link"]],
    ]
    return title, sources, ratio


async def peer_multiples(companies, primary_bar, read, *, exact_share_date=False):
    """Compare P/S on the caller's verified USD raw primary-bar date; two peer reads maximum."""
    if len(companies) < 2:
        return ["동종사 P/S 비교 보류 · 검증할 비교 기업의 공시 자료가 부족합니다."], []
    try:
        as_of = date.fromisoformat(primary_bar["time"])
    except (TypeError, KeyError, ValueError):
        return ["동종사 P/S 비교 보류 · 대상 기업의 완료 종가 기준일 미확인."], []
    if not _close(primary_bar, as_of):
        return ["동종사 P/S 비교 보류 · 대상 기업의 유효한 완료 종가 미확인."], []

    primary = companies[0]
    target = sorted(primary.get("rows", ()), key=lambda row: row.get("end", ""))[-4:]
    base, failure = _eligible(primary, target, as_of, exact_share_date=exact_share_date)
    if base is None:
        return [f"동종사 P/S 비교 보류 · {primary['symbol']} {failure}."], []

    proof = []
    reasons = []
    for candidate in companies[1:3]:
        share_data, failure = _eligible(
            candidate, target, as_of, exact_share_date=exact_share_date
        )
        if share_data is None:
            reasons.append(f"{candidate['symbol']} P/S 보류 · {failure}.")
        else:
            proof.append((candidate, share_data))
    prices = await asyncio.gather(
        *(_peer_close(read, c["symbol"], as_of) for c, _ in proof)
    )
    notes, sources, ratios = [], [], []
    for (candidate, share_data), (price, failure) in zip(proof, prices, strict=True):
        if price is None:
            reasons.append(f"{candidate['symbol']} P/S 보류 · {failure}.")
            continue
        note, links, ratio = _verified_note(candidate, share_data, price, as_of)
        notes.append(note)
        ratios.append((candidate["symbol"], ratio))
        sources.extend(links)
    if not notes:
        return [
            "동종사 P/S 비교 보류 · 동일 기준을 모두 충족한 비교 기업이 없습니다.",
            *reasons,
        ], []
    base_note, base_links, primary_ps = _verified_note(
        primary, base, primary_bar["close"], as_of
    )
    scope = (
        "가격과 공시 보통주 수는 동일 거래일 기준입니다."
        if exact_share_date
        else "가격은 같은 날 기준입니다. 주식 수는 그날까지 제출된 가장 최근 확인 공시 기준이며, 종가 당일 유통 주식 수와 차이가 날 수 있습니다."
    )
    return [
        base_note,
        *notes,
        *reasons,
        *(
            f"{primary['symbol']}의 매출 1달러당 시가총액은 {symbol} 대비 {(primary_ps / ratio - 1) * 100:+.1f}%입니다. "
            "매출 총액·순액 인식과 사업별 이익률이 다르면 같은 매출의 현금 가치도 달라지므로 이 격차를 적정가 상승 여력으로 해석하지 않습니다."
            for symbol, ratio in ratios
        ),
        scope + " P/S 차이는 사업 구성·성장·수익성 차이와 함께 해석합니다.",
    ], base_links + sources
