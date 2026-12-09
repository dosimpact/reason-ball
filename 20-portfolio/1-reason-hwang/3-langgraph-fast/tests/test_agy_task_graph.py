from unittest.mock import AsyncMock

import pytest

from graph.primary_graphs.agy_task import workflow


@pytest.mark.asyncio
async def test_graph_delegates_task_and_returns_only_the_result(monkeypatch):
    delegate = AsyncMock(return_value="점검 담당자는 민수입니다.")
    monkeypatch.setattr(workflow, "delegate_agy_task", delegate)

    result = await workflow.agy_task.ainvoke({"task": "메모에서 담당자를 찾아 주세요."})

    delegate.assert_awaited_once_with("메모에서 담당자를 찾아 주세요.")
    assert result == {"result": "점검 담당자는 민수입니다."}
