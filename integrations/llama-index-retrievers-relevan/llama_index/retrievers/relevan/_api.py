"""The feedback route of the Relevan API, and the values every request sends.

Search goes through the `relevan` client's own methods. Feedback goes through
the same client's HTTP session, so it sends the same key, integration label,
and retries, but its path comes from `FEEDBACK_API_VERSION`. When the route
moves from `/v1-beta` to `/v1`, that constant is the only change.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

__version__ = "0.1.0"

INTEGRATION = f"llama-index/{__version__}"
"""The `X-Relevan-Integration` label that every request of this package sends."""

FEEDBACK_API_VERSION = "v1-beta"
"""The API version of the feedback route."""

logger = logging.getLogger("llama_index.retrievers.relevan")


@dataclass(frozen=True)
class FeedbackResult:
    """What the API answered to one feedback request.

    `ok` is true for a 2xx answer. `status` is the HTTP status, or `None`
    when no answer came back. `message` explains a failure.
    """

    ok: bool
    status: int | None = None
    message: str = ""


def feedback_path(org_id: str, index: str) -> str:
    """The path of the feedback route for one index."""
    org = quote(org_id, safe="")
    name = quote(index, safe="")
    return f"/{FEEDBACK_API_VERSION}/{org}/indexes/{name}/feedback"


def feedback_body(
    action_name: str,
    *,
    query_id: str | None = None,
    object_id: str | None = None,
    position: int | None = None,
    grade: int | None = None,
    label: str | None = None,
    session_id: str | None = None,
    customer_id: str | None = None,
    source: str | None = None,
    description: str | None = None,
    results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The JSON body of a feedback request, without the fields that are `None`."""
    body: dict[str, Any] = {
        "actionName": action_name,
        "queryId": query_id,
        "objectId": object_id,
        "position": position,
        "grade": grade,
        "label": label,
        "sessionId": session_id,
        "customerId": customer_id,
        "source": source,
        "description": description,
        "results": results,
    }
    return {key: value for key, value in body.items() if value is not None}


def _generated(client: Any) -> Any:
    generated = getattr(client, "_generated", None)
    if generated is None:
        raise TypeError(
            f"Expected a relevan.Client or relevan.AsyncClient, got {type(client).__name__}"
        )
    return generated


def _failure(exc: Exception) -> FeedbackResult:
    status = getattr(exc, "status_code", None)
    logger.warning("Relevan feedback failed: %s", exc)
    return FeedbackResult(ok=False, status=status, message=str(exc))


def post_feedback(client: Any, org_id: str, index: str, body: dict[str, Any]) -> FeedbackResult:
    """Send one feedback event with a `relevan.Client`. Never raises."""
    try:
        http = _generated(client).get_httpx_client()
        response = http.post(feedback_path(org_id, index), json=body)
        return FeedbackResult(ok=True, status=response.status_code)
    except Exception as exc:
        return _failure(exc)


async def apost_feedback(
    client: Any, org_id: str, index: str, body: dict[str, Any]
) -> FeedbackResult:
    """Send one feedback event with a `relevan.AsyncClient`. Never raises."""
    try:
        http = _generated(client).get_async_httpx_client()
        response = await http.post(feedback_path(org_id, index), json=body)
        return FeedbackResult(ok=True, status=response.status_code)
    except Exception as exc:
        return _failure(exc)
