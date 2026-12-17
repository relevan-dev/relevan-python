"""Relevan retriever for LlamaIndex.

Relevan search returns each hit's full document, so the retriever builds each
node's text straight from the hit, with no second fetch. Every node carries
`query_id` and `position` in its metadata, which is what Relevan's feedback
route needs.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from llama_index.core.callbacks import CallbackManager
from llama_index.core.retrievers import BaseRetriever
from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

from ._api import INTEGRATION, FeedbackResult, apost_feedback, feedback_body, post_feedback
from ._nodes import NodeLike, ResultRef, require_ref
from .feedback import CITED_GRADE, RelevanFeedbackHandler, get_feedback_handler

Source = Literal["production", "eval"]
MAX_TOP_K = 100
MAX_DESCRIPTION = 2000
VALID_GRADES = (0, 1, 2)

LLM_METADATA_KEYS = ("id", "title", "url")
"""The metadata keys the LLM sees next to each node's text, so it can cite them."""


def _to_sdk_filter(f: Any) -> Any:
    """Turn a plain dict into the client's filter model. Client objects pass through.

    Accepted dict shapes:
      {"field": "category", "value": "Office Chairs"}    exact match
      {"field": "category", "values": ["a", "b"]}         any of
      {"field": "price", "gte": 10, "lte": 100}           range
    """
    if not isinstance(f, dict):
        return f
    from relevan._generated.models.search_filter_type_0 import SearchFilterType0
    from relevan._generated.models.search_filter_type_1 import SearchFilterType1
    from relevan._generated.models.search_range_filter import SearchRangeFilter

    if "field" not in f:
        raise ValueError(f"Filter needs a 'field' key: {f!r}")
    if "gte" in f or "lte" in f:
        return SearchRangeFilter.from_dict(f)
    if "values" in f:
        return SearchFilterType1.from_dict(f)
    if "value" in f:
        return SearchFilterType0.from_dict(f)
    raise ValueError(f"Filter needs 'value', 'values', or 'gte'/'lte': {f!r}")


def _check_grade(grade: Any) -> int:
    if isinstance(grade, bool) or grade not in VALID_GRADES:
        raise ValueError(f"grade must be 0, 1 or 2, got {grade!r}")
    return int(grade)


def _check_description(description: str | None) -> str | None:
    if description is not None and len(description) > MAX_DESCRIPTION:
        raise ValueError(f"description is over {MAX_DESCRIPTION} characters")
    return description


