"""Relevan search and feedback as tools for LlamaIndex agents.

This module has no `from __future__ import annotations`: LlamaIndex reads the
tool methods' annotations at runtime to build each tool's schema.
"""

import json
from collections import OrderedDict
from typing import Any, Literal

from llama_index.core.schema import NodeWithScore
from llama_index.core.tools.tool_spec.base import BaseToolSpec
from pydantic import BaseModel, Field

from ._api import FeedbackResult, feedback_body
from ._nodes import ResultRef, require_ref
from .base import MAX_DESCRIPTION, RelevanRetriever, _check_grade

MAX_REMEMBERED_SEARCHES = 100
MAX_CONTENT_CHARS = 2000


class ResultGrade(BaseModel):
    """The grade of one search result."""

    id: str = Field(description="The id of a result from the search.")
    grade: Literal[0, 1, 2] = Field(description="0 not useful, 1 a little useful, 2 very useful.")


class RelevanToolSpec(BaseToolSpec):
    """Two agent tools: `relevan_search` and `relevan_feedback`.

    `relevan_search` runs the retriever, so the feedback handler sends an
    `llm_judgment` for each result the agent's answer cites. With
    `relevan_feedback`, the model grades a search as a whole, which sends
    one `search_judgment` for that search.

    Args:
        retriever: The retriever the tools search with. Built from
            `retriever_kwargs` when not given.
        max_content_chars: The longest text of one result the model sees.
        **retriever_kwargs: Passed to `RelevanRetriever`.

    Example:
        >>> from llama_index.core.agent.workflow import FunctionAgent
        >>> tools = RelevanToolSpec(index="docs").to_tool_list()
        >>> agent = FunctionAgent(tools=tools, llm=llm)
    """

    # BaseToolSpec declares spec_functions as a plain list attribute.
    spec_functions = [  # noqa: RUF012
        ("relevan_search", "arelevan_search"),
        ("relevan_feedback", "arelevan_feedback"),
    ]

    def __init__(
        self,
        retriever: RelevanRetriever | None = None,
        *,
        max_content_chars: int = MAX_CONTENT_CHARS,
        **retriever_kwargs: Any,
    ) -> None:
        self.retriever = retriever or RelevanRetriever(**retriever_kwargs)
        self.max_content_chars = max_content_chars
        self._searches: OrderedDict[str, dict[str, ResultRef]] = OrderedDict()

    def _remember(self, nodes: list[NodeWithScore]) -> str:
        refs = [require_ref(n) for n in nodes]
        if not refs:
            return json.dumps({"index": self.retriever.index, "queryId": None, "results": []})
        query_id = refs[0].query_id
        self._searches[query_id] = {ref.object_id: ref for ref in refs}
        self._searches.move_to_end(query_id)
        while len(self._searches) > MAX_REMEMBERED_SEARCHES:
            self._searches.popitem(last=False)
        results = []
        for node, ref in zip(nodes, refs, strict=True):
            item: dict[str, Any] = {"id": ref.object_id, "position": ref.position}
            if ref.url:
                item["url"] = ref.url
            title = node.node.metadata.get("title")
            if title:
                item["title"] = title
            item["content"] = node.node.get_content()[: self.max_content_chars]
            results.append(item)
        return json.dumps(
            {"index": self.retriever.index, "queryId": query_id, "results": results},
            ensure_ascii=False,
        )

    def relevan_search(self, query: str) -> str:
        """Search the knowledge base and return the best results as JSON.

        Cite each result you use in your answer by its url, or by its id in
        brackets, such as [p284]. After you read the results, grade the search
        once with relevan_feedback, using its queryId.

        Args:
            query: What to search for, in plain words.
        """
        return self._remember(self.retriever.retrieve(query))

    async def arelevan_search(self, query: str) -> str:
        """Search the knowledge base and return the best results as JSON.

        Cite each result you use in your answer by its url, or by its id in
        brackets, such as [p284]. After you read the results, grade the search
        once with relevan_feedback, using its queryId.

        Args:
            query: What to search for, in plain words.
        """
        return self._remember(await self.retriever.aretrieve(query))

    def _judgment(
        self,
        query_id: str,
        grades: list[ResultGrade] | list[dict[str, Any]],
        grade: int | None,
        description: str | None,
    ) -> tuple[str, str, dict[str, Any]] | str:
        if grade is not None:
            try:
                grade = _check_grade(grade)
            except ValueError as error:
                return f"The judgment was not recorded: {error}."
        refs = self._searches.get(query_id)
        if refs is None:
            return f"Unknown queryId {query_id!r}. Pass the queryId that relevan_search returned."
        parsed = [
            g if isinstance(g, ResultGrade) else ResultGrade.model_validate(g) for g in grades
        ]
        results = [
            {"objectId": g.id, "grade": g.grade, "position": refs[g.id].position}
            for g in parsed
            if g.id in refs
        ]
        if not results and grade is None:
            return "No grade to send: none of the ids came from this search."
        any_ref = next(iter(refs.values()))
        body = feedback_body(
            "search_judgment",
            query_id=query_id,
            grade=grade,
            results=results or None,
            description=description[:MAX_DESCRIPTION] if description else None,
            **self.retriever._common(any_ref, None),
        )
        return any_ref.org_id, any_ref.index, body

    @staticmethod
    def _answer(result: FeedbackResult) -> str:
        if result.ok:
            return "Recorded. Thank you."
        if result.status == 409:
            return "This search was judged already. Each search takes one judgment."
        return f"The judgment was not recorded: {result.message}"

    def relevan_feedback(
        self,
        query_id: str,
        grades: list[ResultGrade],
        grade: int | None = None,
        description: str | None = None,
    ) -> str:
        """Grade one search once: how useful each result was for the question.

        Args:
            query_id: The queryId that relevan_search returned.
            grades: One grade per result you read: 0 not useful, 1 a little
                useful, 2 very useful.
            grade: Optional grade of the whole search, from 0 to 2.
            description: Optional: what you looked for, and why the results
                did or did not match.
        """
        built = self._judgment(query_id, grades, grade, description)
        if isinstance(built, str):
            return built
        return self._answer(self.retriever._send(*built))

    async def arelevan_feedback(
        self,
        query_id: str,
        grades: list[ResultGrade],
        grade: int | None = None,
        description: str | None = None,
    ) -> str:
        """Grade one search once: how useful each result was for the question.

        Args:
            query_id: The queryId that relevan_search returned.
            grades: One grade per result you read: 0 not useful, 1 a little
                useful, 2 very useful.
            grade: Optional grade of the whole search, from 0 to 2.
            description: Optional: what you looked for, and why the results
                did or did not match.
        """
        built = self._judgment(query_id, grades, grade, description)
        if isinstance(built, str):
            return built
        return self._answer(await self.retriever._asend(*built))
