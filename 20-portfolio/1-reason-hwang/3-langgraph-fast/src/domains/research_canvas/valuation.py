"""Deterministic annual, end-of-period valuation for research and reactive queries."""

from math import isclose, isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, model_validator

METHODS = {
    "index_dcf": ("Index DCF", "EPS × 총지급률 할인. 잔존 지급률은 1 − 영구성장률 / 정상 ROE"),
    "fcff_dcf": ("FCFF DCF", "FCFF를 WACC로 할인한 기업가치에서 순부채를 차감하고 주식 수로 나눔"),
    "fcff_recovery": ("회복 경로 DCF", "매출 성장과 FCF 마진 회복을 별도로 가정. 예측 마지막 해의 마진을 영구 구간에 유지"),
    "reverse_dcf": ("Reverse DCF", "현재가 × 주식 수 + 순부채와 일치하는 연간 FCFF 성장률 역산"),
    "rim": ("RIM", "주당장부가 + 잔여이익 현재가치. 잔여이익은 기초 장부가 × (ROE − 자기자본비용)"),
    "ddm": ("DDM", "기준 연간 주당배당금에 성장률을 적용해 향후 배당을 자기자본비용으로 할인"),
}

LABELS = {
    "years": "예측 기간 (년)",
    "growth_pct": "예측 성장률 (%)",
    "discount_pct": "할인율 (%)",
    "terminal_growth_pct": "영구성장률 (%)",
    "fcff": "기준 연간 FCFF",
    "revenue": "최근 12개월 매출",
    "starting_margin_pct": "출발 FCF 마진 (%)",
    "target_margin_pct": "예측 마지막 해 FCF 마진 (%)",
    "net_debt": "순부채",
    "shares": "주식 수",
    "price": "현재 주가",
    "eps": "기준 지수 EPS",
    "roe_pct": "ROE (%)",
    "payout_pct": "지급률 (%)",
    "book_per_share": "주당장부가",
    "dividend_per_share": "기준 연간 주당배당금",
}

_FIRM = ("fcff", "net_debt", "shares")
_FIELDS = {
    "index_dcf": ("eps", "growth_pct", "payout_pct", "roe_pct"),
    "fcff_dcf": (*_FIRM, "growth_pct"),
    "reverse_dcf": (*_FIRM, "price"),
    "fcff_recovery": ("net_debt", "shares", "revenue", "growth_pct", "starting_margin_pct", "target_margin_pct"),
    "rim": ("book_per_share", "roe_pct", "payout_pct"),
    "ddm": ("dividend_per_share", "growth_pct"),
}


class ValuationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    method: Literal["index_dcf", "fcff_dcf", "fcff_recovery", "reverse_dcf", "rim", "ddm"]
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    years: int = Field(default=5, ge=1, le=30)
    discount_pct: float = Field(gt=0, le=100)
    terminal_mode: Literal["standard", "zero", "fixed_payout"] = "standard"
    terminal_growth_pct: float | None = Field(default=None, gt=-100, lt=100)
    growth_pct: float | None = Field(default=None, ge=-99, le=1000)
    revenue: PositiveFloat | None = Field(default=None, le=1e18)
    starting_margin_pct: float | None = Field(default=None, ge=-1000, le=100)
    target_margin_pct: float | None = Field(default=None, gt=0, le=100)
    fcff: PositiveFloat | None = Field(default=None, le=1e18)
    net_debt: float | None = Field(default=None, ge=-1e18, le=1e18)
    shares: PositiveFloat | None = Field(default=None, ge=1e-12, le=1e18)
    price: PositiveFloat | None = Field(default=None, le=1e18)
    eps: PositiveFloat | None = Field(default=None, le=1e18)
    roe_pct: float | None = Field(default=None, gt=-100, le=100)
    payout_pct: float | None = Field(default=None, ge=0, le=100)
    book_per_share: PositiveFloat | None = Field(default=None, le=1e18)
    dividend_per_share: PositiveFloat | None = Field(default=None, le=1e18)

    @model_validator(mode="before")
    @classmethod
    def reject_booleans(cls, data):
        if isinstance(data, dict) and any(isinstance(value, bool) for value in data.values()):
            raise ValueError("숫자 입력에는 참·거짓을 사용할 수 없습니다.")
        return data


