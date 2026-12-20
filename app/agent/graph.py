from app.agent.executor import Executor
from app.agent.nodes import (
    answer,
    error,
    execute,
    generate,
    guard,
    normalize,
    refuse,
    repair,
    repair_limit,
    retry,
)
from app.agent.state import AgentState
from app.llm import LLMClient
from langgraph.graph import END, START, StateGraph


def _guard_router(state: AgentState) -> str:
    if state["guard_allowed"]:
        return "execute"
    if state["repair_needed"]:
        return "repair"
    if state["status"] == "REPAIR_LIMIT":
        return "repair_limit"
    return "refuse"


def _execution_router(state: AgentState) -> str:
    return state["execution_status"] or "ERROR"


def build_graph(llm: LLMClient, executor: Executor):
    graph = StateGraph(AgentState)

    async def generate_node(state: AgentState) -> dict:
        return await generate(state, llm)

    async def repair_node(state: AgentState) -> dict:
        return await repair(state, llm)

    async def execute_node(state: AgentState) -> dict:
        return await execute(state, executor)

    graph.add_node("normalize", normalize)
    graph.add_node("generate", generate_node)
    graph.add_node("guard", guard)
    graph.add_node("repair", repair_node)
    graph.add_node("execute", execute_node)
    graph.add_node("retry", retry)
    graph.add_node("answer", answer)
    graph.add_node("refuse", refuse)
    graph.add_node("repair_limit", repair_limit)
    graph.add_node("error", error)

    graph.add_edge(START, "normalize")
    graph.add_edge("normalize", "generate")
    graph.add_edge("generate", "guard")
    graph.add_conditional_edges(
        "guard", _guard_router, ["execute", "repair", "refuse", "repair_limit"]
    )
    graph.add_edge("repair", "guard")
    graph.add_conditional_edges(
        "execute",
        _execution_router,
        {"OK": "answer", "TRUNCATED": "answer", "RETRY": "retry", "ERROR": "error"},
    )
    graph.add_edge("retry", "execute")
    graph.add_edge("answer", END)
    graph.add_edge("refuse", END)
    graph.add_edge("repair_limit", END)
    graph.add_edge("error", END)

    return graph.compile()


async def run_agent_stream(
    llm: LLMClient,
    executor: Executor,
    *,
    question: str,
    schema_context: str = "",
    request_id: str = "",
):
    initial = {
        "request_id": request_id,
        "question": question,
        "schema_context": schema_context,
        "sql": None,
        "guard_allowed": False,
        "guard_reason": None,
        "repair_needed": False,
        "attempts": 0,
        "repair_count": 0,
        "execution_attempts": 0,
        "execution_status": None,
        "rows": (),
        "truncated": False,
        "last_error": None,
        "final_answer": None,
        "status": "RUNNING",
    }
    graph = build_graph(llm, executor)
    async for chunk in graph.astream(initial, stream_mode="updates"):
        yield chunk


async def run_agent(
    llm: LLMClient,
    executor: Executor,
    *,
    question: str,
    schema_context: str = "",
    request_id: str = "",
) -> dict:
    initial = {
        "request_id": request_id,
        "question": question,
        "schema_context": schema_context,
        "sql": None,
        "guard_allowed": False,
        "guard_reason": None,
        "repair_needed": False,
        "attempts": 0,
        "repair_count": 0,
        "execution_attempts": 0,
        "execution_status": None,
        "rows": (),
        "truncated": False,
        "last_error": None,
        "final_answer": None,
        "status": "RUNNING",
    }
    return await build_graph(llm, executor).ainvoke(initial)
