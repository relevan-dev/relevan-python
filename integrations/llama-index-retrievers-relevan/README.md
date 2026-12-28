# LlamaIndex integration for Relevan

`llama-index-retrievers-relevan` connects [Relevan](https://relevan.dev) search
to [LlamaIndex](https://www.llamaindex.ai). It gives you:

- `RelevanRetriever`: a LlamaIndex retriever for query engines, chat engines,
  and any code that takes a `BaseRetriever`.
- `RelevanToolSpec`: two agent tools, `relevan_search` and `relevan_feedback`.
- Feedback on by default. When an answer cites a Relevan result, Relevan
  hears about it, with no code in your app.

Relevan ranks better as it learns which results help. This package sends
that signal for you. Relevan maintains it in
[relevan-dev/relevan-python](https://github.com/relevan-dev/relevan-python).
It is built on the [`relevan`](https://pypi.org/project/relevan/) client.

## Install

```bash
pip install llama-index-retrievers-relevan
```

It needs Python 3.11 or later and `llama-index-core` 0.14. Set three
environment variables, or pass the same values as arguments:

```bash
export RELEVAN_API_KEY=...      # a read or write key, never a publishable key
export RELEVAN_ORG=acme         # your organization slug
export RELEVAN_INDEX=docs       # the index to search
```

## Quickstart: a RAG query

```python
from llama_index.core.query_engine import CitationQueryEngine
from llama_index.retrievers.relevan import RelevanRetriever

retriever = RelevanRetriever(similarity_top_k=4)
engine = CitationQueryEngine(retriever=retriever, llm=llm)

response = engine.query("How do I rotate an API key?")
print(response)
```

The answer cites its sources as `[1]`, `[2]`. When the query ends, the
package sends an `llm_judgment` to Relevan for each cited result. You wrote
no feedback code.

Then report the outcome, in one line, when it happens:

```python
retriever.report_conversion(response.source_nodes[0], label="question_answered")
```

## Quickstart: an agent

```python
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.retrievers.relevan import RelevanToolSpec

tools = RelevanToolSpec(session_id=conversation_id).to_tool_list()
agent = FunctionAgent(
    tools=tools,
    llm=llm,
    system_prompt=(
        "Search with relevan_search, then grade each search once with relevan_feedback. "
        "Cite each result you use by its url, or by its id in brackets."
    ),
)
answer = await agent.run("How do I rotate an API key?")
```

The model grades each search with `relevan_feedback`. When the run ends,
the package sends an `llm_judgment` for each result the answer cites.

[`examples/rag_and_agent.py`](examples/rag_and_agent.py) runs both against
a real index with Claude.

## How feedback works

| What happens | Who sends it | Event |
| --- | --- | --- |
| The answer cites a result | The feedback handler, when the run ends | `llm_judgment`, grade 2 |
| The model grades a search | The `relevan_feedback` tool | `search_judgment`, once per search |
| A person opens a result | `retriever.report_click(node)` | `click` |
| The outcome happens: a signup, a purchase, a solved question | `retriever.report_conversion(node, label=...)` | `conversion` |

- **The handler.** Each `RelevanRetriever` installs one shared
  `RelevanFeedbackHandler` on LlamaIndex's instrumentation dispatcher. The
  handler follows each top-level run: a query, a chat, or an agent run. It
  keeps the Relevan results the run retrieved and the text its LLM calls
  wrote. When the run ends, it judges the results that the text cites.
- **What counts as cited.** The answer holds the result's URL, with or
  without `https://`, or its id as a whole token in brackets, such as
  `[p284]` or `[p284, p1604]`. Only an absolute URL with a host counts: a
  relative link such as `/pricing` never does. Each node shows the model its
  `id`, `title` and `url`, so the model can cite them. A result the answer
  does not cite gets no judgment. A result that several searches returned
  counts once, for the last search.
- **Numbered sources.** A `CitationQueryEngine` numbers its sources, and
  `[2]` in its answer is the second source, never the result whose id is
  `2`. Elsewhere, `[2]` is the id `2`, unless the second result has another
  id: then `[2]` may be a footnote, and it cites nothing.
- **Tell the model to cite.** An answer that paraphrases without citing
  sends no `llm_judgment`. Use a `CitationQueryEngine`, or ask for citations
  in the prompt.
- **A run that fails sends nothing.** A retrieval on its own, outside a
  query or a run, sends nothing either.
- **Background sending.** Judgments go out on a background thread, so a
  query does not wait for them. In a short-lived process, such as a
  serverless function, call `get_feedback_handler().flush()` before it
  returns.
- **Streaming.** A streaming query or chat engine returns before the answer
  is written, so its run ends early. Once the stream is done, call
  `get_feedback_handler().report_cited(text, response.source_nodes)`. An
  agent run that streams events needs nothing: its run ends after the answer.
- **Turn it off** with `RelevanRetriever(feedback=False)`. The `report_*`
  methods still work.

### Clicks are for people

`report_click` means a real person opened the result. Never send it for an
agent's choice: the handler sends that as an `llm_judgment`. Relevan weighs a
person's click above an agent's judgment.

In a web app, the page sends the ids back to a click route:

```python
retriever.report_click(
    object_id=body["objectId"], query_id=body["queryId"], position=body["position"]
)
```

### Conversions

A conversion is the result you want: a signup, a purchase, a solved ticket.
Pass the node it is about, or tie it to the conversation:

```python
retriever.report_conversion(node, label="purchase")
retriever.report_conversion(label="signup", session_id=conversation_id)
```

Every `report_*` method has an async twin (`areport_click`, and so on). Each
returns `True` when Relevan accepted the event. A failed request logs a
warning on the `llama_index.retrievers.relevan` logger and returns `False`.
It never raises.

## The retriever

```python
RelevanRetriever(
    index="docs",  # default: RELEVAN_INDEX
    org="acme",  # default: RELEVAN_ORG, else the key's organization
    api_key="...",  # default: RELEVAN_API_KEY
    base_url=None,  # default: RELEVAN_API_URL, else production
    similarity_top_k=4,  # 1 to 100
    filters=[{"field": "lang", "value": "en"}],
    partition=None,  # the one partition to search
    session_id=None,  # the conversation id
    customer_id=None,  # a stable id of the end user
    content_fields=None,  # the fields in each node's text
    url_field="url",  # the field that holds each result's link
    source=None,  # "eval" for test runs
    feedback=True,
)
```

Filters take three shapes: `{"field", "value"}` for an exact match,
`{"field", "values"}` for any of several values, and `{"field", "gte", "lte"}`
for a range. They apply to every search, and the model cannot change them.
Use them, or `partition`, to keep each tenant to its own documents.

Each node's text is the document's fields as `name: value` lines, title
first. Its metadata holds:

| Key | Value |
| --- | --- |
| `id` | The document id |
| `query_id` | The id of the search. Pass it back exactly as you got it. |
| `position` | The rank of the result in the search, from 0 |
| `session_id` | The session of the search |
| `index`, `org_id` | Where the result came from |
| `score`, `explanation`, `matched_fields`, `matched_terms` | Why it ranked there |
| `title`, `url` | When the document has them |
| `fields` | The whole document |

The `query_id` is an opaque string of up to a few hundred characters. Do not
parse it, and do not assume it is a UUID.

## Every request is labelled

Each request sends `X-Relevan-Integration: llama-index/<version>`. Relevan
uses it to count the traffic of this integration. It is a label, not a
credential.

## Development

```bash
cd integrations/llama-index-retrievers-relevan
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy llama_index tests
uv run pytest
```

`uv sync` installs the `relevan` client from this repository. The tests use a
fake API on [respx](https://lundberg.github.io/respx/) and scripted LLMs. They
run real LlamaIndex query engines and agents, so they need no keys.

The feedback route is `/v1-beta`. `FEEDBACK_API_VERSION` in
[`_api.py`](llama_index/retrievers/relevan/_api.py) holds it, and is the one
change when the route moves to `/v1`.

## Releasing

Releases go to PyPI from the `Publish llama-index-retrievers-relevan` workflow
([`publish-llama-index.yml`](../../.github/workflows/publish-llama-index.yml))
through trusted publishing, so the repository stores no PyPI token.

1. Set `version` in `pyproject.toml` and add a `CHANGELOG.md` section for it.
2. Merge to `main`.
3. Tag the merge commit `llama-index-retrievers-relevan-v<version>` and push
   the tag. The workflow fails if the tag and `pyproject.toml` disagree.

## License

Apache-2.0
