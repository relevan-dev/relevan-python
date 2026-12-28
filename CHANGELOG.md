# Changelog

All notable changes to this project are documented in this file.

## Unreleased

- A retry after a `429` waits at most 60 seconds. A `Retry-After` of `inf`,
  `nan`, or a negative number waits the default 1 second instead. Before, a
  `Retry-After` such as `1e12` made the request sleep for that long.

## 0.2.2 - 2026-12-21

- `relevan.integrations.langchain` is a LangChain retriever,
  `RelevanRetriever`, sync and async, with `send_click`, `send_judgment`,
  `send_search_judgment`, and `send_conversion` built in. Install it with
  `pip install "relevan[langchain]"`. Each request sends
  `X-Relevan-Integration: langchain/0.1.0`.
- `client.beta.send_feedback`, sync and async, no longer emits
  `RelevanBetaWarning`. Feedback is a required part of each integration, and
  the warning on every call read as "optional". The feedback endpoint is
  supported and in production.
- `RelevanBetaWarning` is deprecated. No call emits it. It stays importable
  for this release, so code that filters it keeps working, and the next minor
  release removes it.
- The `org_id` argument of each method takes the organization slug, such as
  `"acme"`. The organization ID also works. The docstrings, the README,
  `llms.txt`, and the Hermes integration now use `org.slug` from
  `client.organizations.list()`.

## 0.2.1 - 2026-11-29

- Each request sends `User-Agent: relevan-python/<version>` instead of the
  httpx default. Pass `Client(user_agent="...")` or the same argument to
  `AsyncClient` to send another value.

## 0.2.0 - 2026-11-19

- Each request sends `X-Relevan-Integration: python/<version>`, so Relevan can
  count the search and feedback traffic of this client. Pass
  `Client(integration="<name>/<version>")` or the same argument to
  `AsyncClient` to send the name of the library built on it instead.
- Every 4xx or 5xx response raises a typed error (`RelevanAuthError`,
  `RelevanRateLimitError`, or `RelevanAPIError`), also when the body has no
  `message`, is not JSON, or has a status the spec does not document. Before,
  such a body raised `KeyError('message')`, a JSON decode error, or
  `UnexpectedStatus`. Without a `message`, the error message is
  `"<METHOD> <path> failed (<status>)"`.
- `integrations/hermes_relevan` is a memory provider for Hermes Agent. It
  searches a Relevan index before each turn, and sends an `llm_judgment`
  event for each recalled result the reply used. It has `personal-notes`
  (Obsidian, Paperless-ngx) and `product-catalog` presets. It is a Hermes
  plugin with its own `pyproject.toml`, not part of the `relevan` package,
  and it needs relevan 0.2.0 or later.

## 0.1.0 - 2026-11-18

First release on PyPI.

- Sync and async clients for organizations, indexes, documents, mappings,
  search, skill docs, and usage, generated from the API's OpenAPI 3.1 spec.
- `client.search.filter_values` lists the values of an index's filterable
  fields. Search accepts `gte`/`lte` range filters, `partition`, and `routing`.
- `client.indexes.get` returns document counts and `ready_to_search`.
  `client.indexes.create` returns the console and skill URLs of the new index.
- Beta feedback under `client.beta.send_feedback`: `click`, `conversion`,
  `llm_judgment`, and `search_judgment`, with `grade`, per-result
  `results`, `description`, and `source`. `action_name` accepts a plain
  string.
- Automatic retry on `429` responses, honoring `Retry-After`.
