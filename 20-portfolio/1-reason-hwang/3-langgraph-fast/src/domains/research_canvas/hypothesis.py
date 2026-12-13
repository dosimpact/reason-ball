"""Explain financial hypotheses using only explicit, comparable scenario inputs."""

import math
import re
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
    working_capital_ocf_effect: float | None = Field(
        default=None,
        ge=-1e18,
        le=1e18,
        description="Signed cash effect of working capital explicitly included in OCF",
    )
    sbc: float | None = Field(default=None, ge=0, le=1e18)
    buyback: float | None = Field(default=None, ge=0, le=1e18)
    dividends: float | None = Field(default=None, ge=0, le=1e18)
    net_income: float | None = Field(default=None, ge=-1e18, le=1e18)
    avg_assets: float | None = Field(default=None, gt=0, le=1e18)
    roa_pct: float | None = Field(default=None, ge=-10000, le=10000)
    equity_multiplier: float | None = Field(default=None, gt=0, le=1e6)
    net_debt: float | None = Field(default=None, ge=-1e18, le=1e18)
    avg_shares: float | None = Field(default=None, gt=0, le=1e18)
    share_count: float | None = Field(default=None, gt=0, le=1e18)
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
    amount_scale: float | None = Field(default=None, gt=0, le=1e12)
    shares_scale: float | None = Field(default=None, gt=0, le=1e12)
    comparison_basis: Literal["comparable", "unspecified", "mismatch"] = "unspecified"
    source_notes: list[str] = Field(default_factory=list, max_length=10)


_RAW = {
    "revenue": "매출",
    "ocf": "영업현금흐름",
    "capex": "현금 설비투자",
    "reported_fcf": "회사 제시 FCF",
    "recurring_ocf_adjustment": "영업현금에 포함된 일회성 현금",
    "working_capital_ocf_effect": "영업현금 내 운전자본 현금효과",
    "sbc": "주식보상",
    "buyback": "자사주 매입액",
    "dividends": "현금배당액",
    "net_income": "순이익",
    "avg_assets": "평균 총자산",
    "roa_pct": "제시 ROA",
    "equity_multiplier": "제시 자산 / 자기자본 배율",
    "net_debt": "순부채",
    "avg_shares": "가중평균 주식 수",
    "share_count": "입력 주식 수 · 평균·기말 구분 미제공",
    "avg_equity": "평균 자기자본",
    "opening_equity": "기초 자기자본",
    "closing_equity": "기말 자기자본",
    "roe_pct": "제시 ROE",
    "avg_diluted_shares": "희석 가중평균 주식 수",
    "ending_shares": "기말 주식 수",
    "repurchased_shares": "매입 주식 수",
    "issued_shares": "발행 주식 수",
}
_SHARES = {
    "avg_diluted_shares",
    "ending_shares",
    "repurchased_shares",
    "issued_shares",
    "share_count",
    "avg_shares",
}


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


def _assets(period):
    equity = _equity(period)
    if period.avg_assets is not None:
        return period.avg_assets
    if equity is not None and equity > 0 and period.equity_multiplier is not None:
        return equity * period.equity_multiplier
    return None


def _leverage(period):
    equity, assets = _equity(period), _assets(period)
    if equity is not None and equity > 0 and assets is not None:
        return assets / equity, "평균 자산 / 평균 자기자본"
    if period.equity_multiplier is not None:
        return period.equity_multiplier, "사용자 제시 자산 / 자기자본 배율"
    if period.roa_pct and period.roe_pct and period.roe_pct / period.roa_pct > 0:
        return (
            period.roe_pct / period.roa_pct,
            "ROE ÷ ROA · 동일 순이익과 평균 잔액 기준이라는 조건",
        )
    return None, None


