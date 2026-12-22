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


# Results ranked with the numeric ids 3, 1, 2: the 1st source is id 3.
RANKED = [
    ResultRef("acme", "docs", object_id, "q-1", position)
    for position, object_id in enumerate(["3", "1", "2"])
]


def test_numbered_sources_never_match_an_id() -> None:
    assert cited("Velvet is used [1].", RANKED, numbered=True) == []


def test_source_number_that_collides_with_another_id_cites_nothing() -> None:
    assert cited("Velvet is used [1].", RANKED) == []
    assert cited("Velvet is used [1, 2].", RANKED) == []


def test_numeric_id_that_is_its_own_source_number() -> None:
    in_order = [ResultRef("acme", "docs", str(n), "q-1", n - 1) for n in (1, 2, 3)]
    assert cited("Velvet is used [2].", in_order) == [in_order[1]]


def test_numeric_id_beyond_the_sources() -> None:
    refs = [*RANKED, ResultRef("acme", "docs", "17", "q-1", 3)]
    assert cited("See [17].", refs) == [refs[3]]


def test_bracketed_id_is_a_whole_token() -> None:
    refs = [ref("a1"), ref("b2"), ref("c3")]

    assert cited("Use [a1, c3].", refs) == [refs[0], refs[2]]
    assert cited("Use [a1; b2].", refs) == refs[:2]
    assert cited("Use [a1-old] or [xa1].", refs) == []
    assert cited("Read [a1](https://example.test/a1).", refs) == []


def test_numbered_citations_skip_link_text() -> None:
    assert numbered_citations("Read [1](https://example.test/1) and [2].") == {2}


@pytest.mark.parametrize("url", ["/pricing", "/", "a", "pricing", "docs.example.test/keys"])
def test_relative_or_hostless_url_is_never_mentioned(url: str) -> None:
    text = f"See https://other.example.test/pricing, a page, and {url} and {URL}."
    assert not mentions_url(text, url)


def test_url_inside_another_link_is_not_mentioned() -> None:
    assert not mentions_url(f"See https://other.example.test/?next={URL}", URL)
    assert not mentions_url("See https://other.example.test/docs.example.test/keys", URL)
