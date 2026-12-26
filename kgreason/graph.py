"""In-memory movie knowledge graph with signed relation traversal."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Iterable, Sequence

from .paths import ACTION_TYPES, RELATIONS, TYPE_CN


class KnowledgeGraph:
    def __init__(self, kb_path: str | Path):
        self.kb_path = Path(kb_path)
        self.out: dict[tuple[str, str], list[str]] = defaultdict(list)
        self.inc: dict[tuple[str, str], list[str]] = defaultdict(list)
        self.entities: set[str] = set()
        self.triples: list[tuple[str, str, str]] = []
        self._reach_cache: dict[tuple[str, tuple[str, ...]], frozenset[str]] = {}
        self._load()

    def _load(self) -> None:
        with self.kb_path.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, 1):
                line = line.rstrip("\n")
                if not line:
                    continue
                parts = line.split("|")
                if len(parts) != 3:
                    raise ValueError(f"bad triple at line {line_no}: {line!r}")
                s, r, o = parts
                self.out[(s, r)].append(o)
                self.inc[(o, r)].append(s)
                self.entities.update((s, o))
                self.triples.append((s, r, o))

    # ------------------------------------------------------------------
    # Basic graph queries
    # ------------------------------------------------------------------
    def neighbors(self, entity: str, action: str) -> frozenset[str]:
        rel = action[1:]
        source = self.out if action[0] == "+" else self.inc
        return frozenset(source.get((entity, rel), ()))

    def reach(self, entity: str, actions: Sequence[str]) -> frozenset[str]:
        """Entities reachable by ``actions`` without revisiting the source.

        MetaQA removes the starting entity from every intermediate frontier.
        Applying the same convention makes the path labels deterministic and
        avoids the trivial "same movie" answers.
        """
        key = (entity, tuple(actions))
        cached = self._reach_cache.get(key)
        if cached is not None:
            return cached
        frontier: frozenset[str] = frozenset((entity,))
        for action in actions:
            nxt: set[str] = set()
            for item in frontier:
                nxt.update(self.neighbors(item, action))
            nxt.discard(entity)
            if not nxt:
                self._reach_cache[key] = frozenset()
                return frozenset()
            frontier = frozenset(nxt)
        self._reach_cache[key] = frontier
        return frontier

    def entity_exists(self, entity: str) -> bool:
        return entity in self.entities

    def has_movie_edges(self, entity: str) -> bool:
        return any(self.out.get((entity, rel)) for rel in RELATIONS)

    def roles(self, entity: str) -> set[str]:
        roles: set[str] = set()
        if self.inc.get((entity, "starred_actors")):
            roles.add("ACTOR")
        if self.inc.get((entity, "directed_by")):
            roles.add("DIRECTOR")
        if self.inc.get((entity, "written_by")):
            roles.add("WRITER")
        return roles

    def entity_kind(self, entity: str) -> str:
        movie = self.has_movie_edges(entity)
        roles = self.roles(entity)
        if movie and roles:
            return "电影/".join(TYPE_CN[r] for r in sorted(roles))
        if movie:
            return "电影"
        if roles:
            return "/".join(TYPE_CN[r] for r in sorted(roles))
        return "实体"

    # ------------------------------------------------------------------
    # Evidence construction
    # ------------------------------------------------------------------
    def find_chain(
        self, entity: str, actions: Sequence[str], target: str
    ) -> list[dict] | None:
        """Find one executable chain from ``entity`` to ``target``.

        The graph is small, so a backward reconstruction against the cached
        prefix frontiers is enough and avoids storing full parent maps.
        """
        if target not in self.reach(entity, actions):
            return None
        prefixes = [frozenset((entity,))]
        frontier: frozenset[str] = frozenset((entity,))
        for action in actions:
            nxt: set[str] = set()
            for item in frontier:
                nxt.update(self.neighbors(item, action))
            nxt.discard(entity)
            frontier = frozenset(nxt)
            prefixes.append(frontier)

        current = target
        steps: list[dict] = []
        for idx in range(len(actions) - 1, -1, -1):
            action = actions[idx]
            rel = action[1:]
            if action[0] == "+":
                candidates = sorted(self.inc.get((current, rel), ()))
                previous_kind = "subject"
            else:
                candidates = sorted(self.out.get((current, rel), ()))
                previous_kind = "object"
            valid = [c for c in candidates if c in prefixes[idx]]
            if not valid:
                return None
            prev = valid[0]
            if action[0] == "+":
                triple = (prev, rel, current)
            else:
                triple = (current, rel, prev)
            steps.append(
                {
                    "step": idx + 1,
                    "action": action,
                    "relation": rel,
                    "from": prev,
                    "to": current,
                    "triple": list(triple),
                    "source": triple[0],
                    "target": triple[2],
                    "statement": f"{triple[0]} —{rel}→ {triple[2]}",
                }
            )
            current = prev
        steps.reverse()
        for i, step in enumerate(steps, 1):
            step["step"] = i
        return steps

    # ------------------------------------------------------------------
    # Diagnostics
    # ------------------------------------------------------------------
    def stats(self) -> dict:
        relation_counts = {
            rel: sum(1 for _, r, _ in self.triples if r == rel) for rel in RELATIONS
        }
        return {
            "entities": len(self.entities),
            "triples": len(self.triples),
            "relations": len(RELATIONS),
            "relation_counts": relation_counts,
        }
