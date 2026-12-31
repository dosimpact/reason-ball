"""Pure regression builders for gold legacy, gold 4-axis, and generic projects."""
from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import t

from domains.trackers.analysis.correlations import (
    _default_generic_transform,
    prepare_series,
)
from domains.trackers.analysis.scoring import COMPOSITE_WEIGHTS

LEGACY_FEATURES = ["real_yield_bp", "dollar_log_pct", "vix_points"]
LEGACY_LABELS = ["실질금리", "광의 달러 지수", "VIX"]
LEGACY_UNITS = ["1bp", "로그수익률 1%p", "1포인트"]
LEGACY_WINDOW = 252
LEGACY_MIN_ROLLING = 200
MIN_REG_N = 12
FOUR_AXIS_LABELS = {
    "real_yield": "실질금리 (부호 반전)",
    "dollar": "달러 (부호 반전)",
    "etf_confirmation": "ETF 수급",
    "structural_risk": "구조적·위험회피",
}


def build_legacy_gold_regression(history: dict, source_sha256: str = "") -> dict:
    """Contemporaneous daily gold-return HAC OLS report with 252-session rolling coefficients."""
    report: dict = {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "source_sha256": source_sha256,
        "status": "unavailable",
        "rolling": [],
        "method": {
            "window": LEGACY_WINDOW,
            "min_rolling_n": LEGACY_MIN_ROLLING,
            "hac_lags": 5,
            "target": "금 일간 로그수익률 × 100",
            "standardization": "각 추정 구간에서 X와 Y를 모두 표준화",
            "alignment": "금 관측일 기준, 당일·직전 금 관측일의 원본 값이 모두 있는 경우만 사용. 채움 없음.",
            "limitations": "같은 날의 통계적 관계이며 인과 효과·다음 날 예측이 아닙니다. 발표 시각과 수정 빈티지는 반영하지 않습니다.",
        },
    }
    try:
        series = {}
        for key in ("gold_price", "real_yield_10y", "dollar_index", "vix"):
            points = history.get(key, {}).get("points", [])
            if not points:
                raise ValueError(f"원본 시계열이 없습니다: {key}")
            values = pd.Series(
                [p["value"] for p in points],
                index=pd.to_datetime([p["time"] for p in points]),
                dtype=float,
            )
            if values.index.has_duplicates or not np.isfinite(values).all():
                raise ValueError(f"중복 날짜 또는 유효하지 않은 값: {key}")
            series[key] = values.sort_index()
        frame = pd.DataFrame(index=series["gold_price"].index)
        for key, values in series.items():
            frame[key] = values.reindex(frame.index)
        if (frame[["gold_price", "dollar_index"]] <= 0).any().any():
            raise ValueError("금 가격과 달러 지수는 양수여야 합니다.")
        sample = pd.DataFrame(
            {
                "gold_log_pct": np.log(frame.gold_price).diff() * 100,
                "real_yield_bp": frame.real_yield_10y.diff() * 100,
                "dollar_log_pct": np.log(frame.dollar_index).diff() * 100,
                "vix_points": frame.vix.diff(),
            }
        ).replace([np.inf, -np.inf], np.nan)

        report["model"] = _fit_legacy_model(sample)
        report["sample"] = {
            "gold_sessions": len(sample),
            "excluded": len(sample) - len(sample.dropna()),
            "source_end": {
                k: v["points"][-1]["time"]
                for k, v in history.items()
                if k in ("gold_price", "real_yield_10y", "dollar_index", "vix") and v.get("points")
            },
        }
        for end in range(LEGACY_WINDOW, len(sample) + 1):
            window = sample.iloc[end - LEGACY_WINDOW : end]
            point: dict = {"time": window.index[-1].date().isoformat(), "n": len(window.dropna()), "coefficients": None}
            if point["n"] >= LEGACY_MIN_ROLLING:
                try:
                    model = _fit_legacy_model(window)
                    point["coefficients"] = {
                        c["key"]: {
                            "value": c["standardized"],
                            "lower": c["standardized_ci"][0],
                            "upper": c["standardized_ci"][1],
                        }
                        for c in model["coefficients"]
                    }
                    point["r2"] = model["r2"]
                except ValueError:
                    pass
            report["rolling"].append(point)
        report["status"] = "ready"
    except (ValueError, KeyError, TypeError, np.linalg.LinAlgError) as exc:
        report["error"] = str(exc)
    return report


