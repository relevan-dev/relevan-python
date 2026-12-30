# relevan

Python client for the [Relevan](https://relevan.dev) search API.

- Typed, generated from Relevan's live OpenAPI 3.1 spec (`GET /openapi`).
- Sync and async clients with the same method surface.
- Retries on rate limits, honoring the server's `Retry-After` header.
- Beta endpoints are grouped under `client.beta`.

## Install

```bash
pip install relevan
```

## Quickstart

```python
from relevan import Client

client = Client()  # reads RELEVAN_API_KEY from the environment

org = client.organizations.list()[0]
skill_doc = client.skill.get(org.slug, "products")  # read once before querying an index

results = client.search.search(org.slug, "products", query="wireless headphones")
for hit in results.results:
    print(hit.id, hit.explanation)

# Required: tell Relevan what happened to a result.
client.beta.send_feedback(
    org.slug,
    "products",
    action_name="click",
    query_id=results.search_context.query_id,
    object_id=results.results[0].id,
    position=0,
)
```

The first argument of each method is the organization. Pass its slug, such
as `"acme"`. The organization ID also works.

Feedback is a required part of each Relevan integration, on every plan. An
app that people use sends a `click`, with `object_id` and `position`, when a
user clicks a result. It sends a `conversion` when the user completes the
action that the result was for, such as a purchase or a hire. A click is a
weak signal: it can only count for a result, and Relevan stores its position,
because users click the top results more. A conversion is the strong signal,
so send both from your server.
Relevan records feedback on every plan. On the Small Business plan and above,
the learning loop trains a ranking model of the index from it, and on the
Growth plan and above that model also ranks the searches.

An agent that uses the results itself grades the whole search once per query
with a `search_judgment`, with optional per-result grades from 0 (not useful)
to 2 (very useful):

```python
client.beta.send_feedback(
    org.slug,
    "products",
    action_name="search_judgment",
    query_id=results.search_context.query_id,
    grade=1,
    results=[{"object_id": results.results[0].id, "grade": 2, "position": 0}],
    description="The user wanted over-ear headphones; most results were earbuds.",
)
```

Pass `source="eval"` on feedback from a test suite or benchmark run, so it
stays apart from real traffic.

Send feedback with the `query_id` of the search that returned the result. The
API rejects a `query_id` that is unknown, older than 7 days, or from another
index, and an `object_id` that the search did not return, with a 400, and
`send_feedback` raises `RelevanAPIError`. A `conversion` is not checked.

Before you filter a search, `client.search.filter_values(org.slug, "products")`
lists the values each filterable field holds. `client.usage.get(org.slug)` shows
where the organization stands against its plan's storage cap.

The async client mirrors this exactly:

```python
from relevan import AsyncClient

async with AsyncClient() as client:
    org = (await client.organizations.list())[0]
    results = await client.search.search(org.slug, "products", query="wireless headphones")
```

## Authentication

`Client()` and `AsyncClient()` read the API key from the `RELEVAN_API_KEY`
environment variable by default — the same variable used elsewhere for
this API — or accept it directly: `Client(api_key="relevan_...")`. The key
is never written to disk or logged, and is masked in `repr(client)`.

## Integration name

Each request sends an `X-Relevan-Integration` header, `python/<version>` by
default. Relevan records it on search and feedback events, so it can count
the traffic of each integration. A library built on this client passes its
own name and version:

```python
client = Client(integration="hermes/0.1.0")
```

The value is `<name>/<version>` in lower-case letters, digits, `.`, `_`, `-`
(and `+` in the version), at most 64 characters. The API ignores a value in
another form. It is a label, not a credential.

Each request also sends `User-Agent: relevan-python/<version>`. Pass
`Client(user_agent="my-app/1.0")` to send another value.

## Rate limits

Relevan enforces per-organization rate limits. On a `429`, the client
retries automatically using the server's `Retry-After` value
(`max_retries=2` by default, configurable via `Client(max_retries=...)`).
Each wait is at most 60 seconds. A negative, non-finite, or unparseable
`Retry-After` waits 1 second instead.
A `RelevanRateLimitError` is raised only if retries are exhausted.

After each `client.search.search(...)` call, `client.search.last_rate_limit`
holds the org's current `RateLimit-*` snapshot (`.limit`, `.remaining`,
`.reset_seconds`), so callers can self-throttle proactively if they want to.

