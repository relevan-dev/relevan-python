"""RelevanFeedbackHandler details: streaming, install, and limits."""

from __future__ import annotations

from llama_index.core.base.response.schema import StreamingResponse
from llama_index.core.instrumentation import get_dispatcher
from llama_index.core.query_engine import RetrieverQueryEngine
from llama_index.retrievers.relevan import RelevanFeedbackHandler, get_feedback_handler

from .conftest import FakeApi, ScriptedLLM, make_retriever


def test_streaming_response_is_judged_with_report_cited(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler), llm=ScriptedLLM(answer="Try [p29651]."), streaming=True
    )

    response = engine.query("turquoise velvet chair")
    assert isinstance(response, StreamingResponse)
    text = "".join(response.response_gen)
    assert handler.flush(timeout=5)
    assert api.feedback.calls == []

    assert handler.report_cited(text, response.source_nodes) == 1
    assert handler.flush(timeout=5)
    assert text == "Try [p29651]."
    assert [b["objectId"] for b in api.feedback_bodies()] == ["p29651"]


def test_report_cited_with_a_finished_stream(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler), llm=ScriptedLLM(answer="Try [p284]."), streaming=True
    )

    streaming = engine.query("turquoise velvet chair")
    assert isinstance(streaming, StreamingResponse)
    response = streaming.get_response()

    assert handler.report_cited(response) == 1


def test_report_cited_with_text_and_nodes(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    nodes = make_retriever(handler).retrieve("q")

    assert handler.report_cited("I picked [p284].", nodes) == 1
    assert handler.flush(timeout=5)
    assert [b["objectId"] for b in api.feedback_bodies()] == ["p284"]


def test_install_is_idempotent() -> None:
    handler = RelevanFeedbackHandler()
    dispatcher = get_dispatcher()
    before = len(dispatcher.span_handlers)

    handler.install()
    handler.install()
    assert len(dispatcher.span_handlers) == before + 1

    handler.uninstall()
    assert len(dispatcher.span_handlers) == before


def test_shared_handler_is_installed_once() -> None:
    assert get_feedback_handler() is get_feedback_handler()


def test_runs_are_judged_once_each(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler), llm=ScriptedLLM(answer="[p284]")
    )

    engine.query("a")
    engine.query("b")
    assert handler.flush(timeout=5)

    assert [b["queryId"] for b in api.feedback_bodies()] == api.query_ids


def test_a_result_from_several_searches_counts_once(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    engine = RetrieverQueryEngine.from_args(
        make_retriever(handler), llm=ScriptedLLM(answer="The wingback chair [p1604].")
    )

    @get_dispatcher().span
    def conversation() -> None:
        engine.query("a")
        engine.query("b")

    conversation()
    assert handler.flush(timeout=5)

    assert [(b["objectId"], b["queryId"]) for b in api.feedback_bodies()] == [
        ("p1604", api.query_ids[-1])
    ]