class RelevanRetriever(BaseRetriever):
    """Retrieve nodes from a Relevan index, with feedback on by default.

    Each search registers its results with the shared
    `RelevanFeedbackHandler`. When a query, a chat, or an agent run that used
    the results ends, the handler sends an `llm_judgment` for each result
    the answer cites. Pass `feedback=False` to turn that off.

    Args:
        index: The index to search. Defaults to the `RELEVAN_INDEX` variable.
        org: The organization slug or id. Defaults to the `RELEVAN_ORG`
            variable, else the first organization of the key, looked up once.
        api_key: Defaults to the `RELEVAN_API_KEY` variable.
        base_url: The API's base URL. Defaults to the `RELEVAN_API_URL`
            variable, else production.
        similarity_top_k: How many results to return, from 1 to 100.
        filters: Filters, joined with AND: plain dicts or the client's models.
        partition: The one partition to search, for a partitioned index.
        session_id: The conversation id, sent on each search and feedback.
        customer_id: A stable id of the end user.
        content_fields: The document fields in each node's text, in order.
            Default: the title field first, then every other field.
        url_field: The document field that holds each result's link.
        source: `"eval"` marks the feedback of a test run.
        feedback: Send `llm_judgment` for cited results by default.
        feedback_handler: The handler to register searches with. Defaults to
            `get_feedback_handler()`.
        client: A ready `relevan.Client`. Built on first use when not given.
        async_client: A ready `relevan.AsyncClient`. Built on first use.

    Example:
        >>> from llama_index.retrievers.relevan import RelevanRetriever
        >>> retriever = RelevanRetriever(index="products", similarity_top_k=5)
        >>> nodes = retriever.retrieve("turquoise velvet chair")
        >>> nodes[0].node.metadata["query_id"]
    """

    def __init__(
        self,
        index: str | None = None,
        *,
        org: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        similarity_top_k: int = 4,
        filters: Sequence[Any] | None = None,
        partition: str | None = None,
        session_id: str | None = None,
        customer_id: str | None = None,
        content_fields: Sequence[str] | None = None,
        url_field: str = "url",
        source: Source | None = None,
        feedback: bool = True,
        feedback_handler: RelevanFeedbackHandler | None = None,
        client: Any = None,
        async_client: Any = None,
        callback_manager: CallbackManager | None = None,
        verbose: bool = False,
    ) -> None:
        index = index or os.environ.get("RELEVAN_INDEX")
        if not index:
            raise ValueError("Pass index=, or set the RELEVAN_INDEX environment variable.")
        if not 1 <= similarity_top_k <= MAX_TOP_K:
            raise ValueError(
                f"similarity_top_k must be between 1 and {MAX_TOP_K}, got {similarity_top_k}"
            )
        if source is not None and source not in ("production", "eval"):
            raise ValueError(f"source must be 'production' or 'eval', got {source!r}")
        super().__init__(callback_manager=callback_manager, verbose=verbose)
        self.index = index
        self.org = org or os.environ.get("RELEVAN_ORG") or None
        self.similarity_top_k = similarity_top_k
        self.filters = list(filters) if filters else None
        self.partition = partition
        self.session_id = session_id
        self.customer_id = customer_id
        self.content_fields = list(content_fields) if content_fields is not None else None
        self.url_field = url_field
        self.source = source
        self.feedback = feedback
        self._api_key = api_key
        self._base_url = base_url or os.environ.get("RELEVAN_API_URL") or None
        self._client = client
        self._async_client = async_client
        self._owns_client = False
        self._owns_async_client = False
        self._resolved_org: str | None = None
        self._handler = (feedback_handler or get_feedback_handler()) if feedback else None

    # ---------- clients ----------

    def _client_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"api_key": self._api_key, "integration": INTEGRATION}
        if self._base_url:
            kwargs["base_url"] = self._base_url
        return kwargs

    @property
    def client(self) -> Any:
        """The `relevan.Client` this retriever uses, built on first use."""
        if self._client is None:
            from relevan import Client

            self._client = Client(**self._client_kwargs())
            self._owns_client = True
        return self._client

    @property
    def async_client(self) -> Any:
        """The `relevan.AsyncClient` this retriever uses, built on first use."""
        if self._async_client is None:
            from relevan import AsyncClient

            self._async_client = AsyncClient(**self._client_kwargs())
            self._owns_async_client = True
        return self._async_client

    def close(self) -> None:
        """Close the sync client, if this retriever built it."""
        if self._owns_client and self._client is not None:
            self._client.close()
            self._client = None
            self._owns_client = False

    async def aclose(self) -> None:
        """Close every client this retriever built."""
        if self._owns_async_client and self._async_client is not None:
            await self._async_client.aclose()
            self._async_client = None
            self._owns_async_client = False
        self.close()

    # ---------- org ----------

    def _org_from(self, orgs: list[Any]) -> str:
        if not orgs:
            raise ValueError("This Relevan API key has no organizations.")
        slug: str = orgs[0].slug or orgs[0].id
        return slug

    def _get_org(self) -> str:
        if self.org:
            return self.org
        if self._resolved_org is None:
            self._resolved_org = self._org_from(self.client.organizations.list())
        return self._resolved_org

    async def _aget_org(self) -> str:
        if self.org:
            return self.org
        if self._resolved_org is None:
            self._resolved_org = self._org_from(await self.async_client.organizations.list())
        return self._resolved_org

    # ---------- search ----------

    def _search_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"size": self.similarity_top_k}
        if self.filters:
            kwargs["filters"] = [_to_sdk_filter(f) for f in self.filters]
        if self.partition:
            kwargs["partition"] = self.partition
        if self.session_id:
            kwargs["session_id"] = self.session_id
        if self.customer_id:
            kwargs["customer_id"] = self.customer_id
        return kwargs

    def _text(self, fields: Mapping[str, Any], title_field: str | None) -> str:
        if self.content_fields is not None:
            keys = [f for f in self.content_fields if f in fields]
        else:
            keys = list(fields)
            if title_field and title_field in fields:
                keys.remove(title_field)
                keys.insert(0, title_field)
        return "\n".join(f"{key}: {fields[key]}" for key in keys)

    def _to_nodes(self, result: Any, org: str) -> list[NodeWithScore]:
        ctx = result.search_context
        title_field = getattr(ctx, "title_field", None)
        nodes: list[NodeWithScore] = []
        for position, hit in enumerate(result.results):
            fields = hit.document.to_dict()
            metadata: dict[str, Any] = {
                "id": hit.id,
                "score": hit.score,
                "position": position,
                "explanation": hit.explanation,
                "matched_fields": list(hit.matched_fields),
                "matched_terms": list(hit.matched_terms),
                "query_id": ctx.query_id,
                "session_id": ctx.session_id,
                "index": self.index,
                "org_id": org,
                "fields": fields,
            }
            if title_field and title_field in fields:
                metadata["title"] = fields[title_field]
            url = fields.get(self.url_field)
            if isinstance(url, str) and url:
                metadata["url"] = url
            node = TextNode(
                id_=hit.id,
                text=self._text(fields, title_field),
                metadata=metadata,
                excluded_llm_metadata_keys=[k for k in metadata if k not in LLM_METADATA_KEYS],
                excluded_embed_metadata_keys=list(metadata),
            )
            nodes.append(NodeWithScore(node=node, score=hit.score))
        if self._handler is not None:
            self._handler.track(ctx.query_id, self)
        return nodes

    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        org = self._get_org()
        result = self.client.search.search(
            org, self.index, query=query_bundle.query_str, **self._search_kwargs()
        )
        return self._to_nodes(result, org)

    async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        org = await self._aget_org()
        result = await self.async_client.search.search(
            org, self.index, query=query_bundle.query_str, **self._search_kwargs()
        )
        return self._to_nodes(result, org)

    # ---------- feedback ----------
    #
    # Each method returns True when the API accepted the event and never
    # raises for a failed request: it logs a warning instead. org_id and
    # index come from the node, so nodes from any RelevanRetriever can be
    # sent through this one's client.

    def _common(self, ref: ResultRef | None, session_id: str | None) -> dict[str, Any]:
        return {
            "session_id": session_id or (ref.session_id if ref else None) or self.session_id,
            "customer_id": self.customer_id,
            "source": self.source,
        }

    def _send(self, org: str, index: str, body: dict[str, Any]) -> FeedbackResult:
        return post_feedback(self.client, org, index, body)

    async def _asend(self, org: str, index: str, body: dict[str, Any]) -> FeedbackResult:
        return await apost_feedback(self.async_client, org, index, body)

    def _send_judgment(self, ref: ResultRef) -> FeedbackResult:
        body = feedback_body(
            "llm_judgment",
            query_id=ref.query_id,
            object_id=ref.object_id,
            position=ref.position,
            grade=CITED_GRADE,
            **self._common(ref, None),
        )
        return self._send(ref.org_id, ref.index, body)

    def _click(
        self,
        node: NodeLike | None,
        object_id: str | None,
        query_id: str | None,
        position: int | None,
        session_id: str | None,
    ) -> tuple[str, str, dict[str, Any]]:
        if node is not None:
            ref = require_ref(node)
            body = feedback_body(
                "click",
                query_id=ref.query_id,
                object_id=ref.object_id,
                position=ref.position,
                **self._common(ref, session_id),
            )
            return ref.org_id, ref.index, body
        if not object_id:
            raise ValueError("Pass the clicked node, or object_id with its query_id.")
        body = feedback_body(
            "click",
            query_id=query_id,
            object_id=object_id,
            position=position,
            **self._common(None, session_id),
        )
        return self._get_org(), self.index, body

    def report_click(
        self,
        node: NodeLike | None = None,
        *,
        object_id: str | None = None,
        query_id: str | None = None,
        position: int | None = None,
        session_id: str | None = None,
    ) -> bool:
        """Report that a person opened this result. Never use it for an agent's pick.

        Pass the node, or, in a click route, the `object_id`, `query_id` and
        `position` the page sent. An agent's pick is an `llm_judgment`,
        which the feedback handler sends for cited results.
        """
        org, index, body = self._click(node, object_id, query_id, position, session_id)
        return self._send(org, index, body).ok

    async def areport_click(
        self,
        node: NodeLike | None = None,
        *,
        object_id: str | None = None,
        query_id: str | None = None,
        position: int | None = None,
        session_id: str | None = None,
    ) -> bool:
        """Async version of `report_click`."""
        if node is None and self.org is None and self._resolved_org is None:
            await self._aget_org()
        org, index, body = self._click(node, object_id, query_id, position, session_id)
        return (await self._asend(org, index, body)).ok

    def _conversion(
        self,
        node: NodeLike | None,
        label: str,
        object_id: str | None,
        query_id: str | None,
        session_id: str | None,
    ) -> tuple[str, str, dict[str, Any]]:
        if not label:
            raise ValueError("label is required for a conversion, for example 'purchase'")
        if node is not None:
            ref = require_ref(node)
            body = feedback_body(
                "conversion",
                label=label,
                query_id=ref.query_id,
                object_id=ref.object_id,
                position=ref.position,
                **self._common(ref, session_id),
            )
            return ref.org_id, ref.index, body
        common = self._common(None, session_id)
        if not (query_id or common["session_id"] or common["customer_id"]):
            raise ValueError("A conversion needs a node, query_id, session_id or customer_id.")
        body = feedback_body(
            "conversion", label=label, query_id=query_id, object_id=object_id, **common
        )
        return self._get_org(), self.index, body

    def report_conversion(
        self,
        node: NodeLike | None = None,
        *,
        label: str,
        object_id: str | None = None,
        query_id: str | None = None,
        session_id: str | None = None,
    ) -> bool:
        """Report the outcome the search led to, such as `label="purchase"`.

        Pass the node the outcome is about, or tie the conversion to a
        search (`query_id`), a conversation (`session_id`), or the
        retriever's `customer_id`.
        """
        org, index, body = self._conversion(node, label, object_id, query_id, session_id)
        return self._send(org, index, body).ok

    async def areport_conversion(
        self,
        node: NodeLike | None = None,
        *,
        label: str,
        object_id: str | None = None,
        query_id: str | None = None,
        session_id: str | None = None,
    ) -> bool:
        """Async version of `report_conversion`."""
        if node is None and self.org is None and self._resolved_org is None:
            await self._aget_org()
        org, index, body = self._conversion(node, label, object_id, query_id, session_id)
        return (await self._asend(org, index, body)).ok

    def _judgment(
        self, node: NodeLike, grade: int, description: str | None
    ) -> tuple[str, str, dict[str, Any]]:
        ref = require_ref(node)
        body = feedback_body(
            "llm_judgment",
            query_id=ref.query_id,
            object_id=ref.object_id,
            position=ref.position,
            grade=_check_grade(grade),
            description=_check_description(description),
            **self._common(ref, None),
        )
        return ref.org_id, ref.index, body

    def report_judgment(
        self, node: NodeLike, grade: int, *, description: str | None = None
    ) -> bool:
        """Grade one result yourself: 0 not useful, 1 a little useful, 2 very useful."""
        return self._send(*self._judgment(node, grade, description)).ok

    async def areport_judgment(
        self, node: NodeLike, grade: int, *, description: str | None = None
    ) -> bool:
        """Async version of `report_judgment`."""
        return (await self._asend(*self._judgment(node, grade, description))).ok
