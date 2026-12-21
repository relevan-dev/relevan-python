# Changelog

## 0.1.0 - 2026-12-21

- `RelevanRetriever`, a LlamaIndex retriever over Relevan search, sync and
  async. Each node carries `query_id` and `position` in its metadata.
- `RelevanToolSpec`, with the `relevan_search` and `relevan_feedback` agent
  tools.
- `RelevanFeedbackHandler`, installed by default, sends an `llm_judgment`
  for each result an answer cites when the query, chat, or agent run ends.
- `report_click`, `report_conversion` and `report_judgment`, with async
  versions.
- Every request sends `X-Relevan-Integration: llama-index/0.1.0`.
