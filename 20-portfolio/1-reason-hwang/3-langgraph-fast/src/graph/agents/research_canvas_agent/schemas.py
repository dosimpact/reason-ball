"""Validated requests, queries, blocks and plans for the Research Canvas."""

from __future__ import annotations

import json
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from domains.research_canvas.skill_catalog import SkillIds
from domains.technical_analysis.catalog import instance_id
from domains.technical_analysis.report import AgentIndicator

from .nodes.openui.answer_evidence import CanvasQueryEvidence
from .nodes.openui.program import NAME
from .nodes.openui.rich_text import RichTextDocument
from .nodes.research_response import ChatState

LegacyWorkbook = Literal["liquidity", "volume", "positions", "oil", "tiger", "cycle", "mdd"]
MAX_CANVAS_BLOCKS = 100
MAX_CANVAS_PROGRAM_LENGTH = 256_000
BLOCK_LIMIT_MESSAGE = f"캔버스에는 블록을 {MAX_CANVAS_BLOCKS}개까지 배치할 수 있습니다."

Symbol = Annotated[str, Field(pattern=r"^[A-Za-z0-9.^=_\-]{1,40}$")]
Series = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{1,80}$")]
BlockId = Annotated[str, Field(pattern=r"^[A-Za-z0-9:_\-]{1,120}$")]


class CanvasBlockLimitError(ValueError):
    pass


class PriceQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["price"] = "price"
    ticker: Symbol
    interval: Literal["1d", "1wk"] = "1d"
    count: int = Field(default=120, ge=2, le=200)
    instances: str = Field(default="[]", max_length=20000)


class ClosingPriceQuery(PriceQuery):
    """Read the completed close with no corporate-action adjustment."""


class SecQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["sec"] = "sec"
    ticker: Symbol
    overview: Literal[True] | None = None


class SecQuarterQuery(SecQuery):
    metric: Literal["revenue", "netIncome", "dilutedEps"]
    quarters: int
    through: date | None = None


class FredQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["fred"] = "fred"
    series: Series


ResearchCanvasQuery = Annotated[
    PriceQuery | SecQuery | FredQuery, Field(discriminator="type")
]


class BlockMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: BlockId
    title: str = Field(min_length=1, max_length=160)
    query: ResearchCanvasQuery | None = None
    source: str | None = Field(default=None, max_length=160)
    asOf: str | None = Field(default=None, max_length=40)
    sourceUrl: str | None = Field(default=None, max_length=500)
    analysisAt: str | None = Field(default=None, max_length=40)


class Block(BlockMetadata):
    program: str = Field(min_length=1, max_length=60000)


class CanvasBlock(BlockMetadata):
    """Compact client view of the current Research Canvas, including grid position."""

    program: str | None = Field(default=None, max_length=60000)
    statement: str | None = Field(default=None, pattern=rf"^{NAME}$", max_length=500)
    parentId: BlockId | None = None
    queryIsCurrent: bool = False
    evidence: list[CanvasQueryEvidence] = Field(default_factory=list, max_length=3)
    x: int | None = Field(default=None, ge=0, le=24)
    y: int | None = Field(default=None, ge=0, le=10000)
    w: int | None = Field(default=None, ge=1, le=24)
    h: int | None = Field(default=None, ge=1, le=10000)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=4000)


class Quote(BaseModel):
    id: BlockId
    text: str = Field(min_length=1, max_length=2000)


class Request(BaseModel):
    skillIds: SkillIds | None = None
    workbook: LegacyWorkbook | None = None
    supportsExtendedCharts: bool | None = None
    question: str = Field(min_length=1, max_length=4000)
    ticker: Symbol | None = None
    program: str | None = Field(
        default=None, min_length=1, max_length=MAX_CANVAS_PROGRAM_LENGTH
    )
    state: ChatState | None = Field(
        default=None, max_length=100
    )
    richTextState: dict[str, RichTextDocument] | None = Field(default=None, max_length=100)
    blocks: list[Block] | None = Field(default=None, min_length=1, max_length=8)
    quote: Quote | None = None
    canvas: list[CanvasBlock] | None = Field(default=None, max_length=MAX_CANVAS_BLOCKS)
    selectedIds: list[BlockId] | None = Field(default=None, max_length=24)
    contextMode: Literal["auto", "answer"] | None = None
    history: list[HistoryMessage] | None = Field(default=None, max_length=8)

    @property
    def reference_ids(self) -> list[str]:
        selected = self.selectedIds or []
        if self.quote:
            if self.contextMode == "auto":
                return list(dict.fromkeys([self.quote.id, *selected]))
            return [self.quote.id]
        return selected

    @model_validator(mode="after")
    def check_scope(self):
        ids = [block.id for block in self.blocks or []]
        canvas_ids = [block.id for block in self.canvas or []]
        selected = self.selectedIds or []
        if not self.question.strip() or any(
            len(items) != len(set(items)) for items in (ids, canvas_ids, selected)
        ):
            raise ValueError("리서치 캔버스 질문과 서로 다른 블록 ID가 필요합니다.")
        known = set(canvas_ids) | set(ids)
        if len(known) > MAX_CANVAS_BLOCKS:
            raise ValueError(BLOCK_LIMIT_MESSAGE)
        if any(block_id not in known for block_id in selected):
            raise ValueError("선택한 블록이 현재 리서치 캔버스에 속하지 않습니다.")
        if self.quote is not None and self.quote.id not in known:
            raise ValueError("인용이 현재 리서치 캔버스에 속하지 않습니다.")
        evidence_scope = set(self.reference_ids[:4])
        for block in self.canvas or []:
            if block.id not in evidence_scope:
                block.evidence = []
        return self


