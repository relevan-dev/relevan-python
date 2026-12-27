"""RelevanToolSpec: the search and judgment tools an agent calls."""

from __future__ import annotations

import json
from typing import Any

import pytest
from llama_index.retrievers.relevan import RelevanFeedbackHandler, RelevanToolSpec, ResultGrade

from .conftest import PRODUCT_URL, FakeApi, make_retriever


def test_search_returns_the_query_id_and_results(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    spec = RelevanToolSpec(make_retriever(handler), max_content_chars=40)

    found = json.loads(spec.relevan_search("turquoise velvet chair"))

    assert found["index"] == "wands"
    assert found["queryId"] == api.query_id
    assert [r["id"] for r in found["results"]] == ["p284", "p1604", "p29651"]
    assert found["results"][1]["url"] == PRODUCT_URL
    assert found["results"][1]["position"] == 1
    assert len(found["results"][0]["content"]) == 40


def test_tool_list_names(handler: RelevanFeedbackHandler) -> None:
    tools = RelevanToolSpec(make_retriever(handler)).to_tool_list()

    assert [t.metadata.name for t in tools] == ["relevan_search", "relevan_feedback"]


def test_feedback_drops_ids_the_search_did_not_return(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    spec = RelevanToolSpec(make_retriever(handler))
    query_id = json.loads(spec.relevan_search("q"))["queryId"]

    answer = spec.relevan_feedback(
        query_id,
        [ResultGrade(id="p29651", grade=0), ResultGrade(id="other", grade=2)],
        grade=1,
        description="Only one is turquoise.",
    )

    assert answer.startswith("Recorded")
    [body] = api.feedback_bodies()
    assert body["actionName"] == "search_judgment"
    assert body["queryId"] == query_id
    assert body["results"] == [{"objectId": "p29651", "grade": 0, "position": 2}]
    assert body["grade"] == 1
    assert body["description"] == "Only one is turquoise."


def test_feedback_tells_the_model_about_a_second_judgment(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    spec = RelevanToolSpec(make_retriever(handler))
    query_id = json.loads(spec.relevan_search("q"))["queryId"]
    api.feedback_status = 409

    answer = spec.relevan_feedback(query_id, [ResultGrade(id="p284", grade=2)])

    assert "judged already" in answer


def test_feedback_for_an_unknown_search(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    spec = RelevanToolSpec(make_retriever(handler))

    assert "Unknown queryId" in spec.relevan_feedback("nope", [ResultGrade(id="p284", grade=2)])
    assert api.feedback.calls == []


@pytest.mark.parametrize("bad_grade", [99, -1, True, 1.5, "2"])
def test_feedback_rejects_a_search_grade_outside_0_to_2(
    api: FakeApi, handler: RelevanFeedbackHandler, bad_grade: Any
) -> None:
    spec = RelevanToolSpec(make_retriever(handler))
    query_id = json.loads(spec.relevan_search("q"))["queryId"]

    answer = spec.relevan_feedback(query_id, [ResultGrade(id="p284", grade=2)], grade=bad_grade)

    assert answer == f"The judgment was not recorded: grade must be 0, 1 or 2, got {bad_grade!r}."
    assert api.feedback_bodies() == []


async def test_async_feedback_rejects_a_search_grade_outside_0_to_2(
    api: FakeApi, handler: RelevanFeedbackHandler
) -> None:
    spec = RelevanToolSpec(make_retriever(handler))
    query_id = json.loads(await spec.arelevan_search("q"))["queryId"]

    answer = await spec.arelevan_feedback(query_id, [ResultGrade(id="p284", grade=2)], grade=99)

    assert answer.startswith("The judgment was not recorded")
    assert api.feedback_bodies() == []


async def test_async_tools(api: FakeApi, handler: RelevanFeedbackHandler) -> None:
    spec = RelevanToolSpec(make_retriever(handler))
    query_id = json.loads(await spec.arelevan_search("q"))["queryId"]

    answer = await spec.arelevan_feedback(query_id, [ResultGrade(id="p284", grade=2)])

    assert answer.startswith("Recorded")