def _validate(a: ValuationRequest) -> None:
    required = _FIELDS[a.method]
    if a.terminal_mode == "zero":
        if a.method != "rim" or a.terminal_growth_pct not in (None, 0):
            raise ValueError("잔여이익 소멸은 RIM 전용이며 영구성장률을 적용하지 않습니다.")
    elif a.terminal_growth_pct is None:
        raise ValueError("영구성장률을 입력하세요.")
    if a.terminal_mode == "fixed_payout":
        if a.method != "index_dcf":
            raise ValueError("고정 환원율은 Index DCF에만 적용합니다.")
        required = tuple(key for key in required if key != "roe_pct")
    for key, label in LABELS.items():
        if key in {"years", "discount_pct", "terminal_growth_pct"}:
            continue
        if key in required and getattr(a, key) is None:
            raise ValueError(f"{label} 값을 입력하세요.")
        optional = a.method in ("fcff_dcf", "fcff_recovery") and key == "price"
        if key not in required and not optional and getattr(a, key) is not None:
            raise ValueError(f"{METHODS[a.method][0]} 계산에는 {label} 입력을 사용하지 않습니다.")
    if a.terminal_mode == "zero":
        return
    assert a.terminal_growth_pct is not None
    if a.discount_pct - a.terminal_growth_pct < 1e-8:
        raise ValueError("할인율은 영구성장률보다 높아야 합니다.")
    if a.method == "index_dcf" and a.terminal_mode == "standard" and not 0 <= a.terminal_growth_pct < (a.roe_pct or 0):
        raise ValueError("지수 영구성장률은 0 이상이며 정상 ROE보다 낮아야 합니다.")


def recovery_projection(
    a: ValuationRequest, growth: float, end_margin: float,
) -> list[tuple[int, float, float, float]]:
    """Annual sales, margin and FCFF proxy from t=0 through the explicit horizon."""
    assert a.revenue is not None and a.starting_margin_pct is not None
    start_margin = a.starting_margin_pct / 100
    rows = []
    for year in range(a.years + 1):
        sales = a.revenue * (1 + growth) ** year
        margin = start_margin + (end_margin - start_margin) * year / a.years
        rows.append((year, sales, margin, sales * margin))
    return rows


def _recovery_values(a: ValuationRequest, growth: float, end_margin: float) -> tuple[float, float]:
    assert a.terminal_growth_pct is not None
    discount = a.discount_pct / 100
    terminal = a.terminal_growth_pct / 100
    rows = recovery_projection(a, growth, end_margin)
    forecast = sum(flow / (1 + discount) ** year for year, _, _, flow in rows[1:])
    return forecast, rows[-1][3] * (1 + terminal) / (discount - terminal) / (1 + discount) ** a.years


def _present_values(a: ValuationRequest, growth: float) -> tuple[float, float]:
    """Return PV of the forecast and continuing streams, in the input's base unit."""
    if a.method == "fcff_recovery":
        assert a.target_margin_pct is not None
        return _recovery_values(a, growth, a.target_margin_pct / 100)
    discount = a.discount_pct / 100
    terminal = (a.terminal_growth_pct or 0) / 100
    amount = a.fcff or a.eps or a.dividend_per_share or a.book_per_share
    assert amount is not None  # Method-specific base checked in _validate.
    payout = (a.payout_pct or 0) / 100
    roe = (a.roe_pct or 0) / 100
    forecast = 0.0
    for year in range(1, a.years + 1):
        if a.method == "rim":
            flow = amount * (roe - discount)
            amount *= 1 + roe * (1 - payout)
        else:
            amount *= 1 + growth
            flow = amount * payout if a.method == "index_dcf" else amount
        forecast += flow / (1 + discount) ** year
    if a.terminal_mode == "zero":
        return forecast, 0.0
    if a.method == "rim":
        # First continuing residual income uses closing book from the last forecast.
        next_flow = amount * (roe - discount)
    else:
        next_flow = amount * (1 + terminal)
        if a.method == "index_dcf":
            next_flow *= payout if a.terminal_mode == "fixed_payout" else 1 - terminal / roe
    continuing = next_flow / (discount - terminal) / (1 + discount) ** a.years
    return forecast, continuing