def _blank_identifier(value):
    return value.strip() or None if isinstance(value, str) else value


class PanelPlan(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    type: Literal["price", "sec", "fred", "visual", "prose", "symbol", "valuation", "observation", "comparison", "volume_profile", "checklist", "earnings_scenario"]
    ticker: Annotated[Symbol | None, BeforeValidator(_blank_identifier)] = None
    criteria: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=8)
    observation_id: str | None = Field(default=None, max_length=64)
    observation_ids: list[str] = Field(default_factory=list, max_length=8)
    include_eps: bool = False
    scenario_view: Literal["calculator", "waterfall", "sensitivity", "scenarios"] = "calculator"
    valuation_basis: Literal["trailing", "implied_eps"] = "trailing"
    baseline_eps: float | None = None
    baseline_multiple: float | None = None
    alternate_eps: float | None = None
    alternate_multiple: float | None = None
    optimistic_eps: float | None = None
    optimistic_multiple: float | None = None
    scenario_currency: str | None = Field(default=None, max_length=12)
    scenario_multiples: list[float] = Field(default_factory=list, max_length=8)
    sensitivity_pct: float = Field(default=10, ge=0, le=100)
    change_plot: Literal["line", "bar", "table"] = "table"
    change_category: str | None = None
    change_fields: list[str] = Field(default_factory=list, max_length=8)
    sort_direction: Literal["asc", "desc"] = "desc"
    rank_by_absolute: bool = False
    show_item_details: bool = False
    limit: int | None = Field(default=None, ge=1, le=100)
    dataset: Literal["rows", "changes", "horizons", "gross", "weeklyChanges", "windowChanges", "balanceExtremes", "quarterlySegments"] = "rows"
    plot: Literal["line", "bar", "table", "ranking", "composition", "relationship", "contribution", "selection", "heatmap"] = "table"
    category: str | None = Field(default=None, max_length=100)
    value_fields: list[str] = Field(default_factory=list, max_length=8)
    data_source: Literal["price", "sec", "fred"] | None = None
    query_ref: Annotated[str | None, BeforeValidator(_blank_identifier)] = Field(default=None, pattern=rf"^{NAME}$", max_length=500)
    interval: Literal["1d", "1wk"] = "1d"
    count: int = Field(default=120, ge=2, le=200)
    indicators: list[AgentIndicator] = Field(default_factory=list, max_length=8)
    indicator_only: bool = False
    series: Annotated[Series | None, BeforeValidator(_blank_identifier)] = None
    fred_display: Literal["table", "chart", "chart_and_table"] = "table"
    visualization: str = Field(default="", max_length=800)
    fiscal_view: Literal["annual_metrics", "annual_growth", "annual_segments"] | None = None
    fiscal_years: int = Field(default=3, ge=1, le=10)
    fiscal_through: date | None = None
    price_detail: Literal["indicator_threshold", "band_breaches", "indicator_rising", "volume_ranking"] | None = None
    indicator_threshold: float | None = None
    threshold_relation: Literal["gt", "ge", "lt", "le"] = "gt"
    price_months: int | None = Field(default=None, ge=1, le=8)

    def query(self, default_ticker: str | None) -> ResearchCanvasQuery | None:
        ticker = (self.ticker or default_ticker or "").upper()
        source = self.data_source if self.type == "visual" else self.type
        if self.type == "checklist":
            return FredQuery(series=self.series.upper()) if self.series else None
        if self.type == "visual" and ((source == "fred" and not self.series) or
                                      (source in ("price", "sec") and not ticker)):
            return None
        if source == "price":
            ids = [
                item.instanceId or instance_id(item.name, item.request().parameters)
                for item in self.indicators
            ]
            if len(ids) != len(set(ids)):
                raise ValueError("중복된 지표 설정입니다.")
            instances = json.dumps(
                [item.model_dump(exclude_none=True) for item in self.indicators],
                separators=(",", ":"),
            )
            return PriceQuery(
                ticker=ticker,
                interval=self.interval,
                count=self.count,
                instances=instances,
            )
        if source == "sec":
            return SecQuery(ticker=ticker)
        if source == "fred":
            return FredQuery(series=(self.series or "").upper())
        return None


class Plan(BaseModel):
    research_followup: bool = False
    edit_selected: bool = False
    edit_ids: list[BlockId] = Field(default_factory=list, max_length=8)
    add_to_canvas: bool = False
    inline: bool = False
    overview_ticker: Annotated[Symbol | None, BeforeValidator(_blank_identifier)] = None
    context_ids: list[BlockId] = Field(default_factory=list, max_length=4)
    explain_canvas: bool = False
    synthesize_evidence: bool = False
    panels: list[PanelPlan] = Field(default_factory=list, max_length=12)
    answer: str = Field(default="", max_length=1500)
