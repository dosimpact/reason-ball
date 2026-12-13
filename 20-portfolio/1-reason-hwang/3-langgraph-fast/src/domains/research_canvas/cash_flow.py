"""Point-in-time US GAAP consolidated cash flows. No issuer-specific mappings."""

import itertools
import math
import re
from datetime import date, timedelta
from xml.etree import ElementTree as etree

from bs4 import BeautifulSoup

from .data import ResearchCanvasDataError, read_sec_json, read_source, sec_symbols

TAGS = {
    "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "sales": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "inventory": ("IncreaseDecreaseInInventories",),
    "receivables": ("IncreaseDecreaseInAccountsReceivable",),
    "payables": ("IncreaseDecreaseInAccountsPayable",),
    "sbc": ("ShareBasedCompensation",),
}
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value="


def treasury(as_of):
    for year in (int(as_of[:4]), int(as_of[:4]) - 1):
        url = TREASURY + str(year)
        raw = read_source(url)
        if "<!DOCTYPE" in raw or "<!ENTITY" in raw:
            raise ValueError("unexpected XML declaration")
        data = etree.fromstring(
            raw.encode(),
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
        str(u.get("id"))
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
                    * 10 ** int(str(n.get("scale") or 0))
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
    sales_disputes = {}
    reconciliation = []
    checks = {}
    capex_tag = TAGS["capex"][0]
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
                if key == "sales" and pair[0] is None:
                    if period in raw:
                        sales_disputes[period] = (tag, raw[period])
                    continue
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
    for period in sorted(metrics["cfo"])[-8:]:
        if period in sales_disputes:
            tag, reported = sales_disputes[period]
            metrics["sales"].pop(period, None)
            url = urls.get(reported["accn"])
            if url and len(reconciliation) < 2:
                try:
                    audit = verify_inline(
                        fetch(read_source, url, sec=True), {tag: reported}
                    )
                    if audit[tag] == "일치":
                        metrics["sales"][period] = (reported["val"], [reported])
                        reconciliation.append(
                            f"{symbol} {period[1]} 누적 차감액과 불일치 · 원문에서 독립 분기 매출 {millions(reported['val'])}백만 USD 확인 후 우선 적용."
                        )
                except ResearchCanvasDataError:
                    pass
            if period not in metrics["sales"]:
                reconciliation.append(
                    f"{symbol} {period[1]} 단독 매출과 누적 차감액 충돌 · 미확인"
                )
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
    release = None
    for idx, form in enumerate(recent["form"]):
        if (
            form == "8-K"
            and "2.02" in recent["items"][idx].split(",")
            and end <= recent["filingDate"][idx] <= cutoff
            and duration(end, recent["filingDate"][idx]) <= 90
            and (url := urls.get(recent["accessionNumber"][idx]))
        ):
            release = tuple(url.rsplit("/", 1))
            break
    return {
        "symbol": symbol,
        "release": release,
        "reconciliation": reconciliation,
        "sector_name": info.get("sicDescription"),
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
    return "미확인" if value is None else f"{value / 1e6:z,.2f}"


def compare(companies, *, ai=False, highlights=None, peer_only=False):
    if highlights is None:
        highlights = []
    drivers = []
    margins = []
    growing = []
    proxies = []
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
            proxies.append(c["symbol"])
            lines.append(
                c["symbol"]
                + " · 유형자산 단독 지출 대신 생산자산 취득 현금을 사용한 대용치. 범위 차이로 마진 순위 비교 제외."
            )
        sector = c["sector"] or "미확인"
        lines.append(
            f"{c['symbol']} · SEC SIC {sector} {c.get('sector_name') or ''} · 최신 누적/분기 원문 대조 {audit}"
            + (" · 최신 공시 반영 미확인" if c["stale"] else "")
        )
        lines.extend(c.get("reconciliation", []))
        selected = [r for r in c["rows"] if (r["start"], r["end"]) in common]
        if not continuous(selected):
            lines.append(
                "공통 연속 4분기 부족. 개별 최신 분기만 표시하며 직접 비교하지 않습니다."
            )
            selected = c["rows"][-4:]
        changes = []
        for r in selected:
            peers = [
                x
                for x in c["rows"]
                if 355 <= duration(x["end"], r["end"]) <= 375
                and 355 <= duration(x["start"], r["start"]) <= 375
            ]
            change = "미확인"
            links = list(r["links"])
            if len(peers) == 1:
                prior = peers[0]
                delta_cfo = r["cfo"] - prior["cfo"]
                change = f"Δ {delta_cfo / 1e6:+z,.2f} USD 백만"
                links = list(dict.fromkeys(links + prior["links"]))
                if r["margin"] is not None and prior["margin"] is not None:
                    move = r["margin"] - prior["margin"]
                    change += f" / Δ {move:+z.2f}%p"
                    changes.append(
                        (r["end"], delta_cfo, move, r["capex"] - prior["capex"])
                    )
            table.append(
                [
                    c["symbol"],
                    r["start"] + " ~ " + r["end"],
                    r["filed"],
                    *[millions(r[k]) for k in ("sales", "cfo", "capex", "fcf", "sbc")],
                    "미확인" if r["margin"] is None else f"{r['margin']:z.2f}%",
                    change,
                    links,
                ]
            )
        if changes:
            end, cfo_change, margin_change, investment = changes[-1]
            if cfo_change > 0:
                growing.append(c["symbol"])
            delta_note = (
                f"{end} 전년 동기 대비 변화 · Δ영업현금 {cfo_change / 1e6:+z,.2f} USD 백만, "
                f"Δ현금 설비투자 {investment / 1e6:+z,.2f} USD 백만, ΔFCF 마진 {margin_change:+z.2f}%p."
            )
            drivers.append(f"{c['symbol']} {delta_note}")
            stronger = sum(cfo > 0 for _, cfo, _, _ in changes)
            improved = sum(margin >= 0 for _, _, margin, _ in changes)
            lines.append(
                f"{c['symbol']} · 전년 동기 대조 가능 {len(changes)}개 중 영업현금 증가 {stronger}개, 마진 유지·개선 {improved}개. {delta_note} "
                + (
                    "영업현금 개선은 영업 자체가 약해졌다는 주장에 반합니다."
                    if cfo_change > 0
                    else "영업현금도 감소해 투자만으로 설명하기 어렵습니다."
                    if cfo_change < 0
                    else "영업현금은 불변입니다."
                )
            )
        if continuous(selected):
            if all(r["sales"] and r["sales"] > 0 for r in selected):
                revenue = sum(r["sales"] for r in selected)
                cash = sum(r["fcf"] for r in selected)
                margins.append(f"{c['symbol']} {100 * cash / revenue:z.2f}%")
                lines.append(
                    f"{c['symbol']} · {selected[0]['start']} ~ {selected[-1]['end']} TTM FCF 마진 {100 * cash / revenue:z.2f}% = {millions(cash)} / {millions(revenue)} (USD 백만)."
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
        "반증 점검 · 설비투자가 늘어도 영업현금 증가가 더 크면 FCF는 개선됩니다. 계절성·운전자본과 리스 전환도 확인하세요."
    )
    if ai:
        lines.append(
            "총 설비투자만으로 AI 투자액을 분리하거나 인과를 단정할 수 없습니다."
        )
    if ai and not peer_only:
        highlights.append(
            "연결 현금흐름만으로 AI 투자가 현금 창출력을 악화시켰다고 단정할 수 없습니다. "
            + (
                ", ".join(growing)
                + "의 전년 동기 대비 영업현금 증가는 영업력 약화 가설의 반증입니다."
                if growing
                else "영업현금 자체의 변화와 투자 지출을 분리해 봐야 합니다."
            )
        )
    if len(margins) == len(companies) and all(
        continuous([r for r in c["rows"] if (r["start"], r["end"]) in common])
        for c in companies
    ):
        highlights.append(
            f"{common[0][0]}~{common[-1][1]} TTM FCF 마진은 "
            + ", ".join(margins)
            + "입니다."
        )
    else:
        highlights.append("공통 기간 또는 매출 미확인으로 직접 비교를 보류합니다.")
    if not peer_only:
        highlights.extend(drivers)
    if proxies:
        highlights.append(
            ", ".join(proxies)
            + " 설비투자는 생산자산 취득 현금 대용치이므로 마진 순위를 매기지 않습니다."
        )
    if len(companies) > 1:
        highlights.append(
            "사업 구성이 달라 연결 수치를 개별 사업에 귀속할 수 없습니다."
        )
    return table, lines


def _delayed_recovery(rows, prior, common, total, revenue, bar):
    from .valuation import ValuationRequest, value_scenario

    if not all(r["sales"] and r["sales"] > 0 for r in prior):
        return None, ["직전 TTM 매출 미확인 · 도달 마진을 근거로 설정할 수 없어 지연 회복 계산을 보류합니다."]
    prior_margin = 100 * common["fcff"] / sum(r["sales"] for r in prior)
    start_margin = 100 * total / revenue
    # Match the existing base case's discount rate and horizon, while making sales
    # growth an independent assumption. FCFF growth and sales growth have different meanings.
    fields = {key: value for key, value in common.items() if key != "fcff"}
    try:
        args = ValuationRequest(
            method="fcff_recovery", revenue=revenue, growth_pct=5,
            starting_margin_pct=start_margin, target_margin_pct=prior_margin,
            price=bar["close"] if bar else None, **fields,
        )
    except ValueError:
        return None, ["직전 TTM 마진 또는 최근 매출이 회복 모형의 입력 범위를 벗어나 계산을 보류합니다."]
    payload = value_scenario(args)
    if payload["status"] != "ready":
        return None, [payload["summary"]]
    payload.update(
        title="지연 회복 · 매출과 마진 분리",
        inputs=args.model_dump(exclude_none=True),
        source=f"SEC {rows[-1]['end']} 및 {prior[-1]['end']} TTM · 관측 FCF 마진과 가상 회복 경로",
    )
    first_margin = start_margin + (prior_margin - start_margin) / args.years
    notes = [
        (f"지연 회복 가정 · 매출은 연 5.00% 성장, FCF 마진은 {start_margin:z.2f}%에서 직전 TTM의 {prior_margin:z.2f}%까지 5년에 걸쳐 선형 회복. "
        f"FCF를 FCFF 대용치로 쓰면 {payload['rows'][0]['perShare']:.2f} USD/주입니다."),
        ("즉시 회복은 시작 FCFF와 그 성장률을 바꿉니다. 지연 회복은 적자 구간을 할인하고 매출 성장률과 도달 마진을 분리합니다. "
        "두 가정은 전망이 아니며 회복 속도와 장기 마진이 달라지면 결과가 바뀝니다."),
        (f"다음 공시 점검 · 1년 차 가정은 매출 {millions(revenue * 1.05)}백만 USD와 FCF 마진 {first_margin:z.2f}%입니다. "
        "매 분기 전년 동기 매출과 최신 TTM 영업현금·현금 설비투자로 가정에 가까워지는지 점검하세요. "
        "매입채무 유입 또는 희석에 기대거나 매출·마진 개선이 지연되면 기준 경로를 재검토하세요."),
    ]
    if bar:
        required = payload["table"][-1][1]
        required_display = required if required == "설정 범위 밖" else f"{required}%"
        notes.insert(
            2,
            f"지연 회복으로 종가를 설명할 5년 차 FCF 마진 · 매출 연 5% 고정 시 {required_display}.",
        )
    return payload, notes


def scenarios(c, bar, *, highlights=None):
    if highlights is None:
        highlights = []
    from .valuation import ValuationRequest, value_scenario

    rows = c["rows"][-4:]
    prior = c["rows"][-8:-4]
    if not continuous(rows) or not all(r["sales"] and r["sales"] > 0 for r in rows):
        return [], ["연속 4분기 또는 매출 부족 · 평가 보류"]
    total = sum(r["fcf"] for r in rows)
    revenue = sum(r["sales"] for r in rows)
    notes = [
        f"{c['symbol']} {rows[-1]['end']} TTM FCF {millions(total)}백만 USD · 마진 {100 * total / revenue:z.2f}%."
    ]
    highlights.append(notes[0])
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
            return [], notes + [
                "직전 연속 4개 분기의 양수 FCF 미확인 · 정상화 수준과 도달 시점을 추정하지 않아 가치 계산을 보류합니다."
            ]
    if total <= 0:
        highlights.append(
            f"현재 FCF로는 역산할 수 없어 {millions(base)}백만 USD로 정상화한 가정입니다."
        )
    debt = c["debt"] + (c["short"] or 0) - c["cash"]
    notes.append(
        f"순부채(백만 USD) = 장기부채(유동 포함) {millions(c['debt'])} + 단기차입 {millions(c['short'])} − 현금 {millions(c['cash'])} = {millions(debt)}. 분기 희석 가중평균 {millions(c['shares'])}백만 주를 기말 주식 수로 가정."
    )
    notes.append(
        "모형 가정 · 세후 순이자 조정 0으로 FCF를 FCFF 대용으로 사용. 리스부채·비지배지분은 별도 미반영. 주식보상은 현금 유입이 아니며 추가 희석 위험이 있습니다."
    )
    if c["short"] is None:
        notes.append("단기차입이 별도로 확인되지 않아 순부채 산식에서 제외했습니다.")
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
            + (f" ({100 * (value / bar['close'] - 1):+z.1f}% vs 종가)" if bar else "")
        )
        if bar and title == "기준":
            required = (
                (bar["close"] * c["shares"] + debt)
                * base
                / payload["rows"][0]["enterpriseValue"]
            )
            notes.append(
                f"기준 가정에서 종가를 설명할 출발 FCFF {millions(required)}백만 USD · TTM 매출 대비 요구 마진 {100 * required / revenue:z.2f}%."
            )
    if models:
        prices = " · ".join(
            f"{m['title'].split()[0]} {m['rows'][0]['value']:.2f}" for m in models
        )
        highlights.append(f"가상 주당가치(USD) · {prices} (WACC 10%, 영구성장률 2%).")
    if bar:
        reverse = value_scenario(
            ValuationRequest(method="reverse_dcf", price=bar["close"], **common)
        )
        notes.append(
            ("정상화 가정에 한한 내재 CAGR · " if total <= 0 else "")
            + reverse["summary"]
            + " (5년, WACC 10%, 영구 2%)."
        )
        highlights.append(notes[-1])
        if models:
            mid = models[1]["rows"][0]["value"]
            notes.insert(
                0,
                f"{c['symbol']} · "
                + ("회복 가정에서도 " if total <= 0 else "")
                + f"기준 가치 {mid:.2f} USD/주는 종가 {bar['close']:.2f} USD보다 "
                + (
                    "낮습니다."
                    if mid < bar["close"]
                    else "높습니다."
                    if mid > bar["close"]
                    else "같습니다."
                ),
            )
            highlights.insert(
                0, notes[0] + f" (종가 기준일 {bar.get('time', '미확인')})"
            )
    if total <= 0:
        delayed, recovery_notes = _delayed_recovery(rows, prior, common, total, revenue, bar)
        notes.extend(recovery_notes)
        if delayed:
            models.append(delayed)
            highlights.append(recovery_notes[0])
    notes.append(
        "다음 실적에서 영업현금 회복이 설비투자를 못 따라가거나 희석이 커지면 정상화 가설을 재검토하세요."
    )
    return models, notes


def quality_notes(c):
    rows = c["rows"]
    current = rows[-4:]
    previous = rows[-8:-4]
    if not continuous(current):
        return ["영업현금의 최근 4분기 확인 불가"]
    notes = []
    comparable = (
        continuous(previous) and duration(previous[-1]["end"], current[0]["start"]) == 2
    )
    if comparable:
        cfo = sum(r["cfo"] for r in current) - sum(r["cfo"] for r in previous)
        capex = sum(r["capex"] for r in current) - sum(r["capex"] for r in previous)
        notes.append(
            f"직전 TTM 대비 (USD 백만) · 영업현금 변화 {millions(cfo)} − 현금 설비투자 변화 {millions(capex)} = FCF 변화 {millions(cfo - capex)}."
        )
    movements = []
    for key, label, sign in [
        ("inventory", "재고", -1),
        ("receivables", "매출채권", -1),
        ("payables", "매입채무", 1),
    ]:
        if any(r.get(key) is None for r in current):
            continue
        effect = sign * sum(r[key] for r in current)
        detail = f"{label} {millions(effect)}"
        if comparable and all(r.get(key) is not None for r in previous):
            detail += f" (전년 대비 {millions(effect - sign * sum(r[key] for r in previous))})"
        movements.append(detail)
    if movements:
        notes.append(
            "선택 운전자본의 TTM 현금 기여 (USD 백만, + 유입) · "
            + ", ".join(movements)
            + ". 전체 운전자본 합계와 구분합니다."
        )
        notes.append(
            "현금의 질 · 매입채무 증가에 따른 유입은 결제 시 반전될 수 있습니다. 다음 분기 재고·채권 회수와 채무 결제 이후에도 현금 창출이 유지되는지 확인하세요."
        )
    else:
        notes.append(
            "운전자본 세부 공시 미확인 · 현금 변화를 영업 개선으로 단정할 수 없습니다."
        )
    return notes


def rank_peers(symbols, company, cutoff, fetch):
    """Restrict proposed operating peers to companies with domestic quarterly reporting."""
    ids = {s["ticker"]: s["cik"] for s in sec_symbols()}
    ranked = []
    for symbol in symbols:
        if symbol not in ids:
            continue
        try:
            info = fetch(
                read_sec_json,
                "https://data.sec.gov/submissions/CIK" + ids[symbol] + ".json",
            )
            recent = info["filings"]["recent"]
            if not any(
                form == "10-Q" and 0 < duration(day, cutoff) < 280
                for form, day in zip(recent["form"], recent["filingDate"], strict=True)
            ):
                continue
            sector = str(info.get("sic") or "")
            own = str(company["sector"] or "")
            score = (
                4
                if own == sector and own
                else 2
                if sector and sector[:2] == own[:2]
                else 0
            )
            ranked.append((symbol, score))
        except (KeyError, ValueError, ResearchCanvasDataError):
            continue
    return [s for s, _ in sorted(ranked, key=lambda item: -item[1])]