class NoSolution(ValueError):
    pass


def _implied_growth(a: ValuationRequest) -> float:
    # Positive FCFF makes firm value strictly increasing in forecast growth.
    assert a.price is not None and a.shares is not None and a.net_debt is not None
    target = a.price * a.shares + a.net_debt
    if isclose(sum(_present_values(a, 0)), target, rel_tol=1e-14):
        return 0.0  # Avoid a spurious negative zero in displayed sensitivity.
    low, high = -0.99, 10.0
    if target < sum(_present_values(a, low)) or target > sum(_present_values(a, high)):
        raise NoSolution("연간 FCFF 성장률 −99%~1,000% 범위에서 현재가를 설명하는 해가 없습니다.")
    for _ in range(100):
        mid = (low + high) / 2
        value = sum(_present_values(a, mid))
        if isclose(value, target, rel_tol=1e-12):
            return mid
        if value < target:
            low = mid
        else:
            high = mid
    raise NoSolution("역산 오차 한도 내에서 해를 찾지 못했습니다.")


def _estimate(a: ValuationRequest) -> dict:
    _validate(a)
    reverse = a.method == "reverse_dcf"
    growth = _implied_growth(a) if reverse else (a.growth_pct or 0) / 100
    forecast, continuing = _present_values(a, growth)
    total = forecast + continuing
    row = {"forecastPV": forecast, "terminalPV": continuing}
    if a.method in ("fcff_dcf", "fcff_recovery", "reverse_dcf"):
        assert a.shares is not None and a.net_debt is not None
        equity = total - a.net_debt
        per_share = equity / a.shares
        if reverse and (a.price is None or not isclose(per_share, a.price, rel_tol=1e-7)):
            raise NoSolution("주당가치 검산 오차가 커서 역산 결과를 제시할 수 없습니다.")
        row.update(enterpriseValue=total, equityValue=equity, perShare=per_share)
        total = growth * 100 if reverse else per_share
    elif a.method == "rim":
        assert a.book_per_share is not None
        total += a.book_per_share
    return {**row, "value": total}


def _sensitivity(a: ValuationRequest) -> list[list[str]]:
    field = "roe_pct" if a.terminal_mode == "zero" else "terminal_growth_pct"
    anchor = getattr(a, field)
    rows = []
    for shift in (-1, 0, 1):
        rate = a.discount_pct + shift
        row = [f"{rate:g}%"]
        for delta in (-0.5, 0, 0.5):
            try:
                case = ValuationRequest.model_validate({
                    **a.model_dump(), "discount_pct": rate,
                    field: anchor + delta,
                })
                row.append(f"{_estimate(case)['value']:,.2f}")
            except ValueError:
                row.append("산출 불가")
        rows.append(row)
    return rows


def recovery_required_margin(a: ValuationRequest) -> float | None:
    if a.price is None or a.shares is None or a.net_debt is None:
        return None
    # At fixed sales growth, enterprise value is affine in the final margin.
    growth = (a.growth_pct or 0) / 100
    floor = sum(_recovery_values(a, growth, 0))
    ceiling = sum(_recovery_values(a, growth, 1))
    if ceiling <= floor:
        return None
    required = 100 * (a.price * a.shares + a.net_debt - floor) / (ceiling - floor)
    return required if 0 < required <= 100 else None