def _fit_legacy_model(sample: pd.DataFrame) -> dict:
    clean = sample.dropna()
    if len(clean) < 30:
        raise ValueError("회귀에 필요한 유효 관측치가 부족합니다 (최소 30개).")
    x, y = clean[LEGACY_FEATURES], clean.gold_log_pct
    scales = x.std()
    if (scales <= 1e-12).any() or y.std() <= 1e-12:
        raise ValueError("변동이 없는 변수가 있어 회귀를 추정할 수 없습니다.")
    design = sm.add_constant(x, has_constant="add")
    if np.linalg.matrix_rank(design) != len(LEGACY_FEATURES) + 1:
        raise ValueError("변수 간 선형 종속으로 회귀를 추정할 수 없습니다.")
    fit = sm.OLS(y, design).fit(cov_type="HAC", cov_kwds={"maxlags": 5}, use_t=True)
    ci = fit.conf_int()
    beta_scale = scales / y.std()
    coefficients = [
        {
            "key": key,
            "label": label,
            "unit": unit,
            "raw": float(fit.params[key]),
            "ci": ci.loc[key].tolist(),
            "standardized": float(fit.params[key] * beta_scale[key]),
            "standardized_ci": (ci.loc[key] * beta_scale[key]).tolist(),
            "p_value": float(fit.pvalues[key]),
            "input_range": [float(x[key].min()), float(x[key].max())],
        }
        for key, label, unit in zip(LEGACY_FEATURES, LEGACY_LABELS, LEGACY_UNITS)
    ]
    standardized = sm.add_constant((x - x.mean()) / scales)
    return {
        "n": len(clean),
        "start": clean.index[0].date().isoformat(),
        "end": clean.index[-1].date().isoformat(),
        "r2": float(fit.rsquared),
        "adjusted_r2": float(fit.rsquared_adj),
        "intercept": float(fit.params.iloc[0]),
        "coefficients": coefficients,
        "covariance": fit.cov_params().to_numpy().tolist(),
        "critical_95": float(t.ppf(0.975, fit.df_resid)),
        "condition_number": float(np.linalg.cond(standardized)),
    }


def build_four_axis_gold_regression(
    history: dict,
    reference_points: list[dict],
    years: int,
    as_of: str | None = None,
) -> dict:
    """Monthly OLS regression of gold returns on the four current model signals (lag=0 only)."""
    if years not in (1, 3, 5, 10):
        raise ValueError("분석 기간은 1, 3, 5, 10년 중 선택해야 합니다.")
    gold = history.get("gold_price", {}).get("points", [])
    if not gold or not reference_points:
        return {"status": "unavailable", "error": "월별 금 가격 또는 과거 신호 자료가 없습니다.", "n": 0, "years": years, "lag": 0}
    prices = pd.Series([p["value"] for p in gold], index=pd.to_datetime([p["time"] for p in gold]), dtype=float).sort_index()
    prices.index = prices.index.to_period("M")
    prices = prices.groupby(level=0).last()
    prices = prices.reindex(pd.period_range(prices.index.min(), prices.index.max(), freq="M"))
    returns = np.log(prices.where(prices > 0)).diff() * 100
    samples = []
    for point in reference_points:
        axes = point.get("axis_contributions", {})
        samples.append(
            {
                "date": point["as_of"],
                **{key: axes[key] / (2 * weight) if key in axes else np.nan for key, weight in COMPOSITE_WEIGHTS.items()},
            }
        )
    signal = pd.DataFrame(samples).sort_values("date")
    signal.index = pd.PeriodIndex(pd.to_datetime(signal["date"]), freq="M")
    signal = signal.groupby(level=0).tail(1).drop(columns="date")
    cutoff = pd.Timestamp(as_of or gold[-1]["time"])
    last_complete_month = cutoff.to_period("M") - (0 if cutoff.is_month_end else 1)
    end = min(last_complete_month, returns.index.max(), signal.index.max())
    start = end - (years * 12 - 1)
    frame = signal.join(returns.rename("gold_return"), how="inner").loc[start:end].dropna()
    result: dict = {
        "status": "unavailable",
        "years": years,
        "lag": 0,
        "requested_start": str(start),
        "requested_end": str(end),
        "n": len(frame),
        "minimum_n": MIN_REG_N,
    }
    if not frame.empty:
        result.update(start=str(frame.index.min()), end=str(frame.index.max()))
    if len(frame) < MIN_REG_N:
        result["error"] = f"유효 월별 표본 부족 (최소 {MIN_REG_N}개)"
        return result
    x, y = frame[list(COMPOSITE_WEIGHTS)], frame["gold_return"]
    if (x.std() < 1e-12).any() or y.std() < 1e-12:
        result["error"] = "변동이 없는 변수가 있어 회귀를 추정할 수 없습니다."
        return result
    design = sm.add_constant(x, has_constant="add")
    if np.linalg.matrix_rank(design) < len(COMPOSITE_WEIGHTS) + 1:
        result["error"] = "변수 간 선형 종속으로 회귀를 추정할 수 없습니다."
        return result
    fit = sm.OLS(y, design).fit()
    coef = [
        {
            "key": key,
            "label": FOUR_AXIS_LABELS[key],
            "coefficient": float(fit.params[key]),
            "standardized": float(fit.params[key] * x[key].std() / y.std()),
            "p_value": float(fit.pvalues[key]),
        }
        for key in COMPOSITE_WEIGHTS
    ]
    observations = [
        {"month": str(month), "actual": float(actual), "fitted": float(fitted), "residual": float(residual)}
        for month, actual, fitted, residual in zip(frame.index, y, fit.fittedvalues, fit.resid)
    ]
    result.update(status="ready", coefficients=coef, r2=float(fit.rsquared), intercept=float(fit.params["const"]), observations=observations)
    return result


