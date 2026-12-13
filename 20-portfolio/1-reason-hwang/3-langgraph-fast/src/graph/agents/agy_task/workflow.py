from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from infrastructure.llm.agy_task import delegate_agy_task


class TaskInput(TypedDict):
    task: str


class TaskOutput(TypedDict):
    result: str


class TaskState(TaskInput, TaskOutput):
    pass


async def delegate(state: TaskInput) -> TaskOutput:
    return {"result": await delegate_agy_task(state["task"])}


def build_graph():
    graph = StateGraph(TaskState, input_schema=TaskInput, output_schema=TaskOutput)
    graph.add_node("delegate", delegate)
    graph.add_edge(START, "delegate")
    graph.add_edge("delegate", END)
    return graph.compile()


agy_task = build_graph()
