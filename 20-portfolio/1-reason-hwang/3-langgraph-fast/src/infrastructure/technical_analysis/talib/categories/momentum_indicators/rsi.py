from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import talib
from numpy.typing import ArrayLike

from domains.technical_analysis.models import NumericParameter
from infrastructure.technical_analysis.talib._types import (
    PriceArrays,
    RawIndicatorResult,
)
from infrastructure.technical_analysis.talib.categories._shared import (
    resolve_parameters,
)


def rsi_for_closes(closes: ArrayLike, period: int):
    return talib.RSI(np.asarray(closes, dtype=float), timeperiod=period)


def calculate_rsi(
    prices: PriceArrays,
    parameters: Mapping[str, NumericParameter],
) -> RawIndicatorResult:
    resolved = resolve_parameters(
        "RSI",
        parameters,
        {"timeperiod": 14},
        integer_keys={"timeperiod"},
        positive_keys={"timeperiod"},
    )
    output = rsi_for_closes(prices.close, int(resolved["timeperiod"]))
    return RawIndicatorResult(parameters=resolved, outputs={"rsi": output})
