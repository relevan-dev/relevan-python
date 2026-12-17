"""RelevanRetriever: nodes, metadata, and search options."""

from __future__ import annotations

import json

import pytest
from llama_index.core.schema import MetadataMode
from llama_index.retrievers.relevan import RelevanFeedbackHandler, RelevanRetriever

from .conftest import (
    BASE_URL,
    INDEX,
    ORG,
    PRODUCT_URL,
    QUERY_ID,
    SESSION_ID,
    FakeApi,
    make_retriever,
)


def test_nodes_carry_query_id_and_position(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    nodes = make_retriever(handler).retrieve("turquoise velvet chair")

    assert [n.node.metadata["id"] for n in nodes] == ["p284", "p1604", "p29651"]
    assert [n.node.metadata["position"] for n in nodes] == [0, 1, 2]
    md = nodes[1].node.metadata
    assert md["query_id"] == api.query_id
    assert md["query_id"].startswith(QUERY_ID)
    assert len(md["query_id"]) > 300
    assert md["session_id"] == SESSION_ID
    assert md["index"] == INDEX
    assert md["org_id"] == ORG
    assert md["url"] == PRODUCT_URL
    assert md["title"] == "lenka 27 '' wide velvet wingback chair"
    assert nodes[1].node.node_id == "p1604"
    assert nodes[1].score == pytest.approx(23.897701)


def test_llm_sees_id_title_and_url_only(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    node = make_retriever(handler).retrieve("turquoise velvet chair")[1].node

    llm_text = node.get_content(metadata_mode=MetadataMode.LLM)
    assert "id: p1604" in llm_text
    assert f"url: {PRODUCT_URL}" in llm_text
    assert "query_id" not in llm_text
    assert "explanation" not in llm_text
    assert node.get_content(metadata_mode=MetadataMode.EMBED) == node.get_content()


def test_text_puts_the_title_field_first(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    node = make_retriever(handler).retrieve("q")[0].node

    assert node.get_content().startswith("name: adjustable 360 degree swivel velvet desk chair")


def test_content_fields_choose_the_text(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    node = make_retriever(handler, content_fields=["product_class", "missing"]).retrieve("q")[0]

    assert node.node.get_content() == "product_class: Office Chairs"


def test_search_request_options(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(
        handler,
        similarity_top_k=3,
        filters=[{"field": "product_class", "value": "Accent Chairs"}],
        partition="eu",
        session_id="chat-1",
        customer_id="user-9",
    )
    retriever.retrieve("turquoise velvet chair")

    body = json.loads(api.search.calls[0].request.content)
    assert body["query"] == "turquoise velvet chair"
    assert body["size"] == 3
    assert body["filters"] == [{"field": "product_class", "value": "Accent Chairs"}]
    assert body["partition"] == "eu"
    assert body["sessionId"] == "chat-1"
    assert body["customerId"] == "user-9"


def test_org_is_looked_up_once(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler, org=None)
    retriever.retrieve("a")
    retriever.retrieve("b")

    assert api.organizations.call_count == 1
    assert api.search.call_count == 2


async def test_async_retrieve(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    retriever = make_retriever(handler, org=None)
    nodes = await retriever.aretrieve("turquoise velvet chair")
    await retriever.aclose()

    assert nodes[0].node.metadata["query_id"] == api.query_id
    assert api.search.calls[0].request.headers["X-Relevan-Integration"] == "llama-index/0.1.0"


def test_reads_the_environment(
    api: FakeApi, handler: RelevanFeedbackHandler, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RELEVAN_API_KEY", "rel_env_key")
    monkeypatch.setenv("RELEVAN_ORG", ORG)
    monkeypatch.setenv("RELEVAN_INDEX", INDEX)
    monkeypatch.setenv("RELEVAN_API_URL", BASE_URL)

    RelevanRetriever(feedback_handler=handler).retrieve("q")

    assert api.search.calls[0].request.headers["x-api-key"] == "rel_env_key"


def test_index_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RELEVAN_INDEX", raising=False)
    with pytest.raises(ValueError, match="RELEVAN_INDEX"):
        RelevanRetriever(api_key="k")


@pytest.mark.parametrize("k", [0, 101])
def test_top_k_bounds(k: int) -> None:
    with pytest.raises(ValueError, match="similarity_top_k"):
        RelevanRetriever("docs", api_key="k", similarity_top_k=k)


def test_source_is_checked() -> None:
    with pytest.raises(ValueError, match="source"):
        RelevanRetriever("docs", api_key="k", source="staging")  # type: ignore[arg-type]