def _cash_tests(inputs, prior, current):
    """Own-history tests hold current revenue and use the same cash definition."""
    old, new = inputs.prior, inputs.current
    if inputs.comparison_basis == "mismatch":
        return {}
    result = {}
    if new.revenue:
        # Compare adjusted inputs only when both periods explicitly provide them.
        wc = (
            prior["wc_excluded_ocf"] is not None
            and current["wc_excluded_ocf"] is not None
        )
        adjusted = (
            not wc
            and prior["recurring_ocf"] is not None
            and current["recurring_ocf"] is not None
        )
        cash_basis = "wc_excluded" if wc else "recurring" if adjusted else None
        old_ocf = prior[f"{cash_basis}_ocf"] if cash_basis else old.ocf
        new_ocf = current[f"{cash_basis}_ocf"] if cash_basis else new.ocf
        old_margin = _margin(old_ocf, old.revenue)
        if old_margin is not None and new_ocf is not None:
            floor = old_margin / 100 * new.revenue
            result.update(
                ocf_basis="운전자본 제외"
                if wc
                else "일회성 제외"
                if adjusted
                else "표준",
                prior_ocf_margin=old_margin,
                current_ocf_margin=_margin(new_ocf, new.revenue),
                own_ocf_floor=floor,
                own_ocf_gap=new_ocf - floor,
            )
        prior_fcf_margin = (
            prior[f"{cash_basis}_margin"] if cash_basis else prior["fcf_margin"]
        )
        if prior_fcf_margin is not None and new.capex is not None:
            result["own_fcf_margin_floor_ocf"] = (
                new.capex + new.revenue * prior_fcf_margin / 100
            )
    if old.capex is not None and new.capex is not None and new.ocf is not None:
        cfo = current["recurring_ocf"]
        result.update(
            prior_capex_fixed_fcf=new.ocf - old.capex,
            prior_capex_fixed_recurring_fcf=cfo - old.capex
            if cfo is not None
            else None,
            prior_capex_fixed_wc_excluded_fcf=_minus(
                current["wc_excluded_ocf"], old.capex
            ),
            capex_delta=new.capex - old.capex,
        )
    cfo_delta = _minus(new.ocf, old.ocf)
    wc_delta = _minus(new.working_capital_ocf_effect, old.working_capital_ocf_effect)
    capex_delta = _minus(new.capex, old.capex)
    if cfo_delta is not None and capex_delta is not None:
        result.update(
            ocf_delta=cfo_delta,
            wc_delta=wc_delta,
            standard_fcf_delta=cfo_delta - capex_delta,
        )
        if wc_delta is not None:
            result["wc_excluded_fcf_delta"] = cfo_delta - wc_delta - capex_delta
    return result


def cash_test_notes(tests, amount):
    own = []
    if "own_ocf_floor" in tests:
        gap = tests["own_ocf_gap"]
        own.append(
            f"자체 본업 현금 기준 · 전년 {tests['ocf_basis']} 영업현금 마진 {_rate(tests['prior_ocf_margin'])}, "
            f"현재 {_rate(tests['current_ocf_margin'])}. 현재 매출을 고정하면 동률에 필요한 영업현금은 "
            f"{_money(tests['own_ocf_floor'])} {amount}이며 기준 대비 차이는 {_money(gap)} {amount}입니다. "
            "이 기준 미만이면 회사 자체 현금창출력이 약해진 구간이고 초과하면 개선 구간입니다."
        )
    if "own_fcf_margin_floor_ocf" in tests:
        own.append(
            f"전년의 같은 정의 FCF 마진까지 회복하려면 현재 매출·설비투자에서 영업현금 "
            f"{_money(tests['own_fcf_margin_floor_ocf'])} {amount}이 필요합니다."
        )
    if "prior_capex_fixed_fcf" in tests:
        delta = tests["capex_delta"]
        adjusted = tests["prior_capex_fixed_recurring_fcf"]
        wc_excluded = tests["prior_capex_fixed_wc_excluded_fcf"]
        own.append(
            "투자만 전년 수준에 고정하는 반사실 · 현재 영업현금과 매출을 유지하면 표준 FCF "
            f"{_money(tests['prior_capex_fixed_fcf'])} {amount}"
            + (
                f", 일회성 제외 FCF {_money(adjusted)} {amount}"
                if adjusted is not None
                else ""
            )
            + (
                f", 운전자본 제외 FCF {_money(wc_excluded)} {amount}"
                if wc_excluded is not None
                else ""
            )
            + f"입니다. 실제와의 차이 {_money(delta)} {amount}은 설비투자 변화분입니다."
        )
        if delta > 0:
            own.append(
                f"선투자 후 회수 해석은 가능합니다. 단순 비할인 기준으로 추가 투자 {_money(delta)} {amount} 이상을 "
                "이후 누적 증분 영업현금으로 회수해야 합니다. 다음 공시에서 가동률·수주 전환·유지투자와 "
                "운전자본을 뺀 현금 개선을 함께 확인하세요. 이 수치만으로 회수 기간이나 인과를 판단할 수 없습니다."
            )
    if "wc_excluded_fcf_delta" in tests:
        own.append(
            f"운전자본 제외 FCF 변화 {_money(tests['wc_excluded_fcf_delta'])} {amount} = "
            f"영업현금 변화 {_money(tests['ocf_delta'])} − 운전자본 현금효과 변화 ({_money(tests['wc_delta'])}) "
            f"− 현금 설비투자 변화 {_money(tests['capex_delta'])}. "
            "운전자본 현금효과를 제외한 민감도이며 그 효과가 일회성이었는지는 확인이 필요합니다."
        )
    return own


