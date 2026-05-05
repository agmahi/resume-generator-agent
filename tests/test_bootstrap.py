import yaml

from agents.shared.bootstrap import ensure_master_resume_skeleton


def test_creates_skeleton_in_empty_dir(tmp_path):
    data_dir = tmp_path / "data"
    created = ensure_master_resume_skeleton(data_dir)
    assert created is True
    master = data_dir / "master_resume"
    assert master.is_dir()
    assert (master / "experience").is_dir()
    assert (master / "projects").is_dir()
    assert (master / "index.yaml").is_file()
    assert (master / "skills.yaml").is_file()
    assert (master / "contact.md").is_file()
    assert (master / "summary.md").is_file()
    assert (master / "education.md").is_file()


def test_index_yaml_starts_with_empty_chunks_list(tmp_path):
    data_dir = tmp_path / "data"
    ensure_master_resume_skeleton(data_dir)
    parsed = yaml.safe_load((data_dir / "master_resume" / "index.yaml").read_text())
    assert parsed == {"chunks": []}


def test_skills_yaml_starts_with_empty_skills_list(tmp_path):
    data_dir = tmp_path / "data"
    ensure_master_resume_skeleton(data_dir)
    parsed = yaml.safe_load((data_dir / "master_resume" / "skills.yaml").read_text())
    assert parsed == {"skills": []}


def test_is_noop_when_master_resume_exists(tmp_path):
    data_dir = tmp_path / "data"
    (data_dir / "master_resume").mkdir(parents=True)
    (data_dir / "master_resume" / "index.yaml").write_text("chunks:\n  - path: existing\n")
    created = ensure_master_resume_skeleton(data_dir)
    assert created is False
    # User's existing content untouched.
    assert "existing" in (data_dir / "master_resume" / "index.yaml").read_text()
