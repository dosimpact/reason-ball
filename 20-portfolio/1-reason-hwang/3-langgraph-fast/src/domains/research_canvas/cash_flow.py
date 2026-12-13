"""Point-in-time US GAAP consolidated cash flows. No issuer-specific mappings."""

import itertools
import math
import re
from datetime import date, timedelta

from bs4 import BeautifulSoup
from lxml import etree

from .data import ResearchCanvasDataError, read_sec_json, read_source, sec_symbols

TAGS = {
    "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "sales": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "sbc": ("ShareBasedCompensation",),
}
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value="


def treasury(as_of):
    for year in (int(as_of[:4]), int(as_of[:4]) - 1):
        url = TREASURY + str(year)
        data = etree.fromstring(
            read_source(url).encode(),
            parser=etree.XMLParser(resolve_entities=False, no_network=True),
        )
        rows = [
            (node.findtext("{*}NEW_DATE", "")[:10], node.findtext("{*}BC_10YEAR"))
            for node in data.findall(".//{*}properties")
        ]
        valid = [
            (day, float(rate))
            for day, rate in rows
            if day and day <= as_of and rate and math.isfinite(float(rate))
        ]
        if valid:
            day, rate = max(valid)
            return day, rate, url
    raise ResearchCanvasDataError("미 국채 기준일 누락")


