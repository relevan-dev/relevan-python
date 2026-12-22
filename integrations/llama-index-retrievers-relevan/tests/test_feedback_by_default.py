"""Feedback fires by default: real LlamaIndex engines and agents, a fake API."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import pytest
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.base.llms.types import ChatMessage, MessageRole, ToolCallBlock
from llama_index.core.llms import MockFunctionCallingLLM
from llama_index.core.query_engine import CitationQueryEngine, RetrieverQueryEngine
from llama_index.retrievers.relevan import (
    INTEGRATION,
    RelevanFeedbackHandler,
    RelevanToolSpec,
    get_feedback_handler,
)

from .conftest import (
    BASE_URL,
    INDEX,
    ORG,
    PRODUCT_URL,
    QUERY_ID,
    SESSION_ID,
    FakeApi,
    ScriptedLLM,
    make_retriever,
)


def judgment(api: FakeApi, object_id: str, position: int) -> dict[str, Any]:
    assert api.query_id.startswith(QUERY_ID)
    return {
        "actionName": "llm_judgment",
        "queryId": api.query_id,
        "objectId": object_id,
        "position": position,
        "grade": 2,
        "sessionId": SESSION_ID,
    }


def test_query_engine_judges_cited_results_with_no_feedback_code(api: FakeApi) -> None:
    # No handler and no callback here: the retriever installs the shared one.
    retriever = make_retriever()
    engine = RetrieverQueryEngine.from_args(
        retriever, llm=ScriptedLLM(answer="The lenka wingback chair [p1604] is turquoise velvet.")
    )

    engine.query("turquoise velvet chair")
    assert get_feedback_handler().flush(timeout=5)

    assert api.feedback_bodies() == [judgment(api, "p1604", 1)]
    request = api.feedback.calls[0].request
    assert request.url == f"{BASE_URL}/v1-beta/{ORG}/indexes/{INDEX}/feedback"
    assert request.headers["X-Relevan-Integration"] == INTEGRATION == "llama-index/0.1.0"
    assert request.headers["x-api-key"] == "rel_test_key"
    search_request = api.search.calls[0].request
    assert search_request.headers["X-Relevan-Integration"] == "llama-index/0.1.0"


async def test_async_query_judges_cited_results(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler), llm=ScriptedLLM(answer=f"See {PRODUCT_URL}.")
    )

    await engine.aquery("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert api.feedback_bodies() == [judgment(api, "p1604", 1)]


def test_citation_query_engine_numbers(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    engine = CitationQueryEngine(
        retriever=make_retriever(handler),
        llm=ScriptedLLM(answer="Two match: the swivel chair [1] and the wingback [2]."),
    )

    response = engine.query("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert [n.node.get_content().split(":")[0] for n in response.source_nodes[:2]] == [
        "Source 1",
        "Source 2",
    ]
    bodies = sorted(api.feedback_bodies(), key=lambda b: b["position"])
    assert bodies == [judgment(api, "p284", 0), judgment(api, "p1604", 1)]


def test_citation_query_engine_numbers_with_numeric_ids(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    api.ids = ["3", "1", "2"]
    engine = CitationQueryEngine(
        retriever=make_retriever(handler), llm=ScriptedLLM(answer="Velvet is used [1].")
    )

    engine.query("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert api.feedback_bodies() == [judgment(api, "3", 0)]


def test_uncited_answer_sends_nothing(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler), llm=ScriptedLLM(answer="Several velvet chairs match.")
    )

    engine.query("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert api.feedback.calls == []


def test_failed_run_sends_nothing(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler), llm=ScriptedLLM(answer="[p1604]", fail=True)
    )

    with pytest.raises(RuntimeError):
        engine.query("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert api.feedback.calls == []


def test_feedback_false_sends_nothing(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler, feedback=False), llm=ScriptedLLM(answer="[p1604]")
    )

    engine.query("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert api.feedback.calls == []


def test_retrieval_alone_sends_nothing(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    make_retriever(handler).retrieve("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert api.feedback.calls == []


def test_eval_source_is_sent(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler, source="eval"), llm=ScriptedLLM(answer="[p284]")
    )

    engine.query("turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert api.feedback_bodies() == [{**judgment(api, "p284", 0), "source": "eval"}]


def agent_script(messages: Sequence[ChatMessage], **kwargs: Any) -> ChatMessage:
    """Search, then grade the search (with one id it did not return), then answer."""
    tool_messages = [m for m in messages if m.role == MessageRole.TOOL]
    if not tool_messages:
        return ChatMessage(
            role=MessageRole.ASSISTANT,
            blocks=[
                ToolCallBlock(
                    tool_call_id="call-1",
                    tool_name="relevan_search",
                    tool_kwargs={"query": "turquoise velvet chair"},
                )
            ],
        )
    if len(tool_messages) == 1:
        found = json.loads(str(tool_messages[0].content))
        return ChatMessage(
            role=MessageRole.ASSISTANT,
            blocks=[
                ToolCallBlock(
                    tool_call_id="call-2",
                    tool_name="relevan_feedback",
                    tool_kwargs={
                        "query_id": found["queryId"],
                        "grades": [
                            {"id": "p284", "grade": 1},
                            {"id": "p1604", "grade": 2},
                            {"id": "made-up", "grade": 0},
                        ],
                    },
                )
            ],
        )
    return ChatMessage(
        role=MessageRole.ASSISTANT,
        content="The lenka chair is turquoise velvet: shop.example.test/products/p1604.",
    )


async def test_agent_sends_search_judgment_and_cited_llm_judgment(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    tools: list[Any] = list(RelevanToolSpec(make_retriever(handler)).to_tool_list())
    agent = FunctionAgent(tools=tools, llm=MockFunctionCallingLLM(response_generator=agent_script))

    result = await agent.run("Find a turquoise velvet chair")
    assert handler.flush(timeout=5)

    assert "lenka" in str(result)
    assert api.feedback_bodies() == [
        {
            "actionName": "search_judgment",
            "queryId": api.query_id,
            "results": [
                {"objectId": "p284", "grade": 1, "position": 0},
                {"objectId": "p1604", "grade": 2, "position": 1},
            ],
            "sessionId": SESSION_ID,
        },
        judgment(api, "p1604", 1),
    ]
