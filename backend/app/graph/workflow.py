"""LangGraph multi-agent workflow orchestration with PostgreSQL / MemorySaver checkpointing."""

from functools import lru_cache
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy import Engine

from backend.app.config import get_settings
from backend.app.graph.nodes import make_nodes
from backend.app.graph.state import AgentState
from backend.app.utils.logging import get_logger

logger = get_logger("graph.workflow")


def _route_after_supervisor(state: AgentState) -> str:
    plan = state.get("route_plan") or []
    if not plan:
        return "response_builder"
    first = plan[0]
    if first == "unsupported":
        return "unsupported"
    return first


def _route_next_agent(state: AgentState) -> str:
    plan = state.get("route_plan") or []
    executed = set(state.get("executed_agents") or [])
    for step in plan:
        if step not in executed and step in {"data_analyst", "anomaly", "bi", "reporting"}:
            return step
    return "response_builder"


def _build_checkpointer(engine: Engine | None = None):
    """Use PostgresSaver when PostgreSQL is configured and reachable; otherwise MemorySaver."""
    settings = get_settings()
    dsn = settings.effective_database_url
    use_pg = (
        bool(dsn)
        and dsn.startswith("postgresql")
        and (engine is None or engine.dialect.name == "postgresql")
    )
    if use_pg:
        try:
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg_pool import ConnectionPool

            raw_pg_dsn = dsn.replace("postgresql+psycopg://", "postgresql://")
            pool = ConnectionPool(
                conninfo=raw_pg_dsn,
                min_size=1,
                max_size=4,
                kwargs={"autocommit": True, "prepare_threshold": 0},
                open=True,
                timeout=3.0,
            )
            saver = PostgresSaver(pool)
            saver.setup()
            logger.info("Initialized LangGraph PostgresSaver checkpointer.")
            return saver
        except Exception as exc:
            logger.warning("PostgresSaver unavailable (%s); falling back to MemorySaver.", exc)
    return MemorySaver()


def compile_workflow(
    *,
    engine: Engine | None = None,
    checkpointer: Any | None = None,
):
    """Build and compile the RevenuePulse LangGraph StateGraph."""
    nodes = make_nodes(engine=engine)
    graph = StateGraph(AgentState)

    graph.add_node("supervisor", nodes["supervisor"])
    graph.add_node("data_analyst", nodes["data_analyst"])
    graph.add_node("anomaly", nodes["anomaly"])
    graph.add_node("bi", nodes["bi"])
    graph.add_node("reporting", nodes["reporting"])
    graph.add_node("unsupported", nodes["unsupported"])
    graph.add_node("response_builder", nodes["response_builder"])

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        _route_after_supervisor,
        {
            "data_analyst": "data_analyst",
            "anomaly": "anomaly",
            "bi": "bi",
            "reporting": "reporting",
            "unsupported": "unsupported",
            "response_builder": "response_builder",
        },
    )

    for agent_name in ("data_analyst", "anomaly", "bi", "reporting"):
        graph.add_conditional_edges(
            agent_name,
            _route_next_agent,
            {
                "data_analyst": "data_analyst",
                "anomaly": "anomaly",
                "bi": "bi",
                "reporting": "reporting",
                "response_builder": "response_builder",
            },
        )

    graph.add_edge("unsupported", END)
    graph.add_edge("response_builder", END)

    cp = checkpointer if checkpointer is not None else _build_checkpointer(engine=engine)
    return graph.compile(checkpointer=cp)


@lru_cache
def get_compiled_workflow():
    """Return cached compiled LangGraph application."""
    return compile_workflow()


def invoke_agent_workflow(
    *,
    question: str,
    conversation_id: str = "default",
    request_id: str = "-",
    workflow=None,
) -> AgentState:
    """Invoke the multi-agent workflow with persistent conversation thread_id."""
    app = workflow or get_compiled_workflow()
    config = {"configurable": {"thread_id": conversation_id}}

    # Preserve prior active_filters and messages from checkpointer if present
    prior_filters: dict[str, Any] = {}
    prior_messages: list[dict[str, str]] = []
    try:
        snapshot = app.get_state(config)
        if snapshot and snapshot.values:
            prior_filters = dict(snapshot.values.get("active_filters") or {})
            prior_messages = list(snapshot.values.get("messages") or [])
    except Exception:
        pass

    initial_state: AgentState = {
        "conversation_id": conversation_id,
        "request_id": request_id,
        "user_question": question,
        "active_filters": prior_filters,
        "messages": prior_messages,
    }
    return app.invoke(initial_state, config=config)
