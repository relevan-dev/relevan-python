"""Find the search results that an answer cites.

A result counts as cited when the answer holds its URL as a whole URL, with or
without the scheme, or its id in brackets, such as `[p284]`. The rules match
the citation check of the JavaScript integrations.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ._nodes import ResultRef

_URL_CHAR = re.compile(r"[\w\-~/%?#=&+]")
_HOST_CHAR = re.compile(r"[\w.-]")
_WORD = re.compile(r"\w")
_SCHEME = re.compile(r"^https?://", re.IGNORECASE)
_NUMBERED = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def _continues_url(text: str, end: int) -> bool:
    if end >= len(text):
        return False
    char = text[end]
    if char == ".":
        return end + 1 < len(text) and bool(_WORD.match(text[end + 1]))
    return bool(_URL_CHAR.match(char))


def _follows_url(text: str, start: int) -> bool:
    return start > 0 and bool(_HOST_CHAR.match(text[start - 1]))


def _mentions_whole(text: str, target: str, check_start: bool) -> bool:
    start = text.find(target)
    while start != -1:
        end = start + len(target)
        while end < len(text) and text[end] == "/":
            end += 1
        if not _continues_url(text, end) and not (check_start and _follows_url(text, start)):
            return True
        start = text.find(target, start + 1)
    return False


def mentions_url(text: str, url: str) -> bool:
    """True when `text` holds `url` as a whole URL, with or without its scheme."""
    target = url.rstrip("/") or url
    bare = _SCHEME.sub("", target)
    if _mentions_whole(text, target, check_start=False):
        return True
    return bare != target and "." in bare and _mentions_whole(text, bare, check_start=True)


def cited(text: str, refs: Iterable[ResultRef]) -> list[ResultRef]:
    """The results among `refs` that `text` cites by URL or by `[id]`."""
    return [
        ref
        for ref in refs
        if f"[{ref.object_id}]" in text or (ref.url is not None and mentions_url(text, ref.url))
    ]


def numbered_citations(text: str) -> set[int]:
    """The source numbers that `text` cites as `[1]` or `[1, 2]`."""
    numbers: set[int] = set()
    for match in _NUMBERED.finditer(text):
        numbers.update(int(part) for part in match.group(1).split(","))
    return numbers
