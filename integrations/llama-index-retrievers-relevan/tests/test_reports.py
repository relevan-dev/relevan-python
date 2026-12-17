"""report_click, report_conversion, report_judgment, and the feedback route."""

from __future__ import annotations

import logging

import pytest
from llama_index.core.schema import TextNode
from llama_index.retrievers.relevan import RelevanFeedbackHandler, _api

from .conftest import BASE_URL, INDEX, ORG, SESSION_ID, FakeApi, make_retriever


def test_report_click_is_one_line(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler)
    nodes = retriever.retrieve("turquoise velvet chair")

    assert retriever.report_click(nodes[1]) is True

    assert api.feedback_bodies() == [
        {
            "actionName": "click",
            "queryId": api.query_id,
            "objectId": "p1604",
            "position": 1,
            "sessionId": SESSION_ID,
        }
    ]
    request = api.feedback.calls[0].request
    assert request.url == f"{BASE_URL}/v1-beta/{ORG}/indexes/{INDEX}/feedback"
    assert request.headers["X-Relevan-Integration"] == "llama-index/0.1.0"


def test_report_click_from_a_click_route(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler)

    assert retriever.report_click(object_id="p284", query_id="opaque-id", position=0)

    assert api.feedback_bodies() == [
        {"actionName": "click", "queryId": "opaque-id", "objectId": "p284", "position": 0}
    ]


def test_report_conversion_is_one_line(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler)
    nodes = retriever.retrieve("turquoise velvet chair")

    assert retriever.report_conversion(nodes[1], label="purchase") is True

    assert api.feedback_bodies() == [
        {
            "actionName": "conversion",
            "queryId": api.query_id,
            "objectId": "p1604",
            "position": 1,
            "label": "purchase",
            "sessionId": SESSION_ID,
        }
    ]


def test_conversion_by_session(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler, session_id="chat-1", customer_id="user-9")

    assert retriever.report_conversion(label="signup")

    assert api.feedback_bodies() == [
        {
            "actionName": "conversion",
            "label": "signup",
            "sessionId": "chat-1",
            "customerId": "user-9",
        }
    ]


def test_conversion_needs_a_target(handler: RelevanFeedbackHandler) -> None:
    with pytest.raises(ValueError, match="needs a node"):
        make_retriever(handler).report_conversion(label="purchase")
    with pytest.raises(ValueError, match="label"):
        make_retriever(handler).report_conversion(label="")


async def test_async_reports(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler)
    nodes = await retriever.aretrieve("turquoise velvet chair")

    assert await retriever.areport_click(nodes[0])
    assert await retriever.areport_conversion(nodes[0], label="purchase")
    assert await retriever.areport_judgment(nodes[2], 0, description="Not turquoise.")
    await retriever.aclose()

    assert [b["actionName"] for b in api.feedback_bodies()] == [
        "click",
        "conversion",
        "llm_judgment",
    ]
    assert api.feedback_bodies()[2]["grade"] == 0
    assert api.feedback_bodies()[2]["description"] == "Not turquoise."


def test_report_judgment_checks_the_grade(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler)
    node = retriever.retrieve("q")[0]

    with pytest.raises(ValueError, match="grade"):
        retriever.report_judgment(node, 3)
    with pytest.raises(ValueError, match="grade"):
        retriever.report_judgment(node, True)


def test_node_without_relevan_metadata_is_refused(handler: RelevanFeedbackHandler) -> None:
    with pytest.raises(ValueError, match="RelevanRetriever"):
        make_retriever(handler).report_click(TextNode(text="x"))


def test_a_failed_request_returns_false_and_logs(
    api: FakeApi, handler: RelevanFeedbackHandler, caplog: pytest.LogCaptureFixture
) -> None:
    retriever = make_retriever(handler)
    node = retriever.retrieve("q")[0]
    api.feedback_status = 400

    with caplog.at_level(logging.WARNING, logger="llama_index.retrievers.relevan"):
        assert retriever.report_click(node) is False

    assert "Relevan feedback failed" in caplog.text


def test_feedback_route_follows_the_one_constant(
    api: FakeApi, handler: RelevanFeedbackHandler, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _api.FEEDBACK_API_VERSION == "v1-beta"
    monkeypatch.setattr(_api, "FEEDBACK_API_VERSION", "v1")
    retriever = make_retriever(handler)

    retriever.report_click(retriever.retrieve("q")[0])

    assert api.feedback.calls[0].request.url == f"{BASE_URL}/v1/{ORG}/indexes/{INDEX}/feedback"
