"""How well a stock picture or clip fits the words it is meant to show (owner request 2026-12-14).

Each search result is scored by how many of the focus words (the scene's search phrase, or the
sentence a shot plays under) appear in what the site says about it: its description, tags or title,
and the words in its page address (Pexels clips have no description, but their address does). The
scene's whole narration only breaks ties. Words are compared after a light trim of endings, so
"sleeping" matches "sleep" and "leopards" matches "leopard".
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

#: At least half of the focus words must be found for a result to count as related.
RELATED = 0.5

STOP = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "then",
        "so",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "as",
        "into",
        "onto",
        "over",
        "under",
        "about",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "am",
        "do",
        "does",
        "did",
        "have",
        "has",
        "had",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "it's",
        "they",
        "them",
        "their",
        "there",
        "here",
        "you",
        "your",
        "yours",
        "we",
        "our",
        "us",
        "he",
        "she",
        "his",
        "her",
        "him",
        "i",
        "me",
        "my",
        "mine",
        "not",
        "no",
        "yes",
        "very",
        "more",
        "most",
        "less",
        "least",
        "much",
        "many",
        "some",
        "any",
        "all",
        "each",
        "every",
        "one",
        "two",
        "three",
        "can",
        "could",
        "will",
        "would",
        "should",
        "may",
        "might",
        "must",
        "just",
        "also",
        "than",
        "too",
        "only",
        "own",
        "same",
        "such",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "show",
        "shows",
        "showing",
        "shot",
        "shots",
        "scene",
        "image",
        "images",
        "photo",
        "photos",
        "picture",
        "pictures",
        "video",
        "videos",
        "clip",
        "clips",
        "footage",
        "stock",
        "close",
        "up",
        "closeup",
        "view",
        "background",
    ]
)


def stem(word: str) -> str:
    w = word.lower().strip("'")
    w = w[:-2] if w.endswith("'s") else w
    for end, keep in (("ies", 4), ("ing", 5), ("ed", 4), ("es", 5), ("s", 3)):
        if w.endswith(end) and len(w) > keep and not w.endswith("ss"):
            w = w[: -len(end)] + ("y" if end == "ies" else "")
            break
    return w


def words(text: str) -> list[str]:
    """The meaningful words of a text, trimmed, in order, each once."""
    out: list[str] = []
    for raw in re.findall(r"[A-Za-z][A-Za-z'-]*", text or ""):
        for part in raw.split("-"):
            if len(part) < 3 or part.lower() in STOP:
                continue
            s = stem(part)
            if s and s not in out:
                out.append(s)
    return out


def described_by(item: Mapping[str, Any]) -> set[str]:
    """What the site says the item shows: description, tags or title, and its page address."""
    slug = urlparse(str(item.get("page_url") or "")).path.replace("/", " ").replace("_", " ")
    return set(words(f"{item.get('description') or ''} {slug}"))


@dataclass(frozen=True)
class Match:
    score: float  # share of the focus words found, 0..1
    found: int
    of: int
    context: int  # words of the whole scene found (only breaks ties)

    @property
    def related(self) -> bool:
        return self.found > 0 and self.score >= RELATED

    def label(self) -> str:
        return f"matches {self.found} of {self.of} focus words"


def match(item: Mapping[str, Any], focus: list[str], context: Iterable[str] = ()) -> Match:
    seen = described_by(item)
    found = sum(1 for w in focus if w in seen)
    return Match(found / len(focus) if focus else 0.0, found, len(focus), len(seen & set(context)))


def best(
    items: Iterable[Mapping[str, Any]], focus: list[str], context: Iterable[str] = ()
) -> tuple[Mapping[str, Any], Match] | None:
    """The best-fitting item; on a tie the site's own order wins (it ranks by relevance too)."""
    ctx = list(context)
    top: tuple[Mapping[str, Any], Match] | None = None
    for item in items:
        m = match(item, focus, ctx)
        if top is None or (m.score, m.context) > (top[1].score, top[1].context):
            top = (item, m)
    return top