def duration(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def facts_by_period(facts, tag, cutoff, unit="USD"):
    result = {}
    for row in facts.get(tag, {}).get("units", {}).get(unit, []):
        if (
            row["form"] not in ("10-Q", "10-K", "10-Q/A", "10-K/A")
            or not row["end"] <= row["filed"] <= cutoff
        ):
            continue
        if not math.isfinite(row["val"]):
            continue
        key = (row.get("start"), row["end"])
        old = result.get(key)
        if not old or (row["filed"], row["accn"]) > (old["filed"], old["accn"]):
            result[key] = row
    return result


def standalone(series):
    quarters = {}
    for (start, end), row in sorted(series.items()):
        if not start:
            continue
        options = (
            [None]
            if 78 <= duration(start, end) <= 100
            else [
                r
                for (s, e), r in series.items()
                if s == start
                and 78 <= duration(e, end) - 1 <= 100
                and duration(start, end) <= 380
            ]
        )
        if len(options) != 1:
            continue
        prior = options[0]
        beginning = (
            (date.fromisoformat(prior["end"]) + timedelta(days=1)).isoformat()
            if prior
            else start
        )
        key = beginning, end
        value = row["val"] - (prior["val"] if prior else 0)
        prev = quarters.get(key)
        if prev and prev[0] != value:
            quarters[key] = (None, [])
        elif not prev or not prior:
            quarters[key] = (value, [row, prior] if prior else [row])
    return quarters


def verify_inline(html, checks):
    doc = BeautifulSoup(re.sub(r"^\s*<\?xml.*?\?>", "", html), "lxml")
    contexts = {}
    for c in doc.find_all("xbrli:context"):
        if c.find(["xbrldi:explicitmember", "xbrldi:typedmember"]):
            continue
        contexts[c.get("id")] = tuple(
            n.get_text(strip=True)
            for n in c.find_all(["xbrli:startdate", "xbrli:enddate"])
        )
    units = {
        u.get("id")
        for u in doc.find_all("xbrli:unit")
        if u.get_text(strip=True).upper().split(":")[-1] == "USD"
    }
    result = {}
    for tag, row in checks.items():
        values = set()
        for n in doc.find_all("ix:nonfraction", attrs={"name": "us-gaap:" + tag}):
            if n.get("unitref") not in units or contexts.get(n.get("contextref")) != (
                row["start"],
                row["end"],
            ):
                continue
            try:
                values.add(
                    float(n.get_text(strip=True).replace(",", ""))
                    * 10 ** int(n.get("scale", 0))
                    * (-1 if n.get("sign") == "-" else 1)
                )
            except (ValueError, OverflowError):
                continue
        result[tag] = (
            "미확인" if not values else "일치" if values == {row["val"]} else "충돌"
        )
    return result


def load_company(symbol, cutoff, fetch):
    cik = next((s["cik"] for s in sec_symbols() if s["ticker"] == symbol), None)
    if not cik:
        raise ResearchCanvasDataError("SEC 티커 미확인")
    root = "https://data.sec.gov/"
    link = f"{root}api/xbrl/companyfacts/CIK{cik}.json"
    info = fetch(read_sec_json, f"{root}submissions/CIK{cik}.json")
    facts = fetch(read_sec_json, link)["facts"]["us-gaap"]
    recent = info["filings"]["recent"]
    urls = {
        a: f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-', '')}/{doc}"
        for a, doc in zip(
            recent["accessionNumber"], recent["primaryDocument"], strict=True
        )
        if re.fullmatch(r"\d{10}-\d{2}-\d{6}", a)
        and re.fullmatch(r"[\w.-]+\.html?", doc)
    }
    metrics = {}
    checks = {}
    for key, tags in TAGS.items():
        series = {}
        if key == "capex":
            alternatives = (*tags, "PaymentsToAcquireProductiveAssets")
            capex_tag = max(
                alternatives,
                key=lambda tag: max(
                    (end for _, end in facts_by_period(facts, tag, cutoff)), default=""
                ),
            )
            tags = (capex_tag,)
        for tag in tags:
            raw = facts_by_period(facts, tag, cutoff)
            for period, pair in standalone(raw).items():
                series.setdefault(period, pair)
            if key in ("capex", "cfo") and raw:
                checks[tag] = max(
                    raw.values(),
                    key=lambda r: (
                        r["end"],
                        r["filed"],
                        -duration(r["start"], r["end"]),
                    ),
                )
        metrics[key] = series
    rows = []
    for period in sorted(metrics["cfo"])[-10:]:
        cells = {k: m.get(period, (None, [])) for k, m in metrics.items()}
        row = {k: v for k, (v, _) in cells.items()}
        refs = [r for _, (_, sources) in cells.items() for r in sources]
        if row["cfo"] is None or row["capex"] is None or row["capex"] < 0 or not refs:
            continue
        row["fcf"] = row["cfo"] - row["capex"]
        row["margin"] = (
            100 * row["fcf"] / row["sales"]
            if row["sales"] and row["sales"] > 0
            else None
        )
        rows.append(
            dict(
                row,
                start=period[0],
                end=period[1],
                filed=max(r["filed"] for r in refs),
                links=sorted({urls.get(r["accn"], link) for r in refs}),
            )
        )
    if not rows:
        raise ResearchCanvasDataError("동일 기간 USD 영업현금흐름과 현금 설비투자 누락")
    end = rows[-1]["end"]

    def latest(tag):
        return facts_by_period(facts, tag, cutoff).get((None, end), {}).get("val")

    shares = (
        facts_by_period(
            facts, "WeightedAverageNumberOfDilutedSharesOutstanding", cutoff, "shares"
        )
        .get((rows[-1]["start"], end), {})
        .get("val")
    )
    debt = latest("LongTermDebt")
    if (
        debt is None
        and latest("LongTermDebtNoncurrent") is not None
        and latest("LongTermDebtCurrent") is not None
    ):
        debt = latest("LongTermDebtNoncurrent") + latest("LongTermDebtCurrent")
    short = latest("ShortTermBorrowings")
    cash = latest("CashAndCashEquivalentsAtCarryingValue")
    audit = {k: "미확인" for k in checks}
    if checks and len({r["accn"] for r in checks.values()}) == 1:
        url = urls.get(next(iter(checks.values()))["accn"])
        if url:
            try:
                audit = verify_inline(fetch(read_source, url, sec=True), checks)
            except ResearchCanvasDataError:
                pass
    latest_end = max(
        (
            day
            for day, form, filed in zip(
                recent["reportDate"], recent["form"], recent["filingDate"], strict=True
            )
            if form in ("10-Q", "10-K", "10-Q/A", "10-K/A") and filed <= cutoff
        ),
        default=end,
    )
    return {
        "symbol": symbol,
        "sector": info.get("sic"),
        "capex_tag": capex_tag,
        "rows": rows,
        "shares": shares,
        "debt": debt,
        "short": short,
        "cash": cash,
        "audit": audit,
        "link": link,
        "stale": latest_end > end or duration(end, cutoff) > 155,
    }


def continuous(rows):
    return len(rows) == 4 and all(
        duration(a["end"], b["start"]) == 2 for a, b in itertools.pairwise(rows)
    )


def millions(value):
    return "미확인" if value is None else f"{value / 1e6:,.2f}"


def compare(companies):
    periods = set.intersection(
        *({(r["start"], r["end"]) for r in c["rows"]} for c in companies)
    )
    common = sorted(periods)[-4:]
    lines = []
    table = []
    for c in companies:
        audit = " · ".join(
            f"{label} {c['audit'].get(c['capex_tag'] if key == 'capex' else TAGS[key][0], '미확인')}"
            for key, label in [("cfo", "CFO"), ("capex", "CapEx")]
        )
        if c["capex_tag"] != "PaymentsToAcquirePropertyPlantAndEquipment":
            lines.append(
                c["symbol"]
                + " · 유형자산 단독 지출 대신 생산자산 취득 현금을 사용한 대용치. 범위 차이로 마진 순위 비교 제외."
            )
        sector = c["sector"] or "미확인"
        lines.append(
            f"{c['symbol']} · SEC SIC {sector} · 최신 누적/분기 원문 대조 {audit}"
            + (" · 최신 공시 반영 미확인" if c["stale"] else "")
        )
        selected = [r for r in c["rows"] if (r["start"], r["end"]) in common]
        if not continuous(selected):
            lines.append(
                "공통 연속 4분기 부족. 개별 최신 분기만 표시하며 직접 비교하지 않습니다."
            )
            selected = c["rows"][-4:]
        for r in selected:
            table.append(
                [
                    c["symbol"],
                    r["start"] + " ~ " + r["end"],
                    r["filed"],
                    *[millions(r[k]) for k in ("sales", "cfo", "capex", "fcf", "sbc")],
                    "미확인" if r["margin"] is None else f"{r['margin']:.2f}%",
                    r["links"],
                ]
            )
        if continuous(selected):
            if all(r["sales"] and r["sales"] > 0 for r in selected):
                revenue = sum(r["sales"] for r in selected)
                cash = sum(r["fcf"] for r in selected)
                lines.append(
                    f"{c['symbol']} · {selected[0]['start']} ~ {selected[-1]['end']} TTM FCF 마진 {100 * cash / revenue:.2f}% = {millions(cash)} / {millions(revenue)} (USD 백만)."
                )

            def delta(k, selected=selected):
                return selected[-1][k] - selected[0][k]

            lines.append(
                f"{c['symbol']} 첫 분기 대비 마지막 분기 변화(USD 백만) · 영업현금 {millions(delta('cfo'))} − 설비투자 변화 {millions(delta('capex'))} = FCF 변화 {millions(delta('fcf'))}."
            )
    if len(companies) > 1:
        lines.append(
            "연결 기준 · SIC 일치도 사업부 동질성을 보장하지 않습니다. 부문별 현금흐름이 없어 전사 수치를 특정 사업에 귀속하거나 배수에 대입하지 않습니다."
        )
    lines.append(
        "반증 점검 · 설비투자가 늘어도 영업현금 증가가 더 크면 FCF는 개선됩니다. AI 투자액은 총 설비투자로 식별할 수 없습니다. 계절성·운전자본과 리스 전환도 확인하세요."
    )
    return table, lines


def scenarios(c, bar):
    from .valuation import ValuationRequest, value_scenario

    rows = c["rows"][-4:]
    prior = c["rows"][-8:-4]
    if not continuous(rows) or not all(r["sales"] and r["sales"] > 0 for r in rows):
        return [], ["연속 4분기 또는 매출 부족 · 평가 보류"]
    total = sum(r["fcf"] for r in rows)
    revenue = sum(r["sales"] for r in rows)
    notes = [
        f"{c['symbol']} {rows[-1]['end']} TTM FCF {millions(total)}백만 USD · 마진 {100 * total / revenue:.2f}%."
    ]
    if total <= 0:
        notes.append(
            "비양수 FCF에서 성장률 역산은 불가능합니다. 정상화 여부가 핵심이며 현재 저평가로 단정할 수 없습니다."
        )
    if (
        c["stale"]
        or "충돌" in c["audit"].values()
        or not c["shares"]
        or c["debt"] is None
        or c["cash"] is None
    ):
        return [], notes + [
            "공시 시차·충돌 또는 부채/현금/주식 수 미확인으로 계산 보류"
        ]
    base = total
    if total <= 0:
        if continuous(prior) and duration(prior[-1]["end"], rows[0]["start"]) == 2:
            base = sum(r["fcf"] for r in prior)
        if base > 0:
            notes.append(
                f"정상화 가정 · 직전 비교 TTM({prior[-1]['end']}) FCF {millions(base)}백만 USD로 즉시 회복."
            )
        else:
            base = revenue * 0.01
            notes.append(
                "과거 양수 기준 부족 · 매출의 1%를 가상 정상화 출발값으로 사용."
            )
    debt = c["debt"] + (c["short"] or 0) - c["cash"]
    notes.append(
        f"순부채(백만 USD) = 장기부채(유동 포함) {millions(c['debt'])} + 단기차입 {millions(c['short'])} − 현금 {millions(c['cash'])} = {millions(debt)}. 분기 희석 가중평균 {millions(c['shares'])}백만 주를 기말 주식 수로 가정."
    )
    notes.append(
        "모형 가정 · 세후 순이자 조정 0으로 FCF를 FCFF 대용으로 사용. 미확인 단기차입·리스부채·비지배지분은 미반영. 주식보상은 현금 유입이 아니며 추가 희석 위험이 있습니다."
    )
    common = {
        "fcff": base,
        "shares": c["shares"],
        "net_debt": debt,
        "years": 5,
        "terminal_growth_pct": 2,
        "discount_pct": 10,
    }
    models = []
    source = (
        f"{c['symbol']} SEC {rows[-1]['end']} · "
        + ("정상화 " if total <= 0 else "TTM ")
        + "FCF 대용 · 가상 할인율·성장률"
    )
    for title, growth in (("약세", -5), ("기준", 5), ("강세", 15)):
        args = ValuationRequest(method="fcff_dcf", growth_pct=growth, **common)
        payload = value_scenario(args)
        if payload["status"] != "ready":
            continue
        models.append(
            dict(
                payload,
                title=title + " · FCFF 대용",
                inputs=args.model_dump(exclude_none=True),
                source=source,
            )
        )
        value = payload["rows"][0]["value"]
        notes.append(
            f"초기 {title} · 5년 성장 {growth}% / WACC 10% / 영구 2% → {value:.2f} USD/주"
            + (f" ({100 * (value / bar['close'] - 1):+.1f}% vs 종가)" if bar else "")
        )
        if bar and title == "기준":
            required = (
                (bar["close"] * c["shares"] + debt)
                * base
                / payload["rows"][0]["enterpriseValue"]
            )
            notes.append(
                f"기준 가정에서 종가를 설명할 출발 FCFF {millions(required)}백만 USD · TTM 매출 대비 요구 마진 {100 * required / revenue:.2f}%."
            )
    if bar and total > 0:
        reverse = value_scenario(
            ValuationRequest(method="reverse_dcf", price=bar["close"], **common)
        )
        notes.append(reverse["summary"])
    notes.append(
        "다음 실적에서 영업현금 회복이 설비투자를 못 따라가거나 희석이 커지면 정상화 가설을 재검토하세요."
    )
    return models, notes
