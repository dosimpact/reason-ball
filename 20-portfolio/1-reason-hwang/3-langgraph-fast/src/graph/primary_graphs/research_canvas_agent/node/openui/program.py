"""Single-program composition and the server-side scope check for declaration patches."""

from __future__ import annotations

import json
import re

from .panels.price_evidence import price_provenance

NAME = r"[a-zA-Z_][a-zA-Z0-9_]*"
_ASSIGNMENT = re.compile(rf"^(\$?{NAME})\s*=(?!=)")
_STRING = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.DOTALL)
_LEGACY_CANVAS_ITEM = re.compile(r"\bCanvasItem\s*\(")
_UNSAFE = re.compile(
    r"\b(?:CanvasItem|Query|Mutation|Action|Image|SearchImage|Map|YouTube)\s*\(|@(?:Run|ToAssistant|Set|BusinessAction)\s*\("
)


def literal(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def tokens(program: str) -> str:
    return _STRING.sub(lambda match: " " * len(match[0]), program)


def statements(program: str) -> dict[str, str]:
    """Index standalone declarations using the same separators as the client."""
    masked = tokens(program)
    depth = 0
    start = 0
    parts = {}
    for index, char in enumerate(masked + ";"):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char in ";\n" and depth == 0:
            declaration = program[start:index].strip()
            start = index + 1
            if not declaration:
                continue
            match = _ASSIGNMENT.match(declaration)
            if match is None:
                raise ValueError("OpenUI 선언이 필요합니다.")
            name = match[1]
            if name in parts:
                raise ValueError("OpenUI 선언 이름이 중복됩니다.")
            parts[name] = declaration
        if depth < 0:
            break
    if depth != 0 or not parts:
        raise ValueError("완결된 OpenUI 선언이 필요합니다.")
    return parts


def render(parts: dict[str, str]) -> str:
    if "root" not in parts:
        raise ValueError("OpenUI root 선언이 필요합니다.")
    return "\n".join(
        [parts["root"], *(line for name, line in parts.items() if name != "root")]
    )


def reachable_statements(
    parts: dict[str, str], declaration: str | None
) -> dict[str, str]:
    if declaration not in parts:
        return {}
    visited = {}
    refs = re.compile(rf"(?<![.\w$@])\$?{NAME}(?!\w|\s*:)")
    pending = [declaration]
    while pending:
        name = pending.pop()
        if name not in visited:
            visited[name] = parts[name]
            pending.extend(
                ref
                for ref in refs.findall(tokens(parts[name]))
                if ref in parts and ref != name
            )
    return visited


# Positional child arrays exposed by the Host's canvas tree.
# CanvasItem is retained for appending to older saved roots.
_CHILD_SLOTS = {
    "Col": (0,), "Row": (0,), "Grid": (0,), "Box": (0,), "Card": (0,),
    "CanvasItem": (2,), "Form": (0,), "Disclosure": (1,), "QueryPanel": (0, 2),
}


def argument_ranges(source: str, start: int) -> list[tuple[int, int]]:
    """Locate comma-separated expressions inside a call or object."""
    ranges = []
    depth = 0
    for index, char in enumerate(tokens(source)[start:], start):
        if not depth and char in ",)}]":
            if source[start:index].strip():
                ranges.append((start, index))
            if char != ",":
                return ranges
            start = index + 1
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
    return []


def append_children(parts: dict[str, str], children: list[str]) -> str:
    if "root" not in parts:
        return f"root = Col([{','.join(children)}],3)"
    root = parts["root"]
    match = re.match(rf"root\s*=\s*({NAME})\s*\(", root)
    if match:
        ranges = argument_ranges(root, match.end())
        for slot in _CHILD_SLOTS.get(match[1], ()):
            if slot >= len(ranges):
                continue
            start, end = ranges[slot]
            existing = root[start:end].strip()
            if existing.startswith("[") and existing.endswith("]"):
                index = start + len(root[start:end].rstrip()) - 1
                previous = existing[1:-1].strip()
                separator = "," if previous and not previous.endswith(",") else ""
                return root[:index] + separator + ",".join(children) + root[index:]
    raise ValueError("현재 캔버스의 루트에 블록을 추가할 수 없습니다.")


def presentation_errors(program: str) -> list[str]:
    if _UNSAFE.search(tokens(program)):
        return [
            "Use only presentation components and existing data references. Never author CanvasItem, queries, action or external-media calls."
        ]
    return []


def new_canvas_item_errors(program: str) -> list[str]:
    if _LEGACY_CANVAS_ITEM.search(tokens(program)):
        return ["Use native presentation components such as Card or Col for new canvas content."]
    return []


def _restricted_calls(program: str, masked: str) -> list[str]:
    calls = []
    for match in _UNSAFE.finditer(masked):
        depth = 1
        for index in range(match.end(), len(masked)):
            char = masked[index]
            depth += int(char == "(") - int(char == ")")
            if depth == 0:
                calls.append(program[match.start() : index + 1])
                break
    return calls


def scoped_patch(
    program: str, current: dict[str, str], targets: set[str], protected: set[str]
) -> dict[str, str]:
    patch = statements(program)
    if set(patch) != targets:
        raise ValueError("지정한 대상 선언만 수정할 수 있습니다.")
    for name, replacement in patch.items():
        existing = current[name]
        existing_tokens = tokens(existing)
        replacement_tokens = tokens(replacement)
        if _restricted_calls(existing, existing_tokens) != _restricted_calls(
            replacement, replacement_tokens
        ):
            raise ValueError("기존 조회와 액션을 유지해야 합니다.")
        if protected - {name}:
            child_names = "|".join(re.escape(child) for child in protected - {name})
            references = re.compile(rf"(?<![.\$\w])(?:{child_names})(?!\w|\s*:)")
            if references.findall(existing_tokens) != references.findall(
                replacement_tokens
            ):
                raise ValueError("기존 블록의 배치를 유지해야 합니다.")
    return patch


_COMPANY_PROFILES = {
    "MSFT": (
        "Microsoft",
        (
            "생산성 및 비즈니스 프로세스는 Microsoft 365 구독과 소프트웨어, LinkedIn, Dynamics를 제공합니다.\n\n"
            "인텔리전트 클라우드는 Azure 클라우드 서비스와 서버 제품을 제공합니다.\n\n"
            "개인 컴퓨팅은 소비자용 Windows, 기기, Xbox 게임·서비스와 검색 광고에서 매출을 얻습니다."
        ),
        "https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/msft-20260630.htm",
    ),
    "NVDA": (
        "NVIDIA",
        (
            "NVIDIA는 데이터센터용 GPU·네트워크·시스템과 CUDA 개발 플랫폼을 제공합니다. "
            "컴퓨팅·네트워킹 부문은 AI 인프라와 자동차 플랫폼을 포함하고, 그래픽 부문은 게임과 워크스테이션용 GPU를 판매합니다."
        ),
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm",
    ),
    "AAPL": (
        "Apple",
        (
            "Apple은 iPhone, Mac, iPad, Apple Watch와 AirPods 같은 기기 및 액세서리를 판매합니다. "
            "서비스 사업에는 App Store, iCloud, Apple Music, Apple TV, 결제 서비스와 AppleCare가 포함됩니다."
        ),
        "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/aapl-20260926.htm",
    ),
    "SNDK": (
        "샌디스크",
        (
            "샌디스크는 NAND 플래시 기반 저장장치를 개발·판매합니다. 데이터센터에는 기업용 SSD를, "
            "PC·모바일과 일반 소비자에게는 내장형 저장장치, 휴대용 SSD, 메모리 카드와 USB 드라이브를 공급합니다."
        ),
        "https://www.sec.gov/Archives/edgar/data/2023554/000162828026057406/sndk-20260703.htm",
    ),
    "005930.KS": (
        "삼성전자",
        (
            "삼성전자 DX는 스마트폰·TV·가전을 판매하고, DS는 DRAM·NAND, 시스템 반도체와 파운드리 사업을 운영합니다. "
            "삼성디스플레이는 OLED 등 디스플레이 패널을, Harman은 차량용 전장과 오디오 제품을 공급합니다."
        ),
        "https://www.samsung.com/global/ir/ir-resources/faq/",
    ),
}
_COMPANY_PROFILES["005935.KS"] = _COMPANY_PROFILES["005930.KS"]


def company_overview(ticker: str, evidence: dict) -> list[tuple[list[str], list[str]]]:
    """Compose the same company workbook for any exchange or issuer."""
    from .rich_text import rich_text_block

    currency = evidence.get("currency") or (
        "KRW" if ticker.endswith((".KS", ".KQ")) else "USD"
    )
    source = evidence.get("source") or (
        "Open DART" if currency == "KRW" else "SEC EDGAR"
    )
    currency_label, divisor = (
        ("조 원", 10**12) if currency == "KRW" else ("십억 USD", 10**9)
    )
    profile = _COMPANY_PROFILES.get(ticker)
    if profile:
        name, description, profile_url = profile
        profile_body = description
    else:
        name = evidence.get("companyName") or ticker
        profile_body = (
            "확인된 사업부 매출과 연결 실적을 아래에 표시합니다. "
            "주요 제품과 서비스의 상세 설명은 기업 공시에서 확인할 수 있습니다."
        )
    market_sources = (
        f"[Yahoo Finance 일봉](https://finance.yahoo.com/quote/{ticker}/history/)"
    )
    source_url = evidence.get("sourceUrl")
    if source_url and source_url.startswith(
        ("https://www.sec.gov/", "https://dart.fss.or.kr/")
    ):
        market_sources += f" · [최근 실적 공시]({source_url})"
    if profile:
        market_sources = f"[사업 설명 원문]({profile_url}) · {market_sources}"
    scope = f"기업·실적의 기준 종목은 {ticker}이며, 가격 패널에서만 조회 종목을 바꿀 수 있습니다.\n\n{market_sources}"
    profile_title = f"{name} 기업 소개 · {ticker}" if name != ticker else f"{ticker} 기업 소개"
    profile_binding, profile_body = rich_text_block("profile", profile_title, profile_body)
    return [
        (["profile"], [profile_binding, f"profile = {profile_body}"]),
        (
            ["fundamentals", "segments"],
            [
                f"$issuer = {literal(ticker)}",
                'sec = Query("research_canvas_sec",{ticker:$issuer,overview:true},{rows:[],annualFinancials:[],annualSegments:[],latestResults:[],segmentTimeline:{names:[],rows:[]},status:"loading"})',
                'annual = @Take(@Sort(sec.annualFinancials,"periodEnd"),-3)',
                f'annualChartRows = @Each(annual,"year",{{date:year.periodEnd,{literal(f"매출 ({currency_label})")}:year.revenue / {divisor},"영업이익률 (%)":year.operatingMarginPct}})',
                f'trend = Chart("bar",annualChartRows,"date",{literal([f"매출 ({currency_label})", "영업이익률 (%)"])},"number","",false,240,["영업이익률 (%)"],false,{{series:["영업이익률 (%)"],format:"percent"}})',
                'filings = Disclosure("연간 실적 근거 공시", @Each(@Filter(annual,"filingUrl","!=",null),"year",Markdown("[" + year.periodEnd + " 연간 공시](" + year.filingUrl + ")")))',
                f'recentRows = @Each(sec.latestResults,"fact",[fact.periodEnd,fact.form,fact.metric == "revenue" ? "매출" : "영업이익",fact.value / {divisor},Markdown("[공시](" + fact.filingUrl + ")")])',
                f"recent = Table({literal(['기간 종료일', '보고서', '항목', currency_label, '출처'])},recentRows)",
                'annualContent = @Count(annual) > 0 ? Col([trend,filings],2) : Text("확인된 연간 연결 실적이 없습니다.")',
                'recentContent = @Count(recentRows) > 0 ? Col([recent],2) : Text("확인된 최근 연결 실적이 없습니다.")',
                "fundamentals = QueryPanel([fundamentalCard],Action([@Run(sec)]))",
                f'fundamentalCard = Card([Title("최근 실적"),Caption({literal(f"{source} · 연결 실적 · 최근 최대 3개 회계연도")}),sec.error ? Text(sec.error) : sec.status == "unavailable" ? Text(sec.message) : sec.status == "loading" ? Text("공시 실적을 조회 중입니다.") : Col([recentContent,annualContent],3)])',
                f'segmentRows = @Each(sec.annualSegments,"row",[row.periodEnd,row.segment,row.value / {divisor},Markdown("[공시](" + row.filingUrl + ")")])',
                f"segmentTable = Table({literal(['회계연도 말', '공시 사업부', currency_label, '출처'])},segmentRows)",
                'segmentChart = Chart("bar",sec.segmentTimeline.rows,"period",sec.segmentTimeline.names,"number")',
                f"segmentContent = @Count(sec.segmentTimeline.rows) > 0 ? Col([Caption({literal(currency_label)}),segmentChart,segmentTable],2) : Col([segmentTable],2)",
                'segments = Card([Title("사업부별 연간 매출"),@Count(segmentRows) > 0 ? Col([segmentContent],2) : Text("이 자료에서 확인된 사업부별 연간 매출이 없습니다.")])',
            ],
        ),
        (
            ["market", "sources"],
            [
                f"$ticker = {literal(ticker)}",
                '$period = "120"',
                'price = Query("technical_analysis_chart",{ticker:$ticker,count:$period,interval:"1d",schema_version:2},{bars:[],status:"loading"})',
                "marketChart = FinancialChartPlot(price)",
                'market = Card([Title("가격·거래량"),marketQuery])',
                f'marketQuery = QueryPanel([marketChart,{price_provenance("price")}],Action([@Run(price)]),[SymbolSearch($ticker,[],"종목"),Select($period,[{{value:"60",label:"약 3개월"}},{{value:"120",label:"약 6개월"}},{{value:"200",label:"약 10개월"}}],"일봉 조회 기간")])',
                f'sources = Card([Title("출처와 범위"),Markdown({literal(scope)})])',
            ],
        ),
    ]
