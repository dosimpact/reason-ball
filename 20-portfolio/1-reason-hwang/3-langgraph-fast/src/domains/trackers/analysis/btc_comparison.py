"""Same-date A/B/C/D diagnostic comparison for BTC macro environment models."""
from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import pearsonr


def _uncapped_tier_series(
    series_map: dict,
    tier_cfg: dict,
    align_idx: pd.DatetimeIndex | None = None,
) -> pd.Series:
    drivers = tier_cfg.get("drivers", [])
    if not drivers:
        return pd.Series(dtype=float)
    window = int(tier_cfg.get("rollingWindow", 252))
    shift_n = int(tier_cfg.get("changeSessions", 20))
    clip = float(tier_cfg.get("clip", 2.0))

    frames = {}
    for d in drivers:
        key = d["key"]
        if key not in series_map or not series_map[key].get("points"):
            return pd.Series(dtype=float)
        pts = series_map[key]["points"]
        s = pd.Series([p["value"] for p in pts], index=pd.to_datetime([p["time"] for p in pts]), dtype=float).sort_index()
        frames[key] = s[~s.index.duplicated(keep="last")]

    if align_idx is None:
        idx = pd.DatetimeIndex(sorted(set().union(*(s.index for s in frames.values()))))
        target_idx = idx[idx.day_of_week < 5]
    else:
        target_idx = align_idx

    weighted = []
    for d in drivers:
        raw = frames[d["key"]]
        ctype = d.get("changeType", "diff")
        if ctype == "diff":
            chg = raw - raw.shift(shift_n)
        elif ctype == "log_change":
            pos = raw.where(raw > 0)
            chg = (np.log(pos) - np.log(pos).shift(shift_n)) * 100
        else:
            chg = raw / raw.shift(shift_n) - 1
        hist = chg.rolling(window, min_periods=window)
        std = hist.std().where(hist.std() > 1e-12)
        z = ((chg - hist.mean()) / std).clip(-clip, clip)
        union = z.index.union(target_idx)
        ff = z.reindex(union).sort_index().ffill().reindex(target_idx)
        obs = pd.Series(z.index, index=z.index).reindex(union).sort_index().ffill().reindex(target_idx)
        age = pd.Series(target_idx, index=target_idx) - obs
        aligned = ff.where(age <= pd.Timedelta(days=10))
        weighted.append(aligned * float(d["weight"]) * float(d.get("sign", 1)))

    combined = pd.concat(weighted, axis=1)
    return combined.sum(axis=1, min_count=len(drivers))