def _buyback_tests(inputs, prior, current):
    old, new = inputs.prior, inputs.current
    if inputs.comparison_basis == "mismatch":
        return {}
    result = {}
    previous_leverage, source = _leverage(old)
    assets, roa = _assets(new), current["roa"]
    if roa is None:
        roa = new.roa_pct
    goal = current["roe"] if current["roe"] is not None else new.roe_pct
    if previous_leverage is not None and roa is not None:
        result.update(
            prior_leverage=previous_leverage,
            prior_leverage_basis=source,
            roe_at_prior_leverage=roa * previous_leverage,
        )
        if goal is not None:
            needed_roa = goal / previous_leverage
            result.update(
                roe_target=goal,
                roa_to_hold_roe_at_prior_leverage=needed_roa,
                income_to_hold_roe_at_prior_leverage=needed_roa * assets / 100
                if assets is not None
                else None,
            )
        if prior["roe"] is not None or old.roe_pct is not None:
            prior_roe = prior["roe"] if prior["roe"] is not None else old.roe_pct
            minimum = prior_roe / previous_leverage
            result.update(
                roa_to_recover_prior_roe=minimum,
                income_to_recover_prior_roe=minimum * assets / 100
                if assets is not None
                else None,
            )
    for field, label in (
        ("avg_diluted_shares", "희석 가중평균 주식 수"),
        ("avg_shares", "가중평균 주식 수"),
        ("ending_shares", "기말 주식 수"),
        ("share_count", "사용자 입력 주식 수"),
    ):
        prior_shares, shares = getattr(old, field), getattr(new, field)
        if (
            prior_shares is None
            or shares is None
            or old.net_income is None
            or new.net_income is None
        ):
            continue
        factor = (
            inputs.amount_scale / inputs.shares_scale
            if inputs.currency
            and inputs.amount_scale is not None
            and inputs.shares_scale is not None
            else 1
        )
        per_share_unit = (
            f"{inputs.currency}/주"
            if inputs.currency
            and inputs.amount_scale is not None
            and inputs.shares_scale is not None
            else f"{inputs.amount_unit}/{inputs.shares_unit}"
        )
        result.update(
            share_basis=label,
            per_share_unit=per_share_unit,
            prior_per_share=old.net_income / prior_shares * factor,
            current_per_share=new.net_income / shares * factor,
            per_share_at_prior_shares=new.net_income / prior_shares * factor,
            income_to_recover_prior_per_share=old.net_income * shares / prior_shares,
            income_to_hold_current_per_share_at_prior_shares=new.net_income
            * prior_shares
            / shares,
        )
        break
    debt_change = _minus(new.net_debt, old.net_debt)
    if debt_change is not None:
        result["net_debt_delta"] = debt_change
    return result