## Beta endpoints

Endpoints under the API's `/v1-beta` path are exposed under `client.beta`
and documented as beta in their docstrings. Their contract may change before
they move to `/v1`.

`client.beta.send_feedback` is under `client.beta` only because the API path
is `/v1-beta`. The feedback endpoint is supported and in production, and every
integration must send feedback. It emits no warning.

`RelevanBetaWarning` is deprecated. No call emits it since 0.2.2, and the
next minor release removes it.

## Integrations

`integrations/` holds plugins that use this client inside other tools. Each
has its own README and its own dependencies.

- [`integrations/hermes_relevan`](integrations/hermes_relevan): a memory
  provider for Hermes Agent, with feedback on the results each reply used.
- [`integrations/llama-index-retrievers-relevan`](integrations/llama-index-retrievers-relevan):
  a LlamaIndex retriever and agent tools, published as
  `llama-index-retrievers-relevan`. It sends feedback on the results each
  answer cites by default.
- `relevan.integrations.langchain`: a LangChain `BaseRetriever` for Relevan
  search, with the feedback loop built in. Install with
  `pip install "relevan[langchain]"`. Maintained by
  [Omons Wisdom](https://github.com/OsasDTEch). See the
  [LangChain section](#langchain) below.

`examples/` holds small apps that show an integration end to end:

- [`examples/livekit-voice-agent`](examples/livekit-voice-agent): a LiveKit
  voice agent that answers questions from docs.relevan.dev, with
  `llama-index-retrievers-relevan` as its retrieval tool.

### LangChain

```bash
pip install "relevan[langchain]"
```

```python
from relevan.integrations.langchain import RelevanRetriever

retriever = RelevanRetriever(index="products", k=5)

# Use it as a plain LangChain retriever.
docs = retriever.invoke("wireless headphones")
for doc in docs:
    print(doc.metadata["title"], doc.metadata["explanation"])

# Compose with any LangChain runnable.
from langchain_core.runnables import RunnableLambda

chain = retriever | RunnableLambda(lambda docs: "\n\n".join(d.page_content for d in docs))

# Close the feedback loop.
retriever.send_click(docs[0])
retriever.send_search_judgment(docs, [2, 1, 0], source="eval")
```

Every `Document` carries Relevan's score, explanation and the ids
feedback needs: `id`, `position`, `query_id`, `session_id`, `index`, `org_id`,
`score`, `explanation`, `matched_fields`, `matched_terms`, `fields`.

## Regenerating the client

`src/relevan/_generated/` is generated from the live OpenAPI spec and is
never hand-edited:

```bash
uv run scripts/generate_client.py --url https://api.dev.relevan.dev/openapi
```

See that script's docstring for the spec normalization it applies and why.

## Development

```bash
uv sync --extra dev
uv run ruff check .
uv run mypy src
uv run pytest
```

## Releasing

Releases go to PyPI from the `Publish` workflow through trusted publishing,
so the repository stores no PyPI token.

1. Set `version` in `pyproject.toml` and add a `CHANGELOG.md` section for it.
2. Merge to `main`.
3. Tag the merge commit `v<version>` and push the tag. The workflow fails
   if the tag and `pyproject.toml` disagree.

`llama-index-retrievers-relevan` releases the same way from its own workflow
on `llama-index-retrievers-relevan-v<version>` tags; see its
[README](integrations/llama-index-retrievers-relevan/README.md#releasing).

## License

Apache-2.0
