"""Find the search results that an answer cites.

A result counts as cited when the answer holds its URL as a whole URL, with or
without the scheme, or its id as a whole token in brackets, such as `[p284]`
or `[p284, p1604]`. Only an absolute URL with a host counts, so a relative
link such as `/pricing` never does. The rules match the citation check of the
JavaScript integrations.

A `CitationQueryEngine` numbers its sources `Source 1`, `Source 2`, and asks
the model to cite them as `[1]`. In its answer a bracketed number is a source
number, never an id. Elsewhere the model sees each result's id, so a bracketed
number is an id, unless the result at that rank has another id: then `[1]`
may be a footnote for the first result, and it cites nothing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ._nodes import ResultRef

_URL_CHAR = re.compile(r"[\w\-~/%?#=&+]")
_BEFORE_URL_CHAR = re.compile(r"[\w.\-~/%?#=&+:@]")
_WORD = re.compile(r"\w")
_SCHEME = re.compile(r"^https?://", re.IGNORECASE)
_ABSOLUTE = re.compile(r"^[a-z][a-z0-9+.-]*://[^/?#\s]+", re.IGNORECASE)
_BRACKETS = re.compile(r"\[([^\[\]\n]+)\](?!\()")
_SEPARATOR = re.compile(r"[,;]")


def _continues_url(text: str, end: int) -> bool:
    if end >= len(text):
        return False
    char = text[end]
    if char == ".":
        return end + 1 < len(text) and bool(_WORD.match(text[end + 1]))
    return bool(_URL_CHAR.match(char))


def _follows_url(text: str, start: int) -> bool:
    return start > 0 and bool(_BEFORE_URL_CHAR.match(text[start - 1]))


def _mentions_whole(text: str, target: str) -> bool:
    start = text.find(target)
    while start != -1:
        end = start + len(target)
        while end < len(text) and text[end] == "/":
            end += 1
        if not _continues_url(text, end) and not _follows_url(text, start):
            return True
        start = text.find(target, start + 1)
    return False


def mentions_url(text: str, url: str) -> bool:
    """True when `text` holds `url` as a whole URL, with or without its scheme.

    Only an absolute URL with a host can be mentioned.
    """
    if not _ABSOLUTE.match(url):
        return False
    target = url.rstrip("/") or url
    bare = _SCHEME.sub("", target)
    if _mentions_whole(text, target):
        return True
    return bare != target and "." in bare.split("/", 1)[0] and _mentions_whole(text, bare)


def bracket_tokens(text: str) -> set[str]:
    """The tokens that `text` writes in brackets: `[a, b]` gives `a` and `b`.

    The text of a Markdown link, `[label](url)`, is not a citation.
    """
    tokens: set[str] = set()
    for match in _BRACKETS.finditer(text):
        tokens.update(part.strip() for part in _SEPARATOR.split(match.group(1)))
    tokens.discard("")
    return tokens


def _is_number(token: str) -> bool:
    return token.isascii() and token.isdigit()


def _source_ids(refs: list[ResultRef], number: int) -> set[str]:
    """The ids of the results that the model could call source `number`."""
    ids = {ref.object_id for ref in refs if ref.position == number - 1}
    if number <= len(refs):
        ids.add(refs[number - 1].object_id)
    return ids


def _cites_id(tokens: set[str], refs: list[ResultRef], object_id: str, numbered: bool) -> bool:
    if object_id not in tokens:
        return False
    if not _is_number(object_id):
        return True
    if numbered:
        return False
    return _source_ids(refs, int(object_id)) <= {object_id}


def cited(text: str, refs: Iterable[ResultRef], *, numbered: bool = False) -> list[ResultRef]:
    """The results among `refs` that `text` cites by URL or by `[id]`.

    `refs` are in the order the model saw them. Pass `numbered=True` when the
    model cited numbered sources, so a bracketed number is never an id.
    """
    ordered = list(refs)
    tokens = bracket_tokens(text)
    return [
        ref
        for ref in ordered
        if _cites_id(tokens, ordered, ref.object_id, numbered)
        or (ref.url is not None and mentions_url(text, ref.url))
    ]


def numbered_citations(text: str) -> set[int]:
    """The source numbers that `text` cites as `[1]` or `[1, 2]`."""
    return {int(token) for token in bracket_tokens(text) if _is_number(token)}
