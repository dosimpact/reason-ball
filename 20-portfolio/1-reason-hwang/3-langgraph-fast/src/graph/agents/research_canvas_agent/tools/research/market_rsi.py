"""Compute RSI from the same completed closes as the interactive canvas."""

import math

import numpy as np
import talib


def rsi_observations(snapshot: dict, period: int) -> list[dict]:
    bars = snapshot["bars"]
    prior = snapshot.get("origin", {}).get("rsiWarmupCloses", [])
    closes = [*prior, *(bar["close"] for bar in bars)]
    values = talib.RSI(np.asarray(closes, dtype=float), timeperiod=period)
    return [
        {"time": bar["time"], "value": float(value) if math.isfinite(value) else None}
        for bar, value in zip(bars, values[len(prior):], strict=True)
    ]


def rsi_evidence(snapshot: dict, period: int) -> dict:
    prior_count = len(snapshot.get("origin", {}).get("rsiWarmupCloses", []))
    latest = rsi_observations(snapshot, period)[-1]
    return {
        "period": period, "asOf": latest["time"],
        "value": round(latest["value"], 2) if latest["value"] is not None else None,
        "warmupBarsInDisplayedWindow": max(0, period - prior_count),
        **({"priorBars": prior_count} if prior_count else {}),
    }


def describe_rsi(rsi: dict) -> str:
    value = rsi["value"]
    label = f"{rsi['asOf']} 기준 RSI({rsi['period']})"
    if value is None:
        return f"{label} 계산에 필요한 완료 봉이 부족합니다."
    band = "과매도 구간(30 이하)" if value <= 30 else "과매수 구간(70 이상)" if value >= 70 else "중립 구간(30 초과, 70 미만)"
    return f"{label}는 {value:.2f}로 {band}입니다. 단독으로 추세 반전을 확정할 수 없습니다."
