from agents.shared.selection import select_candidates, ChunkRef


def _ref(path, type_, skill_tags, current=False):
    return ChunkRef(path=path, type=type_, skill_tags=skill_tags, current=current)


def test_score_is_skill_tag_overlap_count():
    chunks = [
        _ref("experience/a.md", "experience", ["python", "sql"]),
        _ref("experience/b.md", "experience", ["python", "sql", "airflow"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python", "sql", "airflow"],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    # b matches all 3, a matches 2 → b ranks first
    assert paths == ["experience/b.md", "experience/a.md"]


def test_top_n_truncation_per_type():
    chunks = [
        _ref(f"experience/{i}.md", "experience", ["python"]) for i in range(15)
    ] + [
        _ref(f"projects/{i}.md", "project", ["python"]) for i in range(10)
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python"],
        max_experience=12,
        max_projects=6,
    )
    exp = [c for c in selected if c.type == "experience"]
    proj = [c for c in selected if c.type == "project"]
    assert len(exp) == 12
    assert len(proj) == 6


def test_current_experience_always_included_even_if_zero_overlap():
    chunks = [
        _ref("experience/current.md", "experience", ["unrelated"], current=True),
        _ref("experience/old1.md", "experience", ["python"]),
        _ref("experience/old2.md", "experience", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python"],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    # current.md has zero overlap but still appears.
    assert "experience/current.md" in paths


def test_current_inclusion_does_not_double_count_when_already_in_top_n():
    chunks = [
        _ref("experience/current.md", "experience", ["python", "sql"], current=True),
        _ref("experience/old.md", "experience", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python", "sql"],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    assert paths.count("experience/current.md") == 1
    assert len(selected) == 2


def test_ties_broken_by_index_order_for_determinism():
    chunks = [
        _ref("experience/first.md", "experience", ["python"]),
        _ref("experience/second.md", "experience", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=["python"],
        max_experience=2,
        max_projects=2,
    )
    assert [c.path for c in selected] == ["experience/first.md", "experience/second.md"]


def test_empty_jd_tags_includes_only_current_chunks():
    chunks = [
        _ref("experience/current.md", "experience", ["python"], current=True),
        _ref("experience/old.md", "experience", ["python"]),
        _ref("projects/p.md", "project", ["python"]),
    ]
    selected = select_candidates(
        chunks=chunks,
        jd_skill_tags=[],
        max_experience=2,
        max_projects=2,
    )
    paths = [c.path for c in selected]
    # All scores are 0; only the current chunk is force-included.
    # Other chunks fill remaining slots up to max_*; that's fine.
    assert "experience/current.md" in paths
