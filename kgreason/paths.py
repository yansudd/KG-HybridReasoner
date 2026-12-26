"""Relation-path library used by KG-HybridReasoner.

A signed action is written as ``+relation`` (follow the relation from subject to
object) or ``-relation`` (follow the inverse direction, object to subject).
The 54 patterns below cover the schema used by the MetaQA movie knowledge base.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable, Sequence

RELATIONS: tuple[str, ...] = (
    "starred_actors",
    "directed_by",
    "written_by",
    "release_year",
    "has_genre",
    "in_language",
    "has_tags",
    "has_imdb_rating",
    "has_imdb_votes",
)

RELATION_CN = {
    "starred_actors": "演员",
    "directed_by": "导演",
    "written_by": "编剧",
    "release_year": "上映年份",
    "has_genre": "类型",
    "in_language": "语言",
    "has_tags": "标签",
    "has_imdb_rating": "IMDb 评分",
    "has_imdb_votes": "IMDb 票数",
}

TYPE_CN = {
    "MOVIE": "电影",
    "ACTOR": "演员",
    "DIRECTOR": "导演",
    "WRITER": "编剧",
    "YEAR": "年份",
    "GENRE": "类型",
    "LANGUAGE": "语言",
    "TAG": "标签",
    "RATING": "评分",
    "VOTES": "票数",
}

ACTION_TYPES = {
    "+starred_actors": ("MOVIE", "ACTOR"),
    "-starred_actors": ("ACTOR", "MOVIE"),
    "+directed_by": ("MOVIE", "DIRECTOR"),
    "-directed_by": ("DIRECTOR", "MOVIE"),
    "+written_by": ("MOVIE", "WRITER"),
    "-written_by": ("WRITER", "MOVIE"),
    "+release_year": ("MOVIE", "YEAR"),
    "-release_year": ("YEAR", "MOVIE"),
    "+has_genre": ("MOVIE", "GENRE"),
    "-has_genre": ("GENRE", "MOVIE"),
    "+in_language": ("MOVIE", "LANGUAGE"),
    "-in_language": ("LANGUAGE", "MOVIE"),
    "+has_tags": ("MOVIE", "TAG"),
    "-has_tags": ("TAG", "MOVIE"),
    "+has_imdb_rating": ("MOVIE", "RATING"),
    "-has_imdb_rating": ("RATING", "MOVIE"),
    "+has_imdb_votes": ("MOVIE", "VOTES"),
    "-has_imdb_votes": ("VOTES", "MOVIE"),
}


@dataclass(frozen=True)
class PathPattern:
    id: str
    actions: tuple[str, ...]
    hops: int
    chain: str
    description: str

    def as_dict(self) -> dict:
        return asdict(self)


def build_path_library() -> list[PathPattern]:
    """Return the 54 schema-level paths in a deterministic order."""
    one = [("+" + r,) for r in RELATIONS] + [("-" + r,) for r in RELATIONS]

    two: list[tuple[str, ...]] = [
        ("+starred_actors", "-starred_actors"),
        ("+directed_by", "-directed_by"),
        ("+written_by", "-written_by"),
    ]
    for reverse in ("-starred_actors", "-directed_by", "-written_by"):
        for forward in (
            "+starred_actors",
            "+directed_by",
            "+has_genre",
            "+in_language",
            "+written_by",
            "+release_year",
        ):
            two.append((reverse, forward))

    three: list[tuple[str, ...]] = []
    for first in ("+starred_actors", "+directed_by", "+written_by"):
        reverse = "-" + first[1:]
        for target in (
            "+starred_actors",
            "+directed_by",
            "+has_genre",
            "+in_language",
            "+written_by",
            "+release_year",
        ):
            if target != first:
                three.append((first, reverse, target))

    patterns: list[PathPattern] = []
    for actions in one + two + three:
        assert len(actions) in (1, 2, 3)
        chain_types = [ACTION_TYPES[actions[0]][0]]
        for action in actions:
            chain_types.append(ACTION_TYPES[action][1])
        chain = " → ".join(TYPE_CN[t] for t in chain_types)
        description = "；".join(
            f"{'正向' if a[0] == '+' else '逆向'} {RELATION_CN[a[1:]]}"
            for a in actions
        )
        patterns.append(
            PathPattern(
                id=f"p{len(patterns):03d}",
                actions=tuple(actions),
                hops=len(actions),
                chain=chain,
                description=description,
            )
        )
    assert len(patterns) == 54
    return patterns


PATH_LIBRARY = build_path_library()
PATH_BY_ID = {p.id: p for p in PATH_LIBRARY}
PATHS_BY_HOP = {
    h: [p for p in PATH_LIBRARY if p.hops == h] for h in (1, 2, 3)
}


def path_action_chain(actions: Sequence[str]) -> str:
    chain_types = [ACTION_TYPES[actions[0]][0]]
    for action in actions:
        chain_types.append(ACTION_TYPES[action][1])
    return " → ".join(TYPE_CN[t] for t in chain_types)


def path_to_dict(actions: Iterable[str]) -> dict:
    actions = tuple(actions)
    for p in PATH_LIBRARY:
        if p.actions == actions:
            return p.as_dict()
    return {
        "id": "dynamic",
        "actions": list(actions),
        "hops": len(actions),
        "chain": path_action_chain(actions),
        "description": "",
    }
