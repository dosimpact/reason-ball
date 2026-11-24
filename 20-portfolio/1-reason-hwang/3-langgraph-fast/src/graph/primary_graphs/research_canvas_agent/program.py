"""Single-program composition and the server-side scope check for declaration patches."""

from __future__ import annotations

import json
import re

NAME = r"[a-zA-Z_][a-zA-Z0-9_]*"
_ASSIGNMENT = re.compile(rf"^(\$?{NAME})\s*=(?!=)")
_STRING = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.DOTALL)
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


def append_children(parts: dict[str, str], children: list[str]) -> str:
    if "root" not in parts:
        return f"root = Col([{','.join(children)}],3)"
    root = parts["root"]
    masked = tokens(root)
    start = re.match(r"root\s*=\s*Col\s*\(\s*\[", masked)
    if not start:
        raise ValueError("현재 캔버스의 루트에 블록을 추가할 수 없습니다.")
    depth = 1
    for index in range(start.end(), len(masked)):
        char = masked[index]
        depth += int(char == "[") - int(char == "]")
        if depth == 0:
            previous = root[start.end() : index].strip()
            separator = "," if previous and not previous.endswith(",") else ""
            return root[:index] + separator + ",".join(children) + root[index:]
    raise ValueError("캔버스 루트의 블록 목록을 확인할 수 없습니다.")


def presentation_errors(program: str) -> list[str]:
    if _UNSAFE.search(tokens(program)):
        return [
            "Use only presentation components and existing data references. Never author CanvasItem, queries, action or external-media calls."
        ]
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
    program: str, current: dict[str, str], selected: set[str], protected: set[str]
) -> dict[str, str]:
    patch = statements(program)
    if set(patch) != selected:
        raise ValueError("선택한 선언만 수정할 수 있습니다.")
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


