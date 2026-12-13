"""Edits planned by a CLI agent and rendered by the regular canvas renderer."""

from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

from ...nodes.openui.rich_text import RichTextEdit
from ...schemas import PanelPlan
from .canvas_edit_input import (
    CreateCanvasBlock,
    DeleteCanvasBlocks,
    MoveCanvasBlock,
    UpdateCanvasBlocks,
)


class AgentPanel(PanelPlan):
    """Server-rendered canvas panels. Put finished narrative in prose.visualization."""

    openui: str | None = Field(
        default=None, max_length=60_000,
        description="For type=visual, supply a complete display-only program rooted at root. "
                    "Reference the server-owned query result as canvasData when using data_source.",
    )

    @model_validator(mode="after")
    def complete_visual(self) -> Self:
        if self.type == "visual" and not self.openui:
            raise ValueError("A visual panel requires an OpenUI program.")
        return self



class AgentCreate(CreateCanvasBlock):
    instruction: str = Field(default="지정한 패널을 추가", min_length=1, max_length=2400)
    panels: list[AgentPanel] = Field(min_length=1, max_length=12)


class AgentUpdate(UpdateCanvasBlocks):
    instruction: str = Field(default="지정한 선언으로 수정", min_length=1, max_length=2400)
    replacement: RichTextEdit


AgentOperation = Annotated[
    AgentCreate | AgentUpdate | MoveCanvasBlock | DeleteCanvasBlocks,
    Field(discriminator="kind"),
]


class AgentEditInput(BaseModel):
    operations: list[AgentOperation] = Field(min_length=1, max_length=20)
