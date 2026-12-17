"""The papers live inside the football world: a sentence that steps out of it (17 Dec 2026, the user: "a lot of writers
are breaking the fourth wall, which is the biggest no-no").

A writer may not talk about where the facts come from (records, an archive, data, a notebook, the brief), about checking
them (verified, confirmed by the records, no evidence), or about the game itself (Football Manager, the save, the match
engine, IDs). Football's own words stay free: a club record, an unbeaten record, a record signing, the evidence of a
player's form. ``breaks`` finds the sentences; the writer gets one rewrite, then a piece that still breaks is spiked.
"""

import re
import threading
from collections import Counter

from app.services.story_writer import StoryError


class Spiked(StoryError):
    """The story is dropped: the writer could not file it inside the football world, or said it cannot stand."""

_PATTERNS = (
    # the game's hidden ratings: "its best eleven rates 169 out of 200" (22 Nov and 17 Dec 2026)
    r"\b\d{2,3}(?:\.\d)? (?:out )?of 200\b",
    # where the facts come from
    r"\b(?:the|our|this) (?:archive|database|data(?:set)?|notebook)\b",
    r"\b(?:available|supplied|desk) (?:records?|data|information|schedules?|figures)\b",
    r"\b(?:available|supplied) evidence\b",
    r"\brecords? (?:available|supplied)\b",
    r"\b(?:the|our|these) records? (?:does not|do not|did not|doesn't|don't|cannot|can't) (?:establish|confirm|show|list|give|"
    r"say|cover|support|prove|record|include|tell|reveal|explain|capture)\b",
    r"\b(?:the|our|these) records? (?:establish|confirm|list|cover|show)s?\b(?! (?:his|her|their|a|an) (?:best|worst|run|start))",
    r"\b(?:in|from|on|of) (?:the|my|our|this) (?:notebook|data|database|archive)\b",
    r"\bdatabase\b",
    # checking
    r"\bun(?:verified|verifiable)\b",
    r"\b(?:cannot|can't|could not|couldn't) (?:be )?(?:verif\w+|establish\w*)\b",
    r"\bverif(?:y|ied|ication) (?:the|this|that|his|her|their|it)\b",
    r"\bnot (?:been )?(?:verified|established)\b",
    r"\bis not recorded\b",
    r"\b(?:does|do|did) not (?:establish|confirm) (?:that|whether|a|an|the)\b",
    r"\b(?:no|without) (?:a )?(?:confirmed|verified) (?:fixture|meeting|tie|match|game|total|figure)\b",
    # the game itself
    r"\bFootball Manager\b",
    r"\bFM ?2\d\b",
    r"\bmatch engine\b",
    r"\b(?:the save (?:file|game)|in the save|the save's)\b",
    r"\bin-game\b",
    r"\b(?:unique|player|fixture|person|club) ID\b",
    r"\b(?:as an AI|language model)\b",
)
PATTERN = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.I)
_SENTENCES = re.compile(r"(?<=[.!?])[\"”’]?\s+|\n+")

FIX = ("This steps outside the football world. Never mention records, an archive, data, a notebook, the brief, checking or "
       "verifying, or the game. Rewrite it as a journalist inside the story, or cut it. If the story cannot stand without it, "
       "return {\"spike\": \"one line why\"} instead.")

_lock = threading.Lock()
counts: Counter = Counter()  # this cycle's rewrites and spikes (reset by editions._write_all)


def breaks(text: str) -> list[str]:
    """The sentences of ``text`` that step out of the football world, each once, in order."""
    found = []
    for sentence in _SENTENCES.split(text or ""):
        sentence = sentence.strip()
        if sentence and PATTERN.search(sentence) and sentence not in found:
            found.append(sentence)
    return found


def count(what: str) -> None:
    with _lock:
        counts[what] += 1


def reset() -> Counter:
    """This cycle's counts so far, then zero."""
    with _lock:
        done = Counter(counts)
        counts.clear()
    return done