def build_generic_regression(
    series_map: dict[str, dict],
    meta: dict,
    indicators: list[dict],
    years: int = 3,
    lag: int = 0,
) -> dict:
    """Monthly OLS regression of target log returns on available driver changes (lag=0 or 1)."""
    if years not in (1, 3, 5, 10):
        raise ValueError("분석 기간은 1, 3, 5, 10년 중 선택해야 합니다.")
    if lag not in (0, 1):
        raise ValueError("시차(lag)는 0(동월) 또는 1(직전 월)만 지원합니다.")
    name_by_key = {item["key"]: item["name"] for item in indicators}
    reg_cfg = (meta.get("scoring") or {}).get("regression") or {}
    target_key = reg_cfg.get("targetKey")
    if not target_key or target_key not in series_map:
        target_key = next((k for k in ("copper_hg", "cper_close", "copper_global") if k in series_map), None)
    driver_keys = [k for k in reg_cfg.get("driverKeys", []) if k in series_map and k != target_key]
    if not target_key or not driver_keys:
        return {"status": "unavailable", "error": "회귀 분석에 필요한 타깃 또는 설명 변수가 부족합니다.", "n": 0, "years": years, "lag": lag}

    y_series = prepare_series(series_map[target_key], "M", "log_change")
    target_dates = pd.to_datetime([p["time"] for p in series_map[target_key]["points"]], errors="coerce").dropna()
    excluded_partial = None
    if not target_dates.empty:
        cutoff = target_dates.max()
        if not cutoff.is_month_end:
            excluded_partial = str(cutoff.to_period("M"))
            y_series = y_series.loc[y_series.index < cutoff.to_period("M")]
    cols: dict[str, pd.Series] = {}
    for k in driver_keys:
        s = prepare_series(series_map[k], "M", _default_generic_transform(series_map[k]))
        cols[k] = s.shift(lag) if lag else s
    frame = pd.concat([y_series.rename("__y__"), *(cols[k].rename(k) for k in driver_keys)], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if frame.empty:
        return {"status": "unavailable", "error": "공통 월별 관측치가 없습니다.", "n": 0, "years": years, "lag": lag, "target": target_key}
    end = frame.index.max()
    start = end - (years * 12 - 1)
    frame = frame.loc[start:end]
    result: dict = {
        "status": "unavailable",
        "years": years,
        "lag": lag,
        "excluded_partial_month": excluded_partial,
        "target": target_key,
        "target_label": name_by_key.get(target_key, target_key),
        "requested_start": str(start),
        "requested_end": str(end),
        "n": len(frame),
        "minimum_n": MIN_REG_N,
    }
    if not frame.empty:
        result.update(start=str(frame.index.min()), end=str(frame.index.max()))
    if len(frame) < MIN_REG_N:
        result["error"] = f"유효 월별 표본 부족 (최소 {MIN_REG_N}개)"
        return result
    x, y = frame[driver_keys], frame["__y__"]
    if (x.std() < 1e-12).any() or y.std() < 1e-12:
        result["error"] = "변동이 없는 변수가 있어 회귀를 추정할 수 없습니다."
        return result
    design = sm.add_constant(x, has_constant="add")
    if np.linalg.matrix_rank(design) < len(driver_keys) + 1:
        result["error"] = "변수 간 선형 종속으로 회귀를 추정할 수 없습니다."
        return result
    fit = sm.OLS(y, design).fit()
    coefficients = [
        {
            "key": k,
            "label": name_by_key.get(k, k),
            "coefficient": float(fit.params[k]),
            "standardized": float(fit.params[k] * x[k].std() / y.std()),
            "p_value": float(fit.pvalues[k]),
        }
        for k in driver_keys
    ]
    observations = [
        {"month": str(month), "actual": float(actual), "fitted": float(fitted), "residual": float(residual)}
        for month, actual, fitted, residual in zip(frame.index, y, fit.fittedvalues, fit.resid)
    ]
    result.update(status="ready", r2=float(fit.rsquared), intercept=float(fit.params["const"]), coefficients=coefficients, observations=observations)
    return result