def _buyback_notes(inputs, metrics, buyback, valuation):
    unit = inputs.amount_unit
    notes = []
    if buyback:
        notes.append(
            "자사주 매입의 유리한 반론 · 필요한 운영·유지 투자와 채무 상환 재원을 남긴 잉여자본을 "
            "보수적 주당 내재가치보다 낮은 가격에 환원했다면 남은 주주의 가치가 높아질 수 있습니다. "
            "평균 매입가와 보수적 내재가치, 순차입, 순희석 감소가 확인되어야 이 반론을 채택할 수 있습니다."
        )
    if "prior_leverage" in metrics:
        notes.append(
            f"전년 레버리지 {_money(metrics['prior_leverage'])}배({metrics['prior_leverage_basis']})를 "
            f"고정한 현재 ROA 기준 ROE는 {_rate(metrics['roe_at_prior_leverage'])}입니다. "
            "제시 ROA를 쓴 경우 양 기간이 같은 순이익·평균 잔액 정의라는 조건입니다."
        )
    for roa_key, income_key, text in (
        (
            "roa_to_hold_roe_at_prior_leverage",
            "income_to_hold_roe_at_prior_leverage",
            f"현재 ROE {_rate(metrics.get('roe_target'))}를 전년 레버리지로 재현하려면",
        ),
        (
            "roa_to_recover_prior_roe",
            "income_to_recover_prior_roe",
            "전년 ROE 수준을 회복하려면",
        ),
    ):
        if roa_key not in metrics:
            continue
        income = metrics[income_key]
        details = (
            f"현재 평균 자산 고정 시 순이익 {_money(income)} {unit} 이상이 필요합니다."
            if income is not None
            else "현재 평균 자산이 확인되지 않아 필요한 순이익 금액은 미산출입니다."
        )
        notes.append(f"{text} ROA {_rate(metrics[roa_key])}가 기준입니다. {details}")
    if "share_basis" in metrics:
        scope = metrics["share_basis"]
        per_share_unit = metrics["per_share_unit"]
        label = (
            "희석 EPS"
            if scope == "희석 가중평균 주식 수"
            else "EPS(순이익의 주주 귀속 범위 동일 가정)"
            if scope == "가중평균 주식 수"
            else "입력 주식 수 기준 주당순익(회계 EPS와 구분)"
        )
        notes.append(
            f"주당 기준 · 전년 {_money(metrics['prior_per_share'])} → 현재 {_money(metrics['current_per_share'])} {per_share_unit}. "
            f"전년 주식 수 고정 시 현재 {label}는 {_money(metrics['per_share_at_prior_shares'])} {per_share_unit}입니다."
        )
        if (
            metrics["current_per_share"]
            > metrics["prior_per_share"]
            > metrics["per_share_at_prior_shares"]
        ):
            notes.append(
                "관측 주당순익은 올랐으나 전년 주식 수로 고정하면 하락합니다. "
                "이익 회복과 주식 수 축소 효과를 구분해야 합니다."
            )
        notes.append(
            f"주식 수 검산 · {scope}를 기준으로 전년 {label}를 회복할 순이익은 "
            f"{_money(metrics['income_to_recover_prior_per_share'])} {unit}입니다. 주식 수를 전년으로 고정하고 "
            f"현재 {label}를 내려면 순이익 {_money(metrics['income_to_hold_current_per_share_at_prior_shares'])} {unit}이 필요합니다."
        )
    if "net_debt_delta" in metrics:
        notes.append(
            f"순부채 {_money(inputs.prior.net_debt)} → {_money(inputs.current.net_debt)} {unit} · 변화 "
            f"{_money(metrics['net_debt_delta'])} {unit}. 차입·현금·기타 자본활동을 대조하기 전에는 "
            "순부채 변화의 원인을 확정할 수 없습니다."
            + (
                " 매입가와 내재가치 자료 없이는 저평가 판정을 보류합니다."
                if buyback and valuation
                else ""
            )
        )
    return notes


