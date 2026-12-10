"""Build a connected-canvas edit candidate; publish it only after every operation validates."""

import asyncio
from dataclasses import dataclass, field

from ..diagnostics import log_failure
from .openui.edit_validation import ensure_edit_budget


@dataclass
class EditBatch:
    document: dict
    completed: list[dict] = field(default_factory=list)
    preview: list[dict] = field(default_factory=list)
    rendered_prices: dict = field(default_factory=dict)
    inline_program: str | None = None

    def price_details(self):
        return {"chartPrices": list(self.rendered_prices.values())} if self.rendered_prices else {}


async def stage_edit_batch(document, operations, observations, *, generate, validate, turn_id, patches_only=False):
    batch = EditBatch(document)
    stage = "check_edit_batch"
    operation_index = kind = None
    try:
        ensure_edit_budget()
        for operation_index, operation in enumerate(operations, start=1):
            kind = operation["kind"]
            stage = "check_edit_targets"
            before = {block["id"] for block in batch.document["blocks"]}
            sources = [operation["blockId"]] if kind == "move" else operation.get("blockIds", [])
            if len(sources) != len(set(sources)) or set(sources) - before:
                raise ValueError("편집하려는 현재 캔버스 블록의 서로 다른 ID를 확인해 주세요.")
            placement = operation.get("placement")
            is_inline = operation.get("destination") == "inline"
            stage = "check_inline_destination"
            if patches_only and (kind in ("move", "delete") or placement):
                raise ValueError("블록 이동·삭제와 위치 지정에는 저장된 캔버스 작업본이 필요합니다.")
            if is_inline and (len(operations) != 1 or placement):
                raise ValueError("채팅에 표시할 표나 차트는 단독으로 만들어 주세요.")

            edit = operation
            if kind in ("create", "update"):
                stage = "check_observation_refs"
                observation_ids = operation.get("observationIds", [])
                if set(observation_ids) - observations.keys():
                    raise ValueError("현재 실행에서 확인한 조회 근거를 선택해 주세요.")
                evidence = {key: observations[key] for key in observation_ids} if observation_ids else observations
                stage = "generate_openui"
                output = await generate(operation, batch.document, sources, evidence, batch.rendered_prices)
                stage = "check_generated_openui"
                if is_inline:
                    if not output["inlineChatProgram"]:
                        raise ValueError("채팅에 표시할 OpenUI를 만들지 못했습니다.")
                    batch.inline_program = output["inlineChatProgram"]
                    return batch
                if not output["patches"]:
                    raise ValueError("검증할 OpenUI 변경분을 만들지 못했습니다.")
                edit = {"kind": kind, "patches": output["patches"]}
                if placement:
                    edit["placement"] = {"targetId": placement["anchorId"], "position": placement["position"]}
                elif patches_only or len(operations) == 1:
                    batch.preview.extend(output["patches"])

            stage = "validate_draft_edit"
            batch.document = await validate(batch.document, [edit], sources)
            after = {block["id"] for block in batch.document["blocks"]}
            batch.completed.append({
                "kind": kind, "createdBlockIds": sorted(after - before),
                "deletedBlockIds": sorted(before - after),
                "updatedBlockIds": [block_id for block_id in sources if block_id in after],
            })
        return batch
    except (Exception, asyncio.CancelledError) as error:
        reason = "cancelled" if isinstance(error, asyncio.CancelledError) else (
            "rejected" if isinstance(error, ValueError) else "exception"
        )
        log_failure(
            "edit_canvas_failed", stage=stage, reason=reason, error_type=type(error).__name__,
            code=getattr(error, "code", None), operation=kind, operation_index=operation_index, turn_id=turn_id,
        )
        raise
