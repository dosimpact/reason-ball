"""Explain financial hypotheses using only explicit, comparable scenario inputs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class HypothesisPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    label: str | None = Field(default=None, max_length=50)
    revenue: float | None = Field(default=None, ge=0, le=1e18)
    ocf: float | None = Field(default=None, ge=-1e18, le=1e18)
    capex: float | None = Field(default=None, ge=0, le=1e18)
    reported_fcf: float | None = Field(default=None, ge=-1e18, le=1e18)
    recurring_ocf_adjustment: float | None = Field(
        default=None,
        ge=-1e18,
        le=1e18,
        description="One-time cash explicitly included in OCF. Inflow positive, outflow negative; 0 only when explicitly absent.",
    )
    sbc: float | None = Field(default=None, ge=0, le=1e18)
    buyback: float | None = Field(default=None, ge=0, le=1e18)
    dividends: float | None = Field(default=None, ge=0, le=1e18)
    net_income: float | None = Field(default=None, ge=-1e18, le=1e18)
    avg_equity: float | None = Field(default=None, ge=-1e18, le=1e18)
    opening_equity: float | None = Field(default=None, ge=-1e18, le=1e18)
    closing_equity: float | None = Field(default=None, ge=-1e18, le=1e18)
    roe_pct: float | None = Field(default=None, ge=-10000, le=10000)
    avg_diluted_shares: float | None = Field(default=None, gt=0, le=1e18)
    ending_shares: float | None = Field(default=None, gt=0, le=1e18)
    repurchased_shares: float | None = Field(default=None, ge=0, le=1e18)
    issued_shares: float | None = Field(default=None, ge=0, le=1e18)

    @model_validator(mode="before")
    @classmethod
    def forbid_booleans(cls, data):
        if isinstance(data, dict) and any(
            isinstance(value, bool) for value in data.values()
        ):
            raise ValueError("숫자 입력에는 참·거짓을 사용하지 않습니다.")
        return data


class HypothesisInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: HypothesisPeriod
    prior: HypothesisPeriod = Field(default_factory=HypothesisPeriod)
    currency: Literal["KRW", "USD", "EUR", "JPY", "GBP"] | None = None
    amount_unit: str = Field(
        default="사용자 공통 금액 단위", min_length=1, max_length=30
    )
    shares_unit: str = Field(default="주", min_length=1, max_length=30)
    comparison_basis: Literal["comparable", "unspecified", "mismatch"] = "unspecified"
    source_notes: list[str] = Field(default_factory=list, max_length=10)


_RAW = {
    "revenue": "매출",
    "ocf": "영업현금흐름",
    "capex": "현금 설비투자",
    "reported_fcf": "회사 제시 FCF",
    "recurring_ocf_adjustment": "영업현금에 포함된 일회성 현금",
    "sbc": "주식보상",
    "buyback": "자사주 매입액",
    "dividends": "현금배당액",
    "net_income": "순이익",
    "avg_equity": "평균 자기자본",
    "opening_equity": "기초 자기자본",
    "closing_equity": "기말 자기자본",
    "roe_pct": "제시 ROE",
    "avg_diluted_shares": "희석 가중평균 주식 수",
    "ending_shares": "기말 주식 수",
    "repurchased_shares": "매입 주식 수",
    "issued_shares": "발행 주식 수",
}
_SHARES = {"avg_diluted_shares", "ending_shares", "repurchased_shares", "issued_shares"}


def _money(value):
    return "미제공" if value is None else f"{value:z,.4f}".rstrip("0").rstrip(".")


def _rate(value):
    return "미산출" if value is None else f"{value:z.2f}%"


def _minus(left, right):
    return None if left is None or right is None else left - right


def _margin(numerator, denominator):
    return (
        None
        if numerator is None or denominator is None or denominator <= 0
        else 100 * numerator / denominator
    )


def _equity(period):
    if period.avg_equity is not None:
        return period.avg_equity
    if period.opening_equity is not None and period.closing_equity is not None:
        return (period.opening_equity + period.closing_equity) / 2
    return None


def _metrics(period):
    fcf = _minus(period.ocf, period.capex)
    recurring_ocf = _minus(period.ocf, period.recurring_ocf_adjustment)
    recurring_fcf = _minus(recurring_ocf, period.capex)
    return {
        "fcf": fcf,
        "ocf_margin": _margin(period.ocf, period.revenue),
        "fcf_margin": _margin(fcf, period.revenue),
        "capex_ratio": _margin(period.capex, period.revenue),
        "reported_gap": _minus(period.reported_fcf, fcf),
        "recurring_ocf": recurring_ocf,
        "recurring_fcf": recurring_fcf,
        "recurring_margin": _margin(recurring_fcf, period.revenue),
        "roe_basis": _equity(period),
        "roe": _margin(period.net_income, _equity(period)),
        "net_issued": _minus(period.issued_shares, period.repurchased_shares),
    }


def _change_notes(inputs, prior, current):
    old, new = inputs.prior, inputs.current
    notes = []
    if inputs.comparison_basis == "mismatch":
        return [
            "기간 길이 또는 범위가 다르므로 증감과 추세 판정을 보류합니다. 동일 범위의 비교기간을 확보해야 합니다."
        ]
    when = (
        "비교 기간의 길이와 회계 범위가 같다면, "
        if inputs.comparison_basis == "unspecified"
        else ""
    )
    old_sales, new_sales = old.revenue, new.revenue
    if new_sales is not None and old_sales:
        delta = _minus(new_sales, old_sales)
        notes.append(f"{when}매출 증감률은 {_rate(_margin(delta, old_sales))}입니다.")
    cfo_change = _minus(new.ocf, old.ocf)
    capex_change = _minus(new.capex, old.capex)
    if cfo_change is not None and capex_change is not None:
        flow_change = cfo_change - capex_change
        notes.append(
            f"{when}표준 FCF 변화 {_money(flow_change)} = 영업현금 변화 {_money(cfo_change)} − 설비투자 변화 {_money(capex_change)} ({inputs.amount_unit})."
        )
        if cfo_change > 0 and flow_change < 0:
            notes.append(
                "가장 강한 반대 해석은 영업현금 총액은 증가했고, 설비투자 증가 폭이 더 커 자유현금이 줄었다는 설명입니다. "
                "다만 투자와 현금흐름의 산술 관계만 확인되며, 투자가 다음 기간에 현금을 만들지는 아직 검증되지 않았습니다."
            )
        elif cfo_change < 0:
            notes.append(
                "영업현금도 줄어 설비투자만으로 설명하기 어렵습니다. 채권·재고 회수나 매입채무 결제 시점이 일시 원인이라면 "
                "다음 공시의 영업현금과 운전자본 기여에서 반전이 나타나야 합니다."
            )
    for key, label in (
        ("fcf_margin", "표준 FCF 마진"),
        ("recurring_margin", "일회성 제외 FCF 마진"),
    ):
        change = _minus(current[key], prior[key])
        if change is not None:
            notes.append(f"{when}{label} 변화는 {change:+z.2f}%p입니다.")
    if (
        all(
            v is not None
            for v in (
                old.net_income,
                new.net_income,
                prior["roe_basis"],
                current["roe_basis"],
            )
        )
        and prior["roe_basis"] > 0
        and current["roe_basis"] > 0
    ):
        numerator = 100 * (new.net_income - old.net_income) / prior["roe_basis"]
        denominator = (
            100 * new.net_income * (1 / current["roe_basis"] - 1 / prior["roe_basis"])
        )
        notes.append(
            f"{when}ROE 변화 {numerator + denominator:+z.2f}%p = 순이익 효과 {numerator:+z.2f}%p + 평균 자본 변화 효과 {denominator:+z.2f}%p."
        )
        if denominator > 0:
            notes.append(
                "ROE 상승의 대안은 이익 성장보다 평균 자본 축소입니다. 자사주 매입만으로 원인을 귀속하려면 배당·손익·기타 자본변동을 대조해야 합니다."
            )
    diluted_change = _minus(new.avg_diluted_shares, old.avg_diluted_shares)
    if diluted_change is not None:
        notes.append(
            f"{when}희석 가중평균 주식 수가 {_rate(_margin(diluted_change, old.avg_diluted_shares))} 변했습니다. "
            "순이익이 같다면 주식 수 증가율만큼 분모가 커지므로 주당순이익은 낮아집니다."
        )
    share_change = _minus(new.ending_shares, old.ending_shares)
    if share_change is not None:
        notes.append(
            f"{when}기말 주식 수 변화는 {_money(share_change)} {inputs.shares_unit}입니다. "
            "가중평균 희석 주식 수와 기말 주식 수의 수치는 같은 지표로 비교하지 않습니다."
        )
        if current["net_issued"] is not None:
            remainder = share_change - current["net_issued"]
            notes.append(
                f"발행 − 매입을 적용한 후 주식 수 차이 {_money(remainder)} {inputs.shares_unit}. 차이가 남으면 주식소각·거래 시점·기타 변동을 대조해야 합니다."
            )
    return notes


def _reversal_conditions(inputs, prior, current):
    new = inputs.current
    notes = []
    if (
        inputs.comparison_basis != "mismatch"
        and prior["fcf_margin"] is not None
        and new.revenue
        and new.capex is not None
    ):
        floor = new.capex + new.revenue * prior["fcf_margin"] / 100
        notes.append(
            f"표준 FCF 마진이 비교 기간 수준을 회복하려면, 매출과 설비투자가 입력값에 머물 경우 영업현금이 "
            f"{_money(floor)} {inputs.amount_unit} 이상이어야 합니다. 실제 다음 공시에서는 새 매출과 설비투자에 맞춰 기준을 다시 계산하세요."
        )
    if (
        inputs.comparison_basis != "mismatch"
        and prior["recurring_margin"] is not None
        and new.revenue
        and new.capex is not None
    ):
        floor = new.capex + new.revenue * prior["recurring_margin"] / 100
        notes.append(
            f"반복 현금창출이 비교 기간 수준이라는 가설은 일회성을 뺀 영업현금 {_money(floor)} {inputs.amount_unit} 이상에서 성립합니다. "
            "다음 공시에서 자산 처분·지원금·운전자본 반전의 분류와 지속 여부를 확인하세요."
        )
    elif (
        inputs.comparison_basis != "mismatch"
        and current["recurring_margin"] is not None
        and prior["fcf"] is not None
        and inputs.prior.revenue
    ):
        threshold = (
            prior["fcf"] - inputs.prior.revenue * current["recurring_margin"] / 100
        )
        notes.append(
            f"이전 기간의 일회성 영업현금이 {_money(threshold)} {inputs.amount_unit} 이상이었다면 일회성 제외 FCF 마진의 악화 판단이 뒤집힙니다. "
            "이전 기간의 일회성 순현금이 미제공이므로 임계값만 제시합니다."
        )
    elif new.ocf is not None:
        notes.append(
            "다음 공시에서 영업현금의 일회성 조정과 운전자본 분해를 확인한 뒤, "
            "일회성 제외 영업현금 − 현금 설비투자가 같은 기간 기준으로 회복하는지 보세요."
        )
    if current["net_issued"] is not None:
        notes.append(
            f"매입으로 순주식 수가 줄려면 주식 발행이 {_money(new.repurchased_shares)} {inputs.shares_unit}보다 적어야 합니다. "
            "옵션·주식보상 및 기타 발행을 포함한 다음 공시의 희석 가중평균 주식 수도 별도로 확인하세요."
        )
    elif new.buyback is not None or new.sbc is not None:
        notes.append(
            "주식 수 감소 가설을 검증하려면 실제 매입 주식 수가 보상·전환 등 당기 발행을 얼마나 상쇄했는지 대조하세요. "
            "주식보상 금액과 자사주 매입액만으로 희석률을 계산할 수 없습니다."
        )
    if current["roe"] is not None and current["roe_basis"] > 0:
        if inputs.comparison_basis != "mismatch" and prior["roe"] is not None:
            minimum = current["roe_basis"] * prior["roe"] / 100
            notes.append(
                f"현재 평균 자본을 고정하면 이전 ROE 이상의 순이익 기준은 {_money(minimum)} {inputs.amount_unit}입니다. "
                "다음 공시에서 평균 자본과 순이익을 함께 대조해 자본 축소만의 효과인지 확인하세요."
            )
        else:
            notes.append(
                "다음 기간 ROE를 순이익과 평균 자본으로 나눠, 이익 증대 없이 자본 축소만으로 높아졌는지 확인하세요."
            )
    return notes


def assess_inputs(inputs: HypothesisInputs | dict) -> dict:
    case = (
        inputs
        if isinstance(inputs, HypothesisInputs)
        else HypothesisInputs.model_validate(inputs)
    )
    old, new = case.prior, case.current
    prior, current = _metrics(old), _metrics(new)
    rows, facts, caveats = [], [], []
    for key, label in _RAW.items():
        previous, latest = getattr(old, key), getattr(new, key)
        if previous is None and latest is None:
            continue
        unit = (
            "%"
            if key == "roe_pct"
            else case.shares_unit
            if key in _SHARES
            else case.amount_unit
        )
        rows.append([label, _money(previous), _money(latest), unit, "사용자 가정", []])
    calc = {
        "fcf": ("표준 FCF", "영업현금 − 현금 설비투자"),
        "ocf_margin": ("영업현금 마진", "영업현금 / 매출 × 100"),
        "fcf_margin": ("표준 FCF 마진", "표준 FCF / 매출 × 100"),
        "capex_ratio": ("설비투자 비중", "현금 설비투자 / 매출 × 100"),
        "reported_gap": ("회사 제시 FCF 차이", "회사 제시 FCF − 표준 FCF"),
        "recurring_ocf": (
            "일회성 제외 영업현금",
            "영업현금 − 이미 포함된 일회성 순현금",
        ),
        "recurring_fcf": ("일회성 제외 FCF", "일회성 제외 영업현금 − 현금 설비투자"),
        "recurring_margin": ("일회성 제외 FCF 마진", "일회성 제외 FCF / 매출 × 100"),
        "roe_basis": (
            "ROE 평균 자본 기준",
            "제시 평균 자본, 미제공 시 기초·기말 단순 평균",
        ),
        "roe": ("계산 ROE", "순이익 / 양수 평균 자본 × 100"),
        "net_issued": ("순주식 발행량", "발행 주식 수 − 매입 주식 수"),
    }
    for key, (label, formula) in calc.items():
        previous, latest = prior[key], current[key]
        if previous is None and latest is None:
            continue
        unit = (
            "%"
            if key.endswith(("margin", "ratio", "roe"))
            else case.shares_unit
            if key == "net_issued"
            else case.amount_unit
        )
        rows.append([label, _money(previous), _money(latest), unit, formula, []])
    if current["fcf"] is not None:
        detail = f"표준 FCF {_money(current['fcf'])} {case.amount_unit}"
        if current["fcf_margin"] is not None:
            detail += f" · 매출 대비 {_rate(current['fcf_margin'])}"
        if current["recurring_fcf"] is not None:
            detail += f", 영업현금 내 일회성 조정 후 {_money(current['recurring_fcf'])} {case.amount_unit}"
        facts.append(detail + ".")
        if new.recurring_ocf_adjustment is None:
            caveats.append(
                "현재 영업현금에 들어간 일회성 현금이 명시되지 않아 반복 FCF는 미산출입니다."
            )
    elif new.ocf is not None or new.capex is not None:
        caveats.append(
            "영업현금과 현금 설비투자가 모두 확인되어야 표준 FCF를 계산할 수 있습니다."
        )
    if current["reported_gap"] is not None:
        gap = current["reported_gap"]
        caveats.append(
            f"회사 제시 FCF와 표준 FCF의 차이는 {_money(gap)} {case.amount_unit}입니다. 공개 조정표와 같은 기간의 분류가 있어야 차이의 원인을 확인할 수 있습니다."
        )
        if gap == new.sbc and gap:
            caveats.append(
                "차이가 주식보상과 같습니다. 이미 영업현금에 반영된 보상을 재가산하는 경우 중복이지만, 금액 일치만으로 원인을 확정할 수 없습니다."
            )
    if current["roe"] is not None:
        facts.append(f"계산 ROE는 {_rate(current['roe'])}입니다.")
        if new.roe_pct is not None and abs(new.roe_pct - current["roe"]) > 0.05:
            caveats.append(
                "입력된 ROE와 순이익 / 평균 자본이 일치하지 않습니다. 연결·지배주주 범위와 평균 자본 산식을 먼저 대조하세요."
            )
    elif any(
        value is not None for value in (new.avg_equity, new.roe_pct, new.net_income)
    ):
        caveats.append(
            "ROE 검산에는 같은 기간 순이익과 양수 평균 자기자본이 필요합니다."
        )
    if new.buyback is not None:
        base = (
            current["recurring_fcf"]
            if current["recurring_fcf"] is not None
            else current["fcf"]
        )
        if base is not None:
            gap = base - new.buyback
            label = (
                "일회성 제외 FCF"
                if current["recurring_fcf"] is not None
                else "표준 FCF"
            )
            facts.append(
                f"{label}에서 자사주 매입액을 차감한 잔액은 {_money(gap)} {case.amount_unit}입니다."
            )
            if gap < 0:
                caveats.append(
                    "해당 FCF로 매입액을 충당하지 못했습니다. 기존 현금과 차입·자산매각 등 조달 재원을 별도로 확인하세요."
                )
    if current["net_issued"] is not None:
        facts.append(
            f"발행 − 매입은 {_money(current['net_issued'])} {case.shares_unit}입니다. 기타 주식 변동은 포함하지 않습니다."
        )
    comparisons = _change_notes(case, prior, current)
    thresholds = _reversal_conditions(case, prior, current)
    missing = [
        label
        for key, label in {
            "ocf": "영업현금",
            "capex": "현금 설비투자",
            "revenue": "매출",
            "recurring_ocf_adjustment": "일회성 영업현금",
        }.items()
        if getattr(new, key) is None
    ]
    if missing and any(
        getattr(new, k) is not None for k in ("ocf", "capex", "revenue", "reported_fcf")
    ):
        caveats.append("최근 기간 계산의 결측 · " + ", ".join(missing) + ".")
    if case.comparison_basis == "unspecified" and any(
        getattr(old, k) is not None for k in _RAW
    ):
        caveats.append(
            "비교 기간 길이와 회계 범위는 명시되지 않았습니다. 기간 간 해석은 같은 기준이라는 조건에 한합니다."
        )
    summary = facts + comparisons + caveats + thresholds
    if not summary:
        summary = [
            "수치만으로 가설을 판단할 근거가 부족합니다. 같은 기간의 원자료와 비교 기준을 명시해 주세요."
        ]
    return {
        "status": "ready" if rows else "no_data",
        "headers": [
            "항목",
            old.label or "비교 기간",
            new.label or "최근 기간",
            "단위",
            "검산 근거",
            "출처",
        ],
        "rows": rows,
        "summary": summary,
        "notes": summary
        + case.source_notes
        + [
            "입력과 계산은 사용자 가정입니다. 표준 FCF와 FCFF는 정의가 다르며, 세후 이자·비영업 항목을 확인하기 전에는 기업가치 할인율에 바로 적용하지 않습니다."
        ],
        "models": [],
        "sources": [],
        "calculations": {"prior": prior, "current": current},
    }
