"""Shared fixtures: a fake Relevan API on respx, and scripted LLMs."""

from __future__ import annotations

import copy
import itertools
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from llama_index.core.base.llms.types import (
    CompletionResponse,
    CompletionResponseGen,
    LLMMetadata,
)
from llama_index.core.llms import CustomLLM
from llama_index.retrievers.relevan import RelevanFeedbackHandler, RelevanRetriever

BASE_URL = "https://api.relevan.test"
ORG = "acme"
INDEX = "wands"
SESSION_ID = "81a5dcc2-4ea0-47b7-a4bd-20f70dd90e5f"
# The queryId is an opaque AWS trace id that can run to a few hundred
# characters. The tests check that it comes back exactly as the search sent it.
QUERY_ID = "Root=1-6b0dd7e1-6e1d940e05e14b6679a89e1c;Parent=53995c3f42cd8ad8;Sampled=1;" + (
    "Lineage=a87bd80c:0|" * 14
)
PRODUCT_URL = "https://shop.example.test/products/p1604"

_search_numbers = itertools.count()

FIXTURE = Path(__file__).parent / "fixtures" / "search_wands_turquoise_velvet_chair.json"


def search_body(query_id: str = QUERY_ID) -> dict[str, Any]:
    """A real search response (wands-bench, size 3) with a URL on its 2nd result."""
    data: dict[str, Any] = json.loads(FIXTURE.read_text("utf-8"))
    data = copy.deepcopy(data)
    data["searchContext"]["queryId"] = query_id
    data["searchContext"]["sessionId"] = SESSION_ID
    data["results"][1]["document"]["url"] = PRODUCT_URL
    return data


class FakeApi:
    """The routes the integration calls, with every request kept."""

    def __init__(self, router: respx.MockRouter) -> None:
        self.router = router
        self.feedback_status = 202
        self.ids: list[str] | None = None
        self.query_ids: list[str] = []
        self.search = router.post(f"{BASE_URL}/v1/{ORG}/indexes/{INDEX}/search").mock(
            side_effect=self._search
        )
        self.feedback = router.post(url__regex=rf"{BASE_URL}/v1(-beta)?/.*/feedback").mock(
            side_effect=lambda request: httpx.Response(
                self.feedback_status, json={"message": "Feedback received"}
            )
        )
        self.organizations = router.get(f"{BASE_URL}/v1/organizations").mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "id": "org_1",
                        "slug": ORG,
                        "name": "Acme",
                        "createdAt": "2026-01-01T00:00:00Z",
                    }
                ],
            )
        )

    def _search(self, request: httpx.Request) -> httpx.Response:
        # Each search gets its own queryId, as in the real API.
        query_id = f"{QUERY_ID}{next(_search_numbers)}"
        self.query_ids.append(query_id)
        body = search_body(query_id)
        for result, object_id in zip(body["results"], self.ids or [], strict=False):
            result["id"] = object_id
        return httpx.Response(200, json=body)

    @property
    def query_id(self) -> str:
        """The queryId of the last search."""
        return self.query_ids[-1]

    def feedback_bodies(self) -> list[dict[str, Any]]:
        return [json.loads(call.request.content) for call in self.feedback.calls]


@pytest.fixture
def api() -> Iterator[FakeApi]:
    with respx.mock(assert_all_called=False) as router:
        yield FakeApi(router)


@pytest.fixture
def handler() -> Iterator[RelevanFeedbackHandler]:
    """A handler of its own, so tests do not share state."""
    h = RelevanFeedbackHandler().install()
    yield h
    h.flush(timeout=5)
    h.uninstall()


def make_retriever(
    handler: RelevanFeedbackHandler | None = None, **kwargs: Any
) -> RelevanRetriever:
    kwargs.setdefault("org", ORG)
    return RelevanRetriever(
        INDEX,
        api_key="rel_test_key",
        base_url=BASE_URL,
        feedback_handler=handler,
        **kwargs,
    )


class ScriptedLLM(CustomLLM):
    """A completion LLM that answers with fixed text, or raises."""

    answer: str = ""
    fail: bool = False

    @property
    def metadata(self) -> LLMMetadata:
        return LLMMetadata()

    def complete(self, prompt: str, formatted: bool = False, **kwargs: Any) -> CompletionResponse:
        if self.fail:
            raise RuntimeError("the model is down")
        return CompletionResponse(text=self.answer)

    def stream_complete(
        self, prompt: str, formatted: bool = False, **kwargs: Any
    ) -> CompletionResponseGen:
        text = self.complete(prompt, formatted, **kwargs).text
        yield CompletionResponse(text=text, delta=text)