def _recovery_disclosure(a: ValuationRequest) -> list[list[str]]:
    assert a.revenue is not None and a.starting_margin_pct is not None and a.target_margin_pct is not None
    growth = (a.growth_pct or 0) / 100
    first_sales = a.revenue * (1 + growth)
    first_margin = a.starting_margin_pct + (a.target_margin_pct - a.starting_margin_pct) / a.years
    rows = [
        ["1년 차 가정 매출", f"{first_sales:,.2f}", a.currency],
        ["1년 차 가정 FCF 마진", f"{first_margin:,.2f}", "%"],
    ]
    if a.price is not None and a.shares is not None and a.net_debt is not None:
        required = recovery_required_margin(a)
        rows.append([
            "입력 주가를 설명할 예측 마지막 해 FCF 마진 · 매출 성장률 고정",
            f"{required:,.5f}" if required is not None else "설정 범위 밖",
            "%",
        ])
    return rows


def _comparison(a: ValuationRequest, value: float) -> tuple[str, list[list[str]]]:
    if a.price is None:
        return "", []
    price = a.price
    percent = 100 * (value - price) / price
    unit = f"{a.currency}/주"
    if not isfinite(percent):
        return (
            "모형 가치와 입력 비교 가격의 차이가 표시 범위를 벗어났습니다.",
            [
                ["입력 비교 가격", f"{price:.6g}", unit],
                ["입력 비교 가격 대비 차이", "표시 범위 밖", "%"],
            ],
        )
    return (
        f"입력 비교 가격 {price:,.2f} {unit} 대비 모형 주당가치 {value:,.2f} {unit} · {percent:+z,.2f}%.",
        [
            ["입력 비교 가격", f"{price:,.2f}", unit],
            ["입력 비교 가격 대비 차이", f"{percent:+z,.2f}", "%"],
        ],
    )


def _fcff_reactive(a: ValuationRequest, row: dict) -> dict:
    """Use the current inputs for the conclusion and every dependent display."""
    assert a.net_debt is not None and a.shares is not None
    growth = (a.growth_pct or 0) / 100
    comparison, market_rows = _comparison(a, row["perShare"])
    years = [f"{year}년 차" if year else "기준" for year in range(a.years + 1)]
    unit = a.currency
    if a.method == "fcff_recovery":
        assert a.target_margin_pct is not None
        projection = recovery_projection(a, growth, a.target_margin_pct / 100)
        chart = [{"시점": label, "가정 FCF 마진": margin * 100}
                 for label, (_, _, margin, _) in zip(years, projection, strict=True)]
        table = [[label, f"{sales:,.2f}", f"{margin * 100:z,.2f}", f"{flow:z,.2f}"]
                 for label, (_, sales, margin, flow) in zip(years, projection, strict=True)]
        _, year1_sales, year1_margin, _ = projection[1]
        monitor = (
            f"다음 공시 점검 · 1년 차 모형 기준은 매출 {year1_sales:,.2f} {unit}, "
            f"FCF 마진 {year1_margin * 100:z.2f}%입니다. 실제 최근 12개월 매출과 "
            "(영업현금흐름 − 현금 설비투자) ÷ 매출을 같은 기준으로 확인하세요. "
            "회복이 늦어지거나 일회성 운전자본 유입을 빼면 마진이 기준을 밑도는 경우 가정을 재검토하세요."
        )
        limits = (
            "현재 입력은 매출 성장과 마진 회복을 별도로 가정합니다. "
            "영구 구간의 최종 마진은 고정하며, FCF를 FCFF 대용치로 쓰므로 이자·리스·희석 효과는 별도로 확인하세요."
        )
    else:
        assert a.fcff is not None
        flow, path = a.fcff, [a.fcff]
        for _ in range(a.years):
            flow *= 1 + growth
            path.append(flow)
        chart = [{"시점": label, "가정 FCFF": value}
                 for label, value in zip(years, path, strict=True)]
        table = [[label, f"{value:,.2f}"] for label, value in zip(years, path, strict=True)]
        if a.price is not None:
            required = (
                (a.price * a.shares + a.net_debt) * a.fcff / row["enterpriseValue"]
                if row["enterpriseValue"] > 0 else 0
            )
            market_rows.append([
                "입력 비교 가격을 설명할 기준 FCFF · 나머지 가정 고정",
                f"{required:,.2f}" if required > 0 and isfinite(required) else "설정 범위 밖",
                unit,
            ])
        monitor = (
            f"다음 공시 점검 · 1년 차 모형 FCFF는 {path[1]:,.2f} {unit}입니다. "
            "같은 회계 정의의 최근 12개월 현금흐름을 비교하세요. "
            "정상화 수준에 못 미치거나 개선이 운전자본의 일회성 유입에 기대는 경우 출발값을 재검토하세요."
        )
        limits = (
            "입력한 기준 FCFF에서 예측 성장이 시작한다고 가정합니다. "
            "정상화가 늦어지거나 실제 순부채·주식 수가 다르면 주당가치가 달라집니다."
        )
    return {
        "comparison": comparison,
        "marketRows": market_rows,
        "monitor": monitor,
        "limits": limits,
        "projectionTable": table,
        "projectionChart": chart,
        "appliedInputs": a.model_dump(exclude_none=True),
    }


