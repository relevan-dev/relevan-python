# A LiveKit voice agent that answers from your docs with Relevan

A [LiveKit Agents](https://docs.livekit.io/agents/) voice agent that answers
questions about a docs site. It searches a Relevan index through one function
tool, `search_docs`, built on
[`llama-index-retrievers-relevan`](../../integrations/llama-index-retrievers-relevan).
It is modeled on LiveKit's
[`llamaindex-rag`](https://github.com/livekit/agents/tree/main/examples/voice_agents/llamaindex-rag)
example, with Relevan in place of a local vector index.

The agent searches an index of your own docs. Relevan runs the same setup
for [docs.relevan.dev](https://docs.relevan.dev), in the index
`docs-relevan-dev` of the organization `relevan-dev`.

## Setup

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), a
[LiveKit Cloud](https://cloud.livekit.io) project, and a
[Relevan](https://relevan.dev) organization.

1. Index your docs site: add its sitemap as a source of a new index
   ([guide](https://docs.relevan.dev/guides/sitemap-sources)). A sitemap
   source gives each page the `title`, `description`, and `body` fields
   that the agent reads.
2. Copy the environment file with `cp .env.example .env`, and fill it in.
   The Relevan read key comes from your own organization, and `RELEVAN_ORG`
   and `RELEVAN_INDEX` name your organization and the index of step 1. LiveKit
   Inference runs the speech-to-text, the LLM, and the text-to-speech with
   your LiveKit keys, so you need no other model key.
3. Install: `uv sync`.
4. Talk to the agent in your terminal: `uv run agent.py console`. Ask it a
   question that your docs answer.

To join a LiveKit room instead, run `uv run agent.py dev` and connect from
the [Agents Playground](https://agents-playground.livekit.io). To name your
product in the answers, change `INSTRUCTIONS` in `agent.py`.

To run the tests of `best_passage`: `uv run pytest`.

## Latency and chunking

A voice agent has about one second between the end of the user's speech and
the start of its answer. These choices keep retrieval a small part of it:

- **Retrieval, not a query engine.** LiveKit's `query_engine.py` runs a
  LlamaIndex query engine inside the tool, which makes a second LLM call
  before the voice LLM answers. Here the tool returns passages, and the voice
  LLM writes the answer in its one call.
- **Three results.** `TOP_K = 3` is enough for most docs questions. Each
  more result adds tokens to the LLM call, and the LLM's time to the first
  token grows with them.
- **Chunk at query time.** A sitemap source stores one document per page, and
  an API reference page can hold 60,000 characters. `best_passage` keeps
  the window of at most 1,200 characters (`PASSAGE_CHARS`) that holds the
  most query terms. When no line holds a query term, it keeps the start of
  the page. The tool output stays under about 4,000 characters, or
  1,000 tokens.
- **Or chunk at index time.** If you load your own documents, one document per
  section ranks better than one per page, because each result is then about
  one topic. Then you can drop `best_passage` and pass the whole body.
- **Search is fast.** On `docs-relevan-dev`, the index of docs.relevan.dev, a warm search took about 50 to
  90 ms and the first search of a session about 300 to 550 ms, which includes
  the TLS connection. `best_passage` adds under 5 ms.
- **Preemptive generation.** `AgentSession(preemptive_generation=True)`
  starts the LLM call, and with it the search, before the end of the user's
  turn is certain.
- **Feedback is off.** A spoken answer cites no URL and no result id, so the
  retriever has no cited results to judge, and the example sets
  `feedback=False`. To send feedback, add the `relevan_feedback` tool of
  `RelevanToolSpec`, at the cost of one more tool call per turn.