def company_overview(
    ticker: str, source_url: str | None
) -> list[tuple[list[str], list[str]]]:
    """Declare independent sections, with one ticker and live SEC/price bindings."""
    nvda = ticker == "NVDA"
    profile = (
        "NVIDIA는 GPU, 네트워크, 시스템과 CUDA 소프트웨어를 함께 제공하는 가속 컴퓨팅 기업입니다. "
        "데이터센터 고객은 이 구성 요소들을 AI 학습과 추론에 사용하고, 그래픽 부문은 게임과 전문 시각화 제품을 포함합니다."
        if nvda
        else f"{ticker}의 주가와 SEC 공시를 바탕으로 사업 규모와 수익성의 변화를 살펴봅니다."
    )
    engine = (
        "고객은 GPU가 장착된 시스템과 네트워크를 구입하거나 클라우드에서 사용합니다. "
        "CUDA와 소프트웨어 라이브러리는 여러 GPU를 활용하는 애플리케이션 개발을 지원합니다. "
        "컴퓨팅·네트워킹 부문에는 데이터센터 외 사업도 포함되므로 부문 매출을 AI 매출로 해석할 수는 없습니다."
        if nvda
        else "연결 매출은 기업 전체의 사업 규모를, 영업이익률은 매출 대비 영업이익의 비중을 보여줍니다."
    )
    summary = (
        "GPU·네트워크·소프트웨어를 결합한 인프라 판매가 핵심입니다. "
        "컴퓨팅·네트워킹 부문의 성장률과 연결 영업이익률을 함께 보며, 비용 증가나 제품 구성 변화로 수익성이 달라지는지 확인하세요."
        if nvda
        else "연간 매출과 영업이익률을 함께 확인하고, 사업부 구성과 비용 변화는 공시에서 확인하세요."
    )
    sec_lines = [
        f"$ticker = {literal(ticker)}",
        'sec = Query("research_canvas_sec",{ticker:$ticker},{rows:[],annualFinancials:[],annualSegments:[],status:"loading"})',
    ]
    stages = [
        (
            ["profile"],
            [
                f'profile = Card([Title({literal("NVIDIA는 무엇을 팔아 돈을 버는가" if nvda else ticker + " 기업 소개")}),Text({literal(profile)})],"soft")',
            ],
        )
    ]
    stages.append(
        (
            ["fundamentals"],
            [
                *([] if nvda else sec_lines),
                'annual = @Take(@Sort(sec.annualFinancials,"periodEnd"),-3)',
                'revenueSeries = @Each(annual,"year",{time:year.periodEnd,value:year.revenue / 1000000000})',
                'marginSeries = @Each(@Filter(annual,"operatingMarginPct","!=",null),"year",{time:year.periodEnd,value:year.operatingMarginPct})',
                'trend = FinancialSeriesChart({title:"연간 매출과 영업이익률",series:[{id:"revenue",type:"histogram",title:"매출 (십억 USD)",priceScaleId:"left",color:"#087e83",data:revenueSeries},{id:"margin",type:"line",title:"영업이익률 (%)",priceScaleId:"right",color:"#2789df",data:marginSeries}]})',
                'filings = Disclosure("연간 실적 근거 공시", @Each(annual,"year",Markdown("[" + year.periodEnd + " 10-K](" + year.filingUrl + ")")))',
                "fundamentals = QueryPanel([fundamentalCard],Action([@Run(sec)]))",
                'fundamentalCard = Card([Title("연간 실적 추이"),Caption("최근 최대 3개 회계연도 · 막대는 매출, 선은 연결 영업이익률 · SEC EDGAR"),trend,filings])',
            ],
        )
    )
    if nvda:
        stages.insert(
            1,
            (
                ["segments"],
                [
                    *sec_lines,
                    'computing = @Filter(sec.annualSegments,"segment","==","Compute And Networking")',
                    'graphics = @Filter(sec.annualSegments,"segment","==","Graphics")',
                    'matchedSegments = @Each(computing,"row",{period:row.periodEnd,compute:row.value,graphics:@Find(graphics,"periodEnd",row.periodEnd).value})',
                    'reportableSegments = @Filter(matchedSegments,"graphics","!=",null)',
                    'segmentRows = @Each(@Take(@Sort(reportableSegments,"period"),-3),"year",{period:year.period,"컴퓨팅·네트워킹":year.compute / 1000000000,"그래픽":year.graphics / 1000000000})',
                    'segmentChart = Chart("bar",segmentRows,"period",["컴퓨팅·네트워킹","그래픽"],"number","USD",true)',
                    'segments = Card([Title("사업부별 연간 매출"),Caption("회계연도 말 · 십억 USD · 최근 최대 3개 회계연도"),segmentChart,@Count(segmentRows) > 0 ? Caption("SEC EDGAR") : Text("확인된 사업부 연간 공시 값이 없습니다.")])',
                ],
            ),
        )
    source = (
        f"\n[SEC 기업 공시]({source_url})"
        if source_url and source_url.startswith("https://www.sec.gov/")
        else ""
    )
    stages.extend(
        [
            (
                ["valueCreation", "summary"],
                [
                    f"valueCreation = Card([Title({literal('경제 엔진: 칩에서 플랫폼으로' if nvda else '기업 규모와 수익성')}),Text({literal(engine)})])",
                    f'summary = Card([Title("요약과 확인할 조건"),Text({literal(summary)})],"soft")',
                ],
            ),
            (
                ["market", "sources"],
                [
                    '$period = "120"',
                    'price = Query("technical_analysis_chart",{ticker:$ticker,count:$period,interval:"1d",schema_version:2},{bars:[],status:"loading"})',
                    "marketChart = FinancialChart(price)",
                    'market = Card([Title("가격·거래량"),marketQuery])',
                    'marketQuery = QueryPanel([marketChart],Action([@Run(price)]),[SymbolSearch($ticker,[],"종목"),Select($period,[{value:"60",label:"약 3개월"},{value:"120",label:"약 6개월"},{value:"200",label:"약 10개월"}],"일봉 조회 기간")])',
                    f'sources = Card([Title("출처와 범위"),Markdown({literal("SEC EDGAR의 연간 공시 및 Yahoo Finance 완료 일봉을 사용합니다. 사업 설명의 기준 종목은 " + ticker + "입니다." + source)})])',
                ],
            ),
        ]
    )
    return stages