def _horizon_stats(score: pd.Series, target: pd.Series, hac_lags: int | None = 20) -> dict:
    df = pd.concat([score.rename("x"), target.rename("y")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(df) < 12 or df["x"].std() <= 1e-12 or df["y"].std() <= 1e-12:
        return {"n": len(df), "r": None, "r2": None, "p_naive": None, "p_hac": None, "slope": None}
    r, p_naive = pearsonr(df["x"], df["y"])
    design = sm.add_constant(df["x"], has_constant="add")
    fit_ols = sm.OLS(df["y"], design).fit()
    p_hac = None
    if hac_lags is not None and len(df) > hac_lags + 2:
        fit_hac = sm.OLS(df["y"], design).fit(cov_type="HAC", cov_kwds={"maxlags": hac_lags}, use_t=True)
        p_hac = round(float(fit_hac.pvalues["x"]), 4)
    return {
        "n": len(df),
        "r": round(float(r), 4),
        "r2": round(float(fit_ols.rsquared), 4),
        "p_naive": round(float(p_naive), 4),
        "p_hac": p_hac,
        "slope": round(float(fit_ols.params["x"]), 4),
    }


def _expanding_oos(score: pd.Series, fwd20: pd.Series, min_train: int = 126) -> dict:
    df = pd.concat([score.rename("x"), fwd20.rename("y")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    preds, actuals, zero_err, mean_err, dates = [], [], [], [], []
    if len(df) <= min_train + 5:
        return {"n_oos": 0}
    for i in range(min_train, len(df)):
        cur_dt = df.index[i]
        # Leak-free: only use training targets already realized by cur_dt (dt + 20d <= cur_dt).
        train = df.iloc[:i]
        train = train.loc[train.index <= cur_dt - pd.Timedelta(days=20)]
        if len(train) < 30 or train["x"].std() <= 1e-12:
            continue
        x_tr = sm.add_constant(train["x"], has_constant="add")
        fit = sm.OLS(train["y"], x_tr).fit()
        x_cur = np.array([1.0, float(df["x"].iloc[i])])
        pred = float(np.dot(fit.params.to_numpy(), x_cur))
        actual = float(df["y"].iloc[i])
        hist_mean = float(train["y"].mean())
        preds.append(pred)
        actuals.append(actual)
        zero_err.append(actual)
        mean_err.append(actual - hist_mean)
        dates.append(cur_dt)
    if not preds:
        return {"n_oos": 0}
    p_arr, a_arr = np.asarray(preds), np.asarray(actuals)
    m_err = p_arr - a_arr
    z_mse = float(np.mean(np.asarray(zero_err) ** 2))
    h_mse = float(np.mean(np.asarray(mean_err) ** 2))
    m_mse = float(np.mean(m_err ** 2))
    hit_model = float(np.mean(np.sign(p_arr) == np.sign(a_arr)))
    return {
        "n_oos": len(preds),
        "start": dates[0].date().isoformat(),
        "end": dates[-1].date().isoformat(),
        "min_train": min_train,
        "model": {"rmse": round(float(np.sqrt(m_mse)), 4), "mae": round(float(np.mean(np.abs(m_err))), 4), "hit_rate": round(hit_model, 4)},
        "baseline_zero": {"rmse": round(float(np.sqrt(z_mse)), 4), "mae": round(float(np.mean(np.abs(zero_err))), 4), "hit_rate": None},
        "baseline_expanding_mean": {"rmse": round(float(np.sqrt(h_mse)), 4), "mae": round(float(np.mean(np.abs(mean_err))), 4), "hit_rate": None},
        "oos_r2_vs_zero": round(float(1 - m_mse / z_mse), 4) if z_mse > 0 else None,
        "oos_r2_vs_mean": round(float(1 - m_mse / h_mse), 4) if h_mse > 0 else None,
    }


def _monthly_non_overlapping(score: pd.Series, btc_daily: pd.Series) -> dict:
    s_m = score.copy()
    s_m.index = s_m.index.to_period("M")
    s_m = s_m.groupby(level=0).last()
    b_m = btc_daily.dropna().copy()
    b_m.index = b_m.index.to_period("M")
    b_m = b_m.groupby(level=0).last()
    ret_m = np.log(b_m.where(b_m > 0)).diff() * 100
    return {
        "contemporaneous": _horizon_stats(s_m, ret_m, hac_lags=None),
        "next_month": _horizon_stats(s_m.shift(1), ret_m, hac_lags=None),
    }


def build_btc_model_comparison(series_map: dict, meta: dict) -> dict:
    """Recompute A/B/C/D diagnostic comparison from collected BTC series."""
    btc_pts = series_map.get("btc_fred", {}).get("points", [])
    if not btc_pts:
        return {"status": "unavailable", "error": "BTC 시계열이 없습니다.", "models_common_sample": {}}
    btc_idx = pd.to_datetime([p["time"] for p in btc_pts])
    btc = pd.Series([p["value"] for p in btc_pts], index=btc_idx, dtype=float).sort_index()
    btc = btc[~btc.index.duplicated(keep="last")]
    btc_daily = btc.reindex(pd.date_range(btc.index.min(), btc.index.max(), freq="D"))

    comp_cfg = (meta.get("scoring") or {}).get("composite") or {}
    proxy_cfg = (meta.get("scoring") or {}).get("proxy") or {}
    s_ext = _uncapped_tier_series(series_map, comp_cfg)
    if s_ext.empty:
        return {"status": "unavailable", "error": "S_extended 계산에 필요한 지표가 부족합니다.", "models_common_sample": {}}

    no_real_drivers = [d for d in comp_cfg.get("drivers", []) if d["key"] != "real10"]
    total_w = sum(d["weight"] for d in no_real_drivers) or 1.0
    no_real_cfg = {**comp_cfg, "drivers": [{**d, "weight": d["weight"] / total_w} for d in no_real_drivers]}
    usd_only_cfg = {**comp_cfg, "drivers": [{**d, "weight": 1.0} for d in comp_cfg.get("drivers", []) if d["key"] == "usd"]}

    common = s_ext.dropna().index
    s_b = _uncapped_tier_series(series_map, no_real_cfg, align_idx=common)
    s_c = _uncapped_tier_series(series_map, usd_only_cfg, align_idx=common)
    s_d = _uncapped_tier_series(series_map, proxy_cfg, align_idx=common)

    log_btc = np.log(btc_daily.where(btc_daily > 0)) * 100
    back20 = (log_btc - log_btc.shift(20)).reindex(common)
    back60 = (log_btc - log_btc.shift(60)).reindex(common)
    fwd20 = (log_btc.shift(-20) - log_btc).reindex(common)

    models = {}
    for key, label, ser in (
        ("A_s_extended", comp_cfg.get("label", "BTC 거시환경 온도계 (S_extended)"), s_ext.reindex(common)),
        ("B_no_real10", "Model B: real10 제외 (usd/hy_oas/sp500)", s_b),
        ("C_usd_only", "Model C: 달러 단독 (-Z_usd)", s_c),
        ("D_s_daily", proxy_cfg.get("label", "단순 일간 거시환경 점수 (S_daily)"), s_d),
    ):
        models[key] = {
            "label": label,
            "back_20d": _horizon_stats(ser, back20, hac_lags=20),
            "back_60d": _horizon_stats(ser, back60, hac_lags=20),
            "fwd_20d": _horizon_stats(ser, fwd20, hac_lags=20),
            "monthly_non_overlapping": _monthly_non_overlapping(ser, btc_daily),
            "expanding_oos_fwd20": _expanding_oos(ser, fwd20),
        }

    return {
        "status": "ready",
        "generated_at": datetime.now(UTC).isoformat(),
        "primary_target": "향후 20 달력일 BTC 로그수익률 (100 * ln(P_{t+20}/P_t), CBBTCUSD)",
        "sample_audit": {
            "common_dates_n": len(common),
            "common_start": common.min().date().isoformat() if len(common) else None,
            "common_end": common.max().date().isoformat() if len(common) else None,
            "fwd20_valid_n": int(fwd20.dropna().shape[0]),
            "fwd20_missing_tail_n": int(len(common) - fwd20.dropna().shape[0]),
            "btc_last_date": btc.index.max().date().isoformat(),
        },
        "models_common_sample": models,
        "caveats": [
            "동일 표본 비교는 사후 진단이며 매매 전략·최적 가중치 탐색이 아닙니다.",
            "과거 발표 시점 빈티지(Point-in-time)가 아닌 수정 가능 시계열 기준입니다.",
        ],
    }
