"""A LiveKit voice agent that answers questions from a docs site with Relevan search.

The model calls one function tool, `search_docs`, which runs a Relevan search
through `RelevanRetriever` and returns the best passage of each hit. Run it:

    uv run agent.py console   # talk to it in the terminal
    uv run agent.py dev       # join a LiveKit room
"""

from __future__ import annotations

import logging
import re

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    cli,
    function_tool,
    inference,
)
from llama_index.retrievers.relevan import RelevanRetriever

load_dotenv()
logger = logging.getLogger("relevan-voice-agent")

TOP_K = 3
"""Results per search. Three passages answer most docs questions in few tokens."""

PASSAGE_CHARS = 1200
"""The most text the LLM sees from one result. A crawled page can be 60k characters."""

INSTRUCTIONS = (
    "You are a voice assistant for the Relevan documentation. Answer only from what "
    "search_docs returns, and call it for every question about Relevan. Speak in one to "
    "three short sentences, with no lists, no markdown, no URLs, and no code. Name the "
    "page you used, such as 'the Site Search guide'. If the results do not answer the "
    "question, say so and suggest a page to read."
)


def best_passage(text: str, query: str, limit: int = PASSAGE_CHARS) -> str:
    """Return the window of `text`, at most `limit` characters, that holds the most query terms.

    When no line holds a query term, return the start of the text. Among windows
    with the same score, the earliest wins.
    """
    if len(text) <= limit:
        return text
    terms = {t for t in re.findall(r"\w+", query.lower()) if len(t) > 2}
    lines = [line[: limit - 1] for line in text.splitlines() if line.strip()]
    scores = [sum(term in line.lower() for term in terms) for line in lines]
    best_score, best_start = 0, 0
    start, size, score = 0, 0, 0
    for end, line in enumerate(lines):
        size += len(line) + 1
        score += scores[end]
        while size > limit:
            size -= len(lines[start]) + 1
            score -= scores[start]
            start += 1
        if score > best_score:
            best_score, best_start = score, start
    window: list[str] = []
    size = 0
    for line in lines[best_start:]:
        size += len(line) + 1
        if size > limit:
            break
        window.append(line)
    return "\n".join(window)


class DocsAgent(Agent):
    def __init__(self, retriever: RelevanRetriever) -> None:
        super().__init__(
            instructions=INSTRUCTIONS,
            stt=inference.STT("deepgram/nova-3"),
            llm=inference.LLM("openai/gpt-4.1-mini"),
            tts=inference.TTS("cartesia/sonic-3"),
        )
        self.retriever = retriever

    @function_tool
    async def search_docs(self, context: RunContext, query: str) -> str:
        """Search the documentation.

        Args:
            query: A short search query in the words of the docs, such as "api keys".
        """
        nodes = await self.retriever.aretrieve(query)
        if not nodes:
            return "No results."
        results = []
        for n in nodes:
            fields = n.node.metadata.get("fields", {})
            parts = [
                f"Page: {fields['title']}" if fields.get("title") else "",
                str(fields.get("description") or ""),
                best_passage(str(fields.get("body") or ""), query),
            ]
            results.append("\n".join(part for part in parts if part))
        logger.info("search_docs %r -> %s", query, [n.node.metadata.get("url") for n in nodes])
        return "\n\n---\n\n".join(r for r in results if r) or "No results."


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    retriever = RelevanRetriever(
        similarity_top_k=TOP_K,
        session_id=ctx.room.name,
        # A spoken answer cites no URL or id, so there is nothing to judge as cited.
        feedback=False,
    )
    ctx.add_shutdown_callback(retriever.aclose)

    session: AgentSession = AgentSession(preemptive_generation=True)
    await session.start(agent=DocsAgent(retriever), room=ctx.room)
    await session.say("Hi! Ask me anything about Relevan.", allow_interruptions=False)


if __name__ == "__main__":
    cli.run_app(server)
