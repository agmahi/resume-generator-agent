from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkRef:
    path: str
    type: str               # "experience" | "project"
    skill_tags: list[str]
    current: bool = False
    score: int = 0


def _score(chunk_tags: list[str], jd_tags: list[str]) -> int:
    jd_set = set(jd_tags)
    return sum(1 for t in chunk_tags if t in jd_set)


def select_candidates(
    *,
    chunks: list[ChunkRef],
    jd_skill_tags: list[str],
    max_experience: int,
    max_projects: int,
) -> list[ChunkRef]:
    """Compute scores, return top-N per type with current: true experience always included.

    Order within the result: same-type chunks ordered by score desc, then by
    original index (stable sort). Experience chunks come before projects in the
    final list — Tailor's prompt orders them this way.
    """
    scored = [
        ChunkRef(
            path=c.path,
            type=c.type,
            skill_tags=c.skill_tags,
            current=c.current,
            score=_score(c.skill_tags, jd_skill_tags),
        )
        for c in chunks
    ]

    def _top(type_: str, limit: int) -> list[ChunkRef]:
        of_type = [c for c in scored if c.type == type_]
        # Stable sort: Python's sorted is stable, so equal-score chunks keep input order.
        ranked = sorted(of_type, key=lambda c: -c.score)
        return ranked[:limit]

    experience = _top("experience", max_experience)
    projects = _top("project", max_projects)

    # Force-include current: true experience chunks not already in the top.
    current_paths = {c.path for c in experience}
    for c in scored:
        if c.type == "experience" and c.current and c.path not in current_paths:
            experience.append(c)
            current_paths.add(c.path)

    return experience + projects
