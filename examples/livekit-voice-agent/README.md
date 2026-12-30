# A LiveKit voice agent that answers from your docs with Relevan

A [LiveKit Agents](https://docs.livekit.io/agents/) voice agent that answers
questions about a docs site. It searches a Relevan index through one function
tool, `search_docs`, built on
[`llama-index-retrievers-relevan`](../../integrations/llama-index-retrievers-relevan).
It is modeled on LiveKit's
[`llamaindex-rag`](https://github.com/livekit/agents/tree/main/examples/voice_agents/llamaindex-rag)
example, with Relevan in place of a local vector index.

The demo index is `docs-relevan-dev`: the pages of
[docs.relevan.dev](https://docs.relevan.dev), crawled from its sitemap.

## Setup

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), a
[LiveKit Cloud](https://cloud.livekit.io) project, and a Relevan read key.

1. Copy the environment file: `cp .env.example .env`.
2. Fill in `.env`. LiveKit Inference runs the speech-to-text, the LLM, and
   the text-to-speech with your LiveKit keys, so you need no other model key.
3. Install: `uv sync`.
4. Talk to the agent in your terminal: `uv run agent.py console`. Ask
   "Which key do I use in the browser?"

To join a LiveKit room instead, run `uv run agent.py dev` and connect from
the [Agents Playground](https://agents-playground.livekit.io).

### Use your own docs

Point the agent at any Relevan index whose documents have `title`,
`description`, and `body` fields, as a sitemap source makes them. To index
your docs site, add its sitemap as a source
([guide](https://docs.relevan.dev/guides/sitemap-sources)), then set
`RELEVAN_ORG` and `RELEVAN_INDEX` in `.env`. Change `INSTRUCTIONS` in
`agent.py` to name your product.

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
  most query terms. The tool output stays under about 4,000 characters, or
  1,000 tokens.
- **Or chunk at index time.** If you load your own documents, one document per
  section ranks better than one per page, because each result is then about
  one topic. Then you can drop `best_passage` and pass the whole body.
- **Search is fast.** On `docs-relevan-dev`, a warm search took about 50 to
  90 ms and the first search of a session about 300 to 550 ms, which includes
  the TLS connection. `best_passage` adds under 5 ms.
- **Preemptive generation.** `AgentSession(preemptive_generation=True)`
  starts the LLM call, and with it the search, before the end of the user's
  turn is certain.
- **Feedback is off.** A spoken answer cites no URL and no result id, so the
  retriever has no cited results to judge, and the example sets
  `feedback=False`. To send feedback, add the `relevan_feedback` tool of
  `RelevanToolSpec`, at the cost of one more tool call per turn.