def value_scenario(a: ValuationRequest) -> dict:
    title, methodology = METHODS[a.method]
    if a.terminal_mode == "zero":
        methodology += ". 예측 기간 종료 후 잔여이익은 0, 잔존가치도 0으로 가정"
    elif a.terminal_mode == "fixed_payout":
        methodology = "지수 EPS × 총주주환원율을 할인. 영구성장 구간에도 같은 환원율 고정"
    unit = {"index_dcf": "지수 포인트", "reverse_dcf": "%"}.get(a.method, f"{a.currency}/주")
    base = {"methodology": methodology, "unit": unit, "summary": "", "rows": [], "table": [], "sensitivity": []}
    try:
        row = _estimate(a)
    except ValueError as error:
        status = "no_solution" if isinstance(error, NoSolution) else "invalid"
        return {**base, "status": status, "error": str(error), "summary": str(error)}
    basis = a.currency if a.method in ("fcff_dcf", "fcff_recovery", "reverse_dcf") else unit
    table = [
        ["예측 기간 현재가치", f"{row['forecastPV']:,.2f}", basis],
        ["잔존가치의 현재가치", f"{row['terminalPV']:,.2f}", basis],
    ]
    if "enterpriseValue" in row:
        table.extend([
            ["기업가치", f"{row['enterpriseValue']:,.2f}", basis],
            ["차감할 순부채", f"{a.net_debt:,.2f}", basis],
            ["주주가치", f"{row['equityValue']:,.2f}", basis],
            ["주당가치", f"{row['perShare']:,.2f}", f"{basis}/주"],
        ])
    reactive = {}
    if a.method in ("fcff_dcf", "fcff_recovery"):
        reactive = _fcff_reactive(a, row)
        table.extend(reactive.pop("marketRows"))
    if a.method == "fcff_recovery":
        table.extend(_recovery_disclosure(a))
    if a.method == "rim":
        table.append(["기초 주당장부가", f"{a.book_per_share:,.2f}", unit])
    metric = "내재 연간 FCFF 성장률" if a.method == "reverse_dcf" else "추정 가치"
    return {
        **base, **reactive, "status": "ready", "rows": [row], "table": table,
        "summary": f"{title} · {metric} {row['value']:,.2f} {unit}",
        "sensitivity": _sensitivity(a),
        "sensitivityAxis": "ROE" if a.terminal_mode == "zero" else "영구성장률",
    }
