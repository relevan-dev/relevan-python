"""Send feedback to Relevan by default, from LlamaIndex's instrumentation.

`RelevanFeedbackHandler` follows each run on LlamaIndex's dispatcher: a query,
a chat, an agent run, or any other top-level span. It keeps the Relevan
results that the run retrieved and the text that the run's LLM calls wrote.
When the run ends, it sends an `llm_judgment` with grade 2 for each result
that the text cites: by URL, by `[id]`, or by source number for a
`CitationQueryEngine`. In the answer of a `CitationQueryEngine`, `[1]` is the
first source, never the result whose id is `1`. A run that fails sends
nothing, and a result that is retrieved but not cited gets no judgment.

The requests go out on a background thread, so a query does not wait for
them. Call `flush()` before a short-lived process, such as a serverless
function, returns.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Any, Protocol

from llama_index.core.instrumentation import get_dispatcher
from llama_index.core.instrumentation.dispatcher import Dispatcher
from llama_index.core.instrumentation.event_handlers import BaseEventHandler
from llama_index.core.instrumentation.events import BaseEvent
from llama_index.core.instrumentation.events.llm import LLMChatEndEvent, LLMCompletionEndEvent
from llama_index.core.instrumentation.events.retrieval import RetrievalEndEvent
from llama_index.core.instrumentation.events.synthesis import SynthesizeEndEvent
from llama_index.core.instrumentation.span import SimpleSpan
from llama_index.core.instrumentation.span_handlers import BaseSpanHandler
from llama_index.core.schema import NodeWithScore
from pydantic import PrivateAttr

from ._citations import cited, numbered_citations
from ._nodes import ResultRef, result_ref

CITED_GRADE = 2
MAX_RUNS = 1000
MAX_TRACKED_SEARCHES = 1000


class FeedbackSender(Protocol):
    """What the handler needs from a retriever to send a judgment."""

    def _send_judgment(self, ref: ResultRef) -> Any: ...


@dataclass
class _Run:
    results: dict[tuple[str, str, str, str], ResultRef] = field(default_factory=dict)
    texts: list[str] = field(default_factory=list)
    numbered: dict[tuple[str, str, str, str], ResultRef] = field(default_factory=dict)
    numbered_sources: bool = False
    spans: set[str] = field(default_factory=set)


class _SpanTracker(BaseSpanHandler[SimpleSpan]):
    _owner: RelevanFeedbackHandler = PrivateAttr()

    def __init__(self, owner: RelevanFeedbackHandler) -> None:
        super().__init__(open_spans={}, completed_spans=[], dropped_spans=[], current_span_ids={})
        self._owner = owner

    @classmethod
    def class_name(cls) -> str:
        return "RelevanFeedbackSpanTracker"

    def new_span(
        self,
        id_: str,
        bound_args: Any,
        instance: Any | None = None,
        parent_span_id: str | None = None,
        tags: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> SimpleSpan | None:
        self._owner._span_enter(id_, parent_span_id)
        return SimpleSpan(id_=id_, parent_id=parent_span_id)

    def prepare_to_exit_span(
        self,
        id_: str,
        bound_args: Any,
        instance: Any | None = None,
        result: Any | None = None,
        **kwargs: Any,
    ) -> SimpleSpan | None:
        self._owner._span_exit(id_, succeeded=True)
        return self.open_spans.get(id_)

    def prepare_to_drop_span(
        self,
        id_: str,
        bound_args: Any,
        instance: Any | None = None,
        err: BaseException | None = None,
        **kwargs: Any,
    ) -> SimpleSpan | None:
        self._owner._span_exit(id_, succeeded=False)
        return self.open_spans.get(id_)


class _EventCollector(BaseEventHandler):
    _owner: RelevanFeedbackHandler = PrivateAttr()

    def __init__(self, owner: RelevanFeedbackHandler) -> None:
        super().__init__()
        self._owner = owner

    @classmethod
    def class_name(cls) -> str:
        return "RelevanFeedbackEventCollector"

    def handle(self, event: BaseEvent, **kwargs: Any) -> None:
        self._owner._event(event)


def _response_text(response: Any) -> str:
    text = getattr(response, "response", None)
    return text if isinstance(text, str) else ""


class RelevanFeedbackHandler:
    """Send an `llm_judgment` for each Relevan result that a run's answer cites.

    A `RelevanRetriever` installs the shared handler from
    `get_feedback_handler()` on LlamaIndex's root dispatcher when it is
    created, so no code is needed. Build your own only to install it on
    another dispatcher, or to keep it apart in tests.

    Example:
        >>> handler = get_feedback_handler()
        >>> response = query_engine.query("turquoise velvet chair")
        >>> handler.flush()  # before a serverless function returns
    """

    def __init__(self, *, max_workers: int = 2) -> None:
        self._lock = threading.Lock()
        self._root_of: dict[str, str] = {}
        self._runs: OrderedDict[str, _Run] = OrderedDict()
        self._senders: OrderedDict[str, FeedbackSender] = OrderedDict()
        self._max_workers = max_workers
        self._executor: ThreadPoolExecutor | None = None
        self._pending: set[Future[Any]] = set()
        self._span_tracker = _SpanTracker(self)
        self._event_collector = _EventCollector(self)
        self._dispatchers: list[Dispatcher] = []

    # ---------- setup ----------

    def install(self, dispatcher: Dispatcher | None = None) -> RelevanFeedbackHandler:
        """Listen on `dispatcher`, by default LlamaIndex's root dispatcher. Idempotent."""
        target = dispatcher or get_dispatcher()
        with self._lock:
            if any(d is target for d in self._dispatchers):
                return self
            self._dispatchers.append(target)
        target.add_span_handler(self._span_tracker)
        target.add_event_handler(self._event_collector)
        return self

    def uninstall(self) -> None:
        """Stop listening on every dispatcher this handler was installed on."""
        with self._lock:
            dispatchers, self._dispatchers = self._dispatchers, []
        for dispatcher in dispatchers:
            dispatcher.span_handlers = [
                h for h in dispatcher.span_handlers if h is not self._span_tracker
            ]
            dispatcher.event_handlers = [
                h for h in dispatcher.event_handlers if h is not self._event_collector
            ]

    def track(self, query_id: str, sender: FeedbackSender) -> None:
        """Judge the results of the search `query_id` when a run cites them.

        `RelevanRetriever` calls this for each search while its `feedback`
        option is on. `sender` sends the judgments.
        """
        with self._lock:
            self._senders[query_id] = sender
            self._senders.move_to_end(query_id)
            while len(self._senders) > MAX_TRACKED_SEARCHES:
                self._senders.popitem(last=False)

    def flush(self, timeout: float | None = None) -> bool:
        """Wait until every judgment sent so far has finished.

        Returns:
            `True` when all finished within `timeout` seconds.
        """
        with self._lock:
            pending = set(self._pending)
        if not pending:
            return True
        _, not_done = wait(pending, timeout=timeout)
        return not not_done

    def report_cited(self, response: Any, nodes: Sequence[Any] | None = None) -> int:
        """Judge the cited results of a response that ended outside its run.

        A streaming query or chat engine returns before the answer is
        written, so its run ends before the handler sees the text. Call this
        once the stream is consumed. `response` is a finished response, such
        as `streaming_response.get_response()`, or the answer text with the
        response's `source_nodes`.

        Returns:
            How many judgments were sent.
        """
        if isinstance(response, str):
            text = response
        else:
            text = _response_text(response) or str(getattr(response, "response_txt", "") or "")
        run = _Run(texts=[text] if text else [])
        if nodes is None:
            nodes = getattr(response, "source_nodes", None) or []
        with self._lock:
            self._collect_sources(run, text, nodes)
        return self._judge(run)

    # ---------- spans ----------

    def _span_enter(self, span_id: str, parent_id: str | None) -> None:
        with self._lock:
            root = self._root_of.get(parent_id) if parent_id else None
            if root is None or root not in self._runs:
                root = span_id
                self._runs[span_id] = _Run()
                while len(self._runs) > MAX_RUNS:
                    _, evicted = self._runs.popitem(last=False)
                    self._forget(evicted)
            self._root_of[span_id] = root
            self._runs[root].spans.add(span_id)

    def _span_exit(self, span_id: str, *, succeeded: bool) -> None:
        # A span inside a run stays mapped to its root until the root ends:
        # a streaming LLM call sends its end event after its own span exits.
        with self._lock:
            if self._root_of.get(span_id) != span_id:
                return
            run = self._runs.pop(span_id, None)
            if run is None:
                self._root_of.pop(span_id, None)
                return
            self._forget(run)
        if succeeded:
            self._judge(run)

    def _forget(self, run: _Run) -> None:
        for span_id in run.spans:
            self._root_of.pop(span_id, None)

    # ---------- events ----------

    def _run_for(self, span_id: str | None) -> _Run | None:
        if not span_id:
            return None
        root = self._root_of.get(span_id)
        return self._runs.get(root) if root else None

    def _tracked(self, node: Any) -> ResultRef | None:
        ref = result_ref(node)
        return ref if ref is not None and ref.query_id in self._senders else None

    def _event(self, event: BaseEvent) -> None:
        with self._lock:
            run = self._run_for(event.span_id)
            if run is None:
                return
            if isinstance(event, RetrievalEndEvent):
                for node in event.nodes:
                    ref = self._tracked(node)
                    if ref is not None:
                        run.results[ref.key] = ref
            elif isinstance(event, SynthesizeEndEvent):
                self._collect_synthesis(run, event.response)
            elif isinstance(event, LLMChatEndEvent):
                if event.response is not None and event.response.message.content:
                    run.texts.append(event.response.message.content)
            elif isinstance(event, LLMCompletionEndEvent) and event.response.text:
                run.texts.append(event.response.text)

    def _collect_synthesis(self, run: _Run, response: Any) -> None:
        text = _response_text(response)
        if not text:
            return
        run.texts.append(text)
        self._collect_sources(run, text, getattr(response, "source_nodes", None) or [])

    def _collect_sources(self, run: _Run, text: str, nodes: Sequence[Any]) -> None:
        """Keep the results of an answer's source nodes, and the sources it cites by number.

        A `CitationQueryEngine` starts the text of its n-th source node with
        `Source n:`, and the model cites that node as `[n]`.
        """
        numbers = numbered_citations(text)
        for number, node in enumerate(nodes, start=1):
            ref = self._tracked(node)
            if ref is None:
                continue
            run.results[ref.key] = ref
            inner = node.node if isinstance(node, NodeWithScore) else node
            if inner.get_content().startswith(f"Source {number}:"):
                run.numbered_sources = True
                if number in numbers:
                    run.numbered[ref.key] = ref

    # ---------- sending ----------

    def _judge(self, run: _Run) -> int:
        if not run.texts or not run.results:
            return 0
        chosen = dict(run.numbered)
        # A result that several searches returned counts once, for the last of
        # them, as in the JavaScript integrations.
        latest: dict[tuple[str, str, str], ResultRef] = {}
        text = "\n".join(run.texts)
        for ref in cited(text, run.results.values(), numbered=run.numbered_sources):
            latest.pop((ref.org_id, ref.index, ref.object_id), None)
            latest[(ref.org_id, ref.index, ref.object_id)] = ref
        for ref in latest.values():
            if not any(c.object_id == ref.object_id for c in chosen.values()):
                chosen[ref.key] = ref
        sent = 0
        for ref in chosen.values():
            with self._lock:
                sender = self._senders.get(ref.query_id)
            if sender is not None:
                self._submit(sender, ref)
                sent += 1
        return sent

    def _submit(self, sender: FeedbackSender, ref: ResultRef) -> None:
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=self._max_workers, thread_name_prefix="relevan-feedback"
                )
            future = self._executor.submit(sender._send_judgment, ref)
            self._pending.add(future)
        future.add_done_callback(self._done)

    def _done(self, future: Future[Any]) -> None:
        with self._lock:
            self._pending.discard(future)


_default_handler: RelevanFeedbackHandler | None = None
_default_lock = threading.Lock()


def get_feedback_handler() -> RelevanFeedbackHandler:
    """The shared handler, installed on LlamaIndex's root dispatcher on first use."""
    global _default_handler
    with _default_lock:
        if _default_handler is None:
            _default_handler = RelevanFeedbackHandler().install()
        return _default_handler
