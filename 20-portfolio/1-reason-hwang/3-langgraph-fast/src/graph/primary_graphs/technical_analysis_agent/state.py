"""Technical analysis calculations and structured request state."""

from typing import NotRequired

from typing_extensions import TypedDict


class TechnicalAnalysisData(TypedDict):
    prices: NotRequired[list[dict]]
    price_request: NotRequired[dict]
    price_metadata: NotRequired[dict]
    indicators: NotRequired[list[dict]]
    analysis_result: NotRequired[dict | None]
    analysis_error: NotRequired[str | None]
    presentation: NotRequired[dict | None]

    analysis_request: NotRequired[dict | None]