def _returns_verdict(case, prior, current, tests):
    """Hold the capital structure constant before weighing improvement."""
    if case.comparison_basis == "mismatch":
        return []
    old, new = case.prior, case.current

    def ratio(metrics, key, provided):
        return metrics[key] if metrics[key] is not None else provided

    old_roe = ratio(prior, "roe", old.roe_pct)
    new_roe = ratio(current, "roe", new.roe_pct)
    old_roa = ratio(prior, "roa", old.roa_pct)
    new_roa = ratio(current, "roa", new.roa_pct)
    if old_roe is None or new_roe is None:
        return []
    previous = prior["equity_leverage"]
    actual = current["equity_leverage"]
    fixed = tests.get("roe_at_prior_leverage")
    fixed_eps = tests.get("per_share_at_prior_shares")
    eps = tests.get("current_per_share")
    last = tests.get("prior_per_share")
    evidence = [f"ROE {_rate(old_roe)} → {_rate(new_roe)}"]
    if old_roa is not None and new_roa is not None:
        evidence.append(f"ROA {_rate(old_roa)} → {_rate(new_roa)}")
    if previous is not None and actual is not None:
        evidence.append(f"레버리지 {previous:.2f}배 → {actual:.2f}배")
    if eps is not None and last is not None:
        evidence.append(
            f"주당순익 {_money(last)} → {_money(eps)} {tests['per_share_unit']}"
        )
    if fixed is None:
        verdict = "ROE 변화만으로 본업 수익성의 방향을 확정할 수 없습니다."
    elif (
        math.isclose(new_roe, old_roe, abs_tol=1e-8)
        and old_roa is not None
        and new_roa is not None
        and previous is not None
        and actual is not None
        and (new_roa - old_roa) * (actual - previous) < 0
    ):
        verdict = (
            "ROE는 정체됐습니다. ROA "
            + (
                "하락을 레버리지 상승이"
                if new_roa < old_roa
                else "상승을 레버리지 하락이"
            )
            + " 상쇄했습니다."
        )
    elif new_roe > old_roe and fixed <= old_roe:
        verdict = "ROE 상승은 전년 레버리지에서 사라집니다. 본업 개선보다 자본구조 효과가 더 설득력 있습니다."
    elif fixed > old_roe:
        verdict = "전년 레버리지로도 ROE가 개선됩니다. 레버리지 변화만으로 설명하기 어렵습니다."
    elif fixed < old_roe:
        verdict = "전년 레버리지로도 ROE가 하락합니다. 재무구조만으로 수익성 둔화를 설명하기 어렵습니다."
    else:
        verdict = "레버리지를 고정하면 ROE가 전년과 같습니다."
    if fixed_eps is not None and eps is not None and last is not None:
        if eps > last >= fixed_eps:
            verdict += " 주식 수를 고정하면 EPS 상승도 사라집니다."
        elif fixed_eps > last:
            verdict += " 주식 수를 고정해도 주당순익은 증가합니다."
    return [
        verdict,
        "전년 → 올해 · " + " / ".join(evidence) + ".",
        "순이익 기준 ROA에는 이자와 세금의 영향도 포함됩니다. 다음 실적에서 매출·영업마진·영업현금이 함께 개선되는지 확인해야 영업 경쟁력 회복을 지지할 수 있습니다.",
    ]


