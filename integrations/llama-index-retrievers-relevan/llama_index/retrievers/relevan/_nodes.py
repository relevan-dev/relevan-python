"""Read the Relevan fields that RelevanRetriever puts in each node's metadata."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from llama_index.core.schema import BaseNode, NodeWithScore

NodeLike = NodeWithScore | BaseNode


@dataclass(frozen=True)
class ResultRef:
    """One search result: where it came from and where it ranked."""

    org_id: str
    index: str
    object_id: str
    query_id: str
    position: int
    session_id: str | None = None
    url: str | None = None

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.org_id, self.index, self.query_id, self.object_id)


def _metadata(node: NodeLike) -> dict[str, Any]:
    inner = node.node if isinstance(node, NodeWithScore) else node
    return inner.metadata


def result_ref(node: NodeLike) -> ResultRef | None:
    """The result a node stands for, or `None` when it has no Relevan metadata."""
    md = _metadata(node)
    org_id, index, object_id = md.get("org_id"), md.get("index"), md.get("id")
    query_id, position = md.get("query_id"), md.get("position")
    if not (
        isinstance(org_id, str)
        and isinstance(index, str)
        and isinstance(object_id, str)
        and isinstance(query_id, str)
        and isinstance(position, int)
    ):
        return None
    session_id = md.get("session_id")
    url = md.get("url")
    return ResultRef(
        org_id=org_id,
        index=index,
        object_id=object_id,
        query_id=query_id,
        position=position,
        session_id=session_id if isinstance(session_id, str) and session_id else None,
        url=url if isinstance(url, str) and url else None,
    )


def require_ref(node: NodeLike) -> ResultRef:
    """Like `result_ref`, but raises for a node that RelevanRetriever did not return."""
    ref = result_ref(node)
    if ref is None:
        raise ValueError(
            "This node has no Relevan metadata (id, query_id, position, index, org_id). "
            "Pass a node that RelevanRetriever returned."
        )
    return ref
