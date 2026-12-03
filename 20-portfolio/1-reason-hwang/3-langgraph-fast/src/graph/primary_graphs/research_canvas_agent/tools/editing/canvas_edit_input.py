"""Model-facing input schema for canvas edits with explicit targets."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

_BlockId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
_Instruction = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2400)]
_BlockIds = Annotated[list[_BlockId], Field(min_length=1, max_length=8)]
_ObservationIds = Annotated[list[_BlockId], Field(max_length=16)]
_Position = Literal["before", "after", "inside"]


class _EditInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CanvasPlacement(_EditInput):
    anchorId: _BlockId
    position: _Position


class CreateCanvasBlock(_EditInput):
    kind: Literal["create"]
    instruction: _Instruction
    destination: Literal["canvas", "inline"] = "canvas"
    placement: CanvasPlacement | None = None
    observationIds: _ObservationIds | None = None


class UpdateCanvasBlocks(_EditInput):
    kind: Literal["update"]
    blockIds: _BlockIds
    instruction: _Instruction
    observationIds: _ObservationIds | None = None


class MoveCanvasBlock(_EditInput):
    kind: Literal["move"]
    blockId: _BlockId
    direction: Literal["up", "down"] | None = None
    targetId: _BlockId | None = None
    position: _Position | None = None

    @model_validator(mode="after")
    def validate_destination(self) -> Self:
        if self.direction is None and self.targetId is not None and self.position is not None:
            return self
        if self.direction is not None and self.targetId is None and self.position is None:
            return self
        raise ValueError("Provide either direction or both targetId and position.")


class DeleteCanvasBlocks(_EditInput):
    kind: Literal["delete"]
    blockIds: _BlockIds


CanvasEdit = Annotated[
    CreateCanvasBlock | UpdateCanvasBlocks | MoveCanvasBlock | DeleteCanvasBlocks,
    Field(discriminator="kind"),
]
CanvasEdits = Annotated[list[CanvasEdit], Field(min_length=1, max_length=20)]