def _metrics(period):
    fcf = _minus(period.ocf, period.capex)
    recurring_ocf = _minus(period.ocf, period.recurring_ocf_adjustment)
    recurring_fcf = _minus(recurring_ocf, period.capex)
    wc_excluded_ocf = _minus(period.ocf, period.working_capital_ocf_effect)
    wc_excluded_fcf = _minus(wc_excluded_ocf, period.capex)
    return {
        "wc_excluded_ocf": wc_excluded_ocf,
        "wc_excluded_fcf": wc_excluded_fcf,
        "wc_excluded_margin": _margin(wc_excluded_fcf, period.revenue),
        "fcf": fcf,
        "roa_basis": _assets(period),
        "roa": _margin(period.net_income, _assets(period)),
        "equity_leverage": _leverage(period)[0],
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


def assess_inputs(inputs: HypothesisInputs | dict, question: str = "") -> dict:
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
            if key in {"roe_pct", "roa_pct"}
            else "배"
            if key == "equity_multiplier"
            else case.shares_unit
            if key in _SHARES
            else case.amount_unit
        )
        rows.append([label, _money(previous), _money(latest), unit, "사용자 가정", []])
    calc = {
        "wc_excluded_ocf": (
            "운전자본 제외 영업현금",
            "영업현금 − 포함된 운전자본 현금효과",
        ),
        "wc_excluded_fcf": (
            "운전자본 제외 FCF",
            "영업현금 − 운전자본 현금효과 − 현금 설비투자",
        ),
        "wc_excluded_margin": (
            "운전자본 제외 FCF 마진",
            "운전자본 제외 FCF / 매출 × 100",
        ),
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
        "roa_basis": (
            "ROA 평균 자산 기준",
            "제시 평균 자산, 또는 양수 평균 자기자본 × 제시 배율",
        ),
        "roa": ("계산 ROA", "순이익 / 양수 평균 자산 × 100"),
        "equity_leverage": (
            "자기자본 레버리지",
            "평균 자산 / 평균 자기자본 우선 · 또는 명시/검산 가능한 ROE÷ROA",
        ),
        "net_issued": ("순주식 발행량", "발행 주식 수 − 매입 주식 수"),
    }
    for key, (label, formula) in calc.items():
        previous, latest = prior[key], current[key]
        if previous is None and latest is None:
            continue
        unit = (
            "%"
            if key.endswith(("margin", "ratio", "roe", "roa"))
            else "배"
            if key == "equity_leverage"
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
    if current["roa"] is not None:
        facts.append(f"계산 ROA는 {_rate(current['roa'])}입니다.")
        if new.roa_pct is not None and abs(new.roa_pct - current["roa"]) > 0.05:
            caveats.append(
                "입력된 ROA와 순이익 / 평균 자산이 일치하지 않아 계산 ROA를 우선했습니다. 기간과 연결 범위를 먼저 대조하세요."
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
    cash_tests = _cash_tests(case, prior, current)
    buyback_tests = _buyback_tests(case, prior, current)
    if "per_share_at_prior_shares" in buyback_tests:
        rows.extend(
            [
                [
                    "계산 주당순익",
                    _money(buyback_tests["prior_per_share"]),
                    _money(buyback_tests["current_per_share"]),
                    buyback_tests["per_share_unit"],
                    f"순이익 / {buyback_tests['share_basis']}",
                    [],
                ],
                [
                    "전년 주식 수 고정 시 현재 주당순익",
                    "—",
                    _money(buyback_tests["per_share_at_prior_shares"]),
                    buyback_tests["per_share_unit"],
                    "현재 순이익 / 전년 주식 수",
                    [],
                ],
            ]
        )
    if "roe_at_prior_leverage" in buyback_tests:
        rows.append(
            [
                "전년 레버리지 고정 시 현재 ROE",
                "—",
                _money(buyback_tests["roe_at_prior_leverage"]),
                "%",
                "현재 ROA × 전년 레버리지",
                [],
            ]
        )
    for key, label, unit, formula in (
        (
            "roa_to_hold_roe_at_prior_leverage",
            "전년 레버리지에서 현재 ROE를 재현할 ROA",
            "%",
            "현재 ROE / 전년 레버리지",
        ),
        (
            "income_to_hold_roe_at_prior_leverage",
            "전년 레버리지에서 현재 ROE를 재현할 순이익",
            case.amount_unit,
            "필요 ROA × 현재 평균 자산",
        ),
        (
            "income_to_hold_current_per_share_at_prior_shares",
            "전년 주식 수에서 현재 주당순익 재현에 필요한 순이익",
            case.amount_unit,
            "현재 주당순익에 전년 주식 수 적용 · 단위 환산",
        ),
    ):
        if key in buyback_tests:
            rows.append([label, "—", _money(buyback_tests[key]), unit, formula, []])
    buyback = bool(
        new.buyback
        or new.repurchased_shares
        or re.search("자사주|자기주식|주식 매입|buyback", question, re.IGNORECASE)
    )
    valuation = (
        bool(re.search("저평가|고평가|내재가치|주가|시장가격|적정가", question))
        or buyback
    )
    summary = (
        facts
        + comparisons
        + caveats
        + thresholds
        + cash_test_notes(cash_tests, case.amount_unit)
        + _buyback_notes(case, buyback_tests, buyback, valuation)
    )
    verdict = _returns_verdict(case, prior, current, buyback_tests)
    if verdict:
        if valuation:
            verdict.append(
                (
                    "과거 매입단가는 당시 자본배분을 평가하는 기준입니다. "
                    if buyback
                    else ""
                )
                + "현재 저평가 여부는 오늘의 시장가격과 같은 시점의 보수적 주당 내재가치를 대조할 때까지 유보합니다."
            )
        summary = verdict + [
            line
            for line in summary
            if not line.startswith(("계산 ROA는", "계산 ROE는"))
        ]
    if not buyback:
        summary = [
            line.replace(
                "자사주 매입만으로 원인을 귀속하려면", "자본 변동의 원인을 구분하려면"
            )
            for line in summary
        ]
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
            "입력과 계산은 사용자 가정입니다."
            if current["fcf"] is None
            else "입력과 계산은 사용자 가정입니다. 표준 FCF와 FCFF는 정의가 다르며, 세후 이자·비영업 항목을 확인하기 전에는 기업가치 할인율에 바로 적용하지 않습니다."
        ],
        "models": [],
        "sources": [],
        "calculations": {
            "prior": prior,
            "current": current,
            "cashTests": cash_tests,
            "buybackTests": buyback_tests,
        },
    }
