"""Relevan with LlamaIndex: a cited RAG query and an agent, with feedback by default.

Run it with a Relevan key and an Anthropic key:

    export RELEVAN_API_KEY=... RELEVAN_ORG=acme RELEVAN_INDEX=docs
    export ANTHROPIC_API_KEY=...
    pip install llama-index-retrievers-relevan llama-index-llms-anthropic
    python examples/rag_and_agent.py "How do I rotate an API key?"

Set RELEVAN_FEEDBACK_SOURCE=eval to mark the feedback of a test run.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from typing import Literal, cast

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.query_engine import CitationQueryEngine
from llama_index.llms.anthropic import Anthropic
from llama_index.retrievers.relevan import (
    RelevanRetriever,
    RelevanToolSpec,
    get_feedback_handler,
)

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
SOURCE = cast(Literal["production", "eval"] | None, os.environ.get("RELEVAN_FEEDBACK_SOURCE"))

AGENT_PROMPT = (
    "Answer from the knowledge base only. Search with relevan_search, then grade each "
    "search once with relevan_feedback. Cite each result you use by its url, or by its "
    "id in brackets, exactly as the search returned it."
)


def rag(question: str) -> None:
    """A query engine that cites its sources as [1], [2]."""
    retriever = RelevanRetriever(similarity_top_k=4, session_id="example-rag", source=SOURCE)
    engine = CitationQueryEngine(retriever=retriever, llm=Anthropic(model=MODEL))

    response = engine.query(question)
    print("RAG answer:\n", response, "\n")

    # The cited results are judged when the query ends, with no code here.
    # A conversion is one line, sent when the outcome happens:
    retriever.report_conversion(label="question_answered")


async def agent(question: str) -> None:
    """An agent with the search and judgment tools."""
    tools = RelevanToolSpec(session_id="example-agent", source=SOURCE).to_tool_list()
    agent = FunctionAgent(tools=tools, llm=Anthropic(model=MODEL), system_prompt=AGENT_PROMPT)

    print("Agent answer:\n", await agent.run(question), "\n")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    question = sys.argv[1] if len(sys.argv) > 1 else "How do I rotate an API key?"
    rag(question)
    asyncio.run(agent(question))
    # Judgments go out on a background thread. Wait for them before exiting.
    get_feedback_handler().flush(timeout=10)
