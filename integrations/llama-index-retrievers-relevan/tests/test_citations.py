"""Which results an answer cites."""

from __future__ import annotations

import pytest
from llama_index.retrievers.relevan._citations import cited, mentions_url, numbered_citations
from llama_index.retrievers.relevan._nodes import ResultRef

URL = "https://docs.example.test/keys"


@pytest.mark.parametrize(
    "text",
    [
        "See https://docs.example.test/keys.",
        "See https://docs.example.test/keys/ for more",
        "See [docs.example.test/keys]",
        "(docs.example.test/keys)",
    ],
)
def test_url_mentions(text: str) -> None:
    assert mentions_url(text, URL)


@pytest.mark.parametrize(
    "text",
    [
        "See https://docs.example.test/keys-rotation",
        "See https://docs.example.test/keys/rotate",
        "See https://docs.example.test/keys.html",
        "See subdocs.example.test/keys",
        "See docs.example.test",
    ],
)
def test_not_url_mentions(text: str) -> None:
    assert not mentions_url(text, URL)


def ref(object_id: str, url: str | None = None) -> ResultRef:
    return ResultRef("acme", "docs", object_id, "q-1", 0, url=url)


def test_cited_by_id_or_url() -> None:
    refs = [ref("a1"), ref("b2", URL), ref("c3")]

    assert cited("Use [a1] and docs.example.test/keys.", refs) == refs[:2]
    assert cited("Use a1 and c3", refs) == []


def test_numbered_citations() -> None:
    assert numbered_citations("Yes [1], and [2, 3]. Not [x].") == {1, 2, 3}
