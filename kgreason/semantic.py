"""Interpretable semantic guidance for MetaQA-style questions.

The parser identifies two pieces of structure that are strongly predictive of
the relation path:

* the *bridge role* (actor / director / writer) that links the movie subgraph;
* the *target answer type* (movie, actor, director, writer, year, genre, ...).

It is deliberately lightweight and deterministic.  A language-model adapter can
substitute its output when an API key is configured.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .graph import KnowledgeGraph
from .paths import ACTION_TYPES, TYPE_CN

ROLE_PATTERNS = {
    "ACTOR": r"\b(actors?|actresses?|starred|starring|stars?|acted|acts?|appear(?:s|ed|ing)?|co-?star(?:red|s|ring)?)\b",
    "DIRECTOR": r"\b(directors?|directed|directs|directing|direct)\b",
    "WRITER": r"\b(writers?|wrote|written|screenwriters?|write|authors?|creators?|screenplays?|scripts?)\b",
}

ROLE_TO_RELATION = {
    "ACTOR": "starred_actors",
    "DIRECTOR": "directed_by",
    "WRITER": "written_by",
}

LAST_ACTIONS: dict[str, set[str]] = {}
for _action, (_source_type, _target_type) in ACTION_TYPES.items():
    LAST_ACTIONS.setdefault(_target_type, set()).add(_action)


def role_mentions(text: str) -> list[tuple[int, str]]:
    mentions: list[tuple[int, str]] = []
    for role, pattern in ROLE_PATTERNS.items():
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            mentions.append((match.start(), role))
    return sorted(mentions)


def target_type(question: str) -> str | None:
    """Best-effort classification of the expected answer type.

    Entity names may themselves contain relation words ("Flaming Star",
    "The Writer"); replace the bracketed text before looking for role cues.
    """
    text = re.sub(r"\[[^\]]+\]", "[ENT]", question.lower())

    # Person-targeted questions: the first role word after "who" is the target.
    # For "the film [X] starred who", the role cue precedes "who" instead.
    who = re.search(r"\bwho\b(.*)", text)
    if who:
        after = role_mentions(who.group(1))
        if after:
            return after[0][1]
        before = [item for item in role_mentions(text[: who.start()])]
        if before:
            return before[-1][1]

    which_person = re.search(r"which person\s+(\w+)", text)
    if which_person:
        verb = which_person.group(1)
        if verb.startswith(("writ", "wrot", "screenwrit")):
            return "WRITER"
        if verb.startswith("direct"):
            return "DIRECTOR"
        if verb.startswith(("star", "act")):
            return "ACTOR"

    # Reverse tag questions ask for the movies described by a tag.  They must
    # win over the generic "described by" tag rule below.
    if re.search(
        r"\b(which|what)\s+(movies?|films?)\b.*\b(described by|described with|can be described|are about)\b",
        text,
    ):
        return "MOVIE"

    # Attribute targets.  Checking these before generic "movie/film" avoids
    # turning "what is the genre of the film" into a movie question.
    if re.search(r"\b(genres?|types?)\b", text) or re.search(
        r"what\s+(kind|sort)\s+of\s+(movie|film)", text
    ):
        return "GENRE"
    if re.search(r"\blanguages?\b", text) or "spoken in" in text:
        return "LANGUAGE"
    if (
        re.search(r"\b(what|which)\s+years?\b", text)
        or re.search(r"\bwhen\b", text)
        or "release date" in text
        or "release year" in text
        or "release years" in text
    ):
        return "YEAR"
    if re.search(r"\b(rating|rated|any good)\b", text) or "people think" in text:
        return "RATING"
    if re.search(r"\bvotes?\b", text):
        return "VOTES"
    if (
        re.search(r"\btags?\b", text)
        or "described by" in text
        or re.search(r"\b(describe|describing|describes)\b", text)
        or "terms are applicable" in text
        or re.search(r"\btopics?\b", text)
        or "words that describe" in text
    ):
        return "TAG"

    # "Mr. North is a film written by this person" asks for a writer even
    # though the surface form contains "film".
    if re.search(r"\[[^\]]+\]\s+is a film written by", text):
        return "WRITER"

    # A role phrase immediately around the anchor often names the target.
    if re.search(r"\bthe (director|writer|actor) of \[[^\]]+\] (?:was|is)\b", text):
        role = re.search(
            r"\bthe (director|writer|actor) of \[[^\]]+\] (?:was|is)\b", text
        ).group(1)
        return {"director": "DIRECTOR", "writer": "WRITER", "actor": "ACTOR"}[role]
    if re.search(r"\bthe (director|writer|actor) of \[[^\]]+\] (?:was|is) who\b", text):
        role = re.search(
            r"\bthe (director|writer|actor) of \[[^\]]+\] (?:was|is) who\b", text
        ).group(1)
        return {"director": "DIRECTOR", "writer": "WRITER", "actor": "ACTOR"}[role]

    # "What did/does the person do?" forms whose answer must be a movie.
    if re.search(
        r"\bwhat\s+(?:was|were|is|are)\b.*\[[^\]]+\].*\b(?:director|writer|actor)\b",
        text,
    ):
        return "MOVIE"
    if re.search(
        r"\bwhat\s+(?:did|does|do)\b.*\[[^\]]+\].*\b(?:direct|write|star|act|appear)\b",
        text,
    ):
        return "MOVIE"

    if re.search(r"\b(which|what)\s+(movies?|films?)\b", text):
        return "MOVIE"
    if re.search(r"\b(which|what)\s+(actors?|actresses?)\b", text):
        return "ACTOR"
    if re.search(r"\b(which|what)\s+(writers?|screenwriters?)\b", text):
        return "WRITER"
    if re.search(r"\b(which|what)\s+(directors?)\b", text):
        return "DIRECTOR"
    if "about" in text and re.search(r"\b(movies?|films?)\b", text):
        return "TAG"
    if re.search(r"\b(movies?|films?)\b", text):
        return "MOVIE"
    if "about" in text:
        return "TAG"
    return None


def bridge_role(question: str) -> str | None:
    """Return the role word closest to the marked topic entity."""
    text = re.sub(r"\[[^\]]+\]", "[ENT]", question.lower())
    anchor = re.search(r"\[[^\]]+\]", text)
    mentions = role_mentions(text)
    if not anchor or not mentions:
        return None
    position = anchor.start()
    return min(mentions, key=lambda item: abs(item[0] - position))[1]


@dataclass
class SemanticAnalysis:
    target: str | None
    bridge: str | None
    anchor_movie: bool
    anchor_roles: set[str]
    expected_sign: str
    expected_bridge_action: str | None
    target_cn: str = ""
    bridge_cn: str = ""

    def as_dict(self, hop: int) -> dict:
        return {
            "target": self.target,
            "target_cn": self.target_cn,
            "bridge": self.bridge,
            "bridge_cn": self.bridge_cn,
            "anchor_movie": self.anchor_movie,
            "anchor_roles": sorted(self.anchor_roles),
            "expected_sign": self.expected_sign,
            "expected_bridge_action": self.expected_bridge_action
            if hop >= 2
            else None,
        }


def analyze_question(question: str, entity: str, graph: KnowledgeGraph, hop: int) -> SemanticAnalysis:
    target = target_type(question)
    bridge = bridge_role(question)
    movie = graph.has_movie_edges(entity)
    roles = graph.roles(entity)

    if movie or hop >= 3 or not roles:
        expected_sign = "+"
    else:
        expected_sign = "-"
    if movie:
        expected_sign = "+"
    elif bridge in roles:
        expected_sign = "-"

    expected_action = None
    if hop >= 2 and bridge:
        expected_action = expected_sign + ROLE_TO_RELATION[bridge]

    return SemanticAnalysis(
        target=target,
        bridge=bridge,
        anchor_movie=movie,
        anchor_roles=roles,
        expected_sign=expected_sign,
        expected_bridge_action=expected_action,
        target_cn=TYPE_CN.get(target or "", "未知"),
        bridge_cn=TYPE_CN.get(bridge or "", "未知"),
    )


def path_features(
    actions: tuple[str, ...], analysis: SemanticAnalysis, hop: int
) -> dict[str, float]:
    """Feature vector consumed by the ranker and by the GA optimiser."""
    target_match = 0.0
    if analysis.target and actions:
        target_match = 1.0 if actions[-1] in LAST_ACTIONS.get(analysis.target, set()) else 0.0

    bridge_match = 1.0
    direction_match = 1.0
    if hop >= 2 and analysis.expected_bridge_action:
        bridge_match = 1.0 if actions[0] == analysis.expected_bridge_action else 0.0
        direction_match = (
            1.0 if actions[0][0] == analysis.expected_sign else 0.0
        )
    return {
        "target": target_match,
        "bridge": bridge_match,
        "direction": direction_match,
    }
