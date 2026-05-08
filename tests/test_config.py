from agents.shared.config import resolve_data_dir, load_settings, DEFAULT_DATA_DIR


def test_default_data_dir_when_nothing_set(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    assert resolve_data_dir(cli_arg=None) == DEFAULT_DATA_DIR


def test_env_var_overrides_default(monkeypatch, tmp_path):
    monkeypatch.setenv("RESUME_DATA_DIR", str(tmp_path / "envdir"))
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    assert resolve_data_dir(cli_arg=None) == tmp_path / "envdir"


def test_settings_file_overrides_default(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(f"data_dir: {tmp_path / 'cfgdir'}\n")
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    assert resolve_data_dir(cli_arg=None) == tmp_path / "cfgdir"


def test_env_var_overrides_settings_file(monkeypatch, tmp_path):
    monkeypatch.setenv("RESUME_DATA_DIR", str(tmp_path / "envdir"))
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(f"data_dir: {tmp_path / 'cfgdir'}\n")
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    assert resolve_data_dir(cli_arg=None) == tmp_path / "envdir"


def test_cli_arg_overrides_everything(monkeypatch, tmp_path):
    monkeypatch.setenv("RESUME_DATA_DIR", str(tmp_path / "envdir"))
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(f"data_dir: {tmp_path / 'cfgdir'}\n")
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    assert resolve_data_dir(cli_arg=str(tmp_path / "clidir")) == tmp_path / "clidir"


def test_load_settings_returns_defaults_when_no_file(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    assert s.data_dir == tmp_path / "d"
    assert s.model == "claude-opus-4-7"
    assert s.git_auto_commit is True


def test_load_settings_reads_overrides(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        "model:\n  default: claude-sonnet-4-6\n"
        "git:\n  auto_commit: false\n"
    )
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    assert s.model == "claude-sonnet-4-6"
    assert s.git_auto_commit is False


def test_load_settings_handles_empty_sections(monkeypatch, tmp_path):
    """A settings.yaml with empty sections (parses to None) must not crash."""
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text("model:\ngit:\n")
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    assert s.model == "claude-opus-4-7"
    assert s.git_auto_commit is True


def test_load_settings_extended_fields_have_defaults(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", tmp_path / "missing.yaml")
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    # Phase 1 fields still work.
    assert s.model == "claude-opus-4-7"
    # Phase 2 fields fall back to documented defaults.
    assert s.parser_model == "claude-sonnet-4-6"
    assert s.tailor_model == "claude-opus-4-7"
    assert s.target_words == 600
    assert s.max_bullets_total == 18
    assert s.max_projects == 3
    assert s.max_experience_pool == 12
    assert s.max_projects_pool == 6
    assert s.designer_max_pages == 1
    assert s.default_template == "resume.html"
    assert s.compact_template == "resume_compact.html"


def test_load_settings_reads_phase2_overrides(monkeypatch, tmp_path):
    monkeypatch.delenv("RESUME_DATA_DIR", raising=False)
    settings_file = tmp_path / "settings.yaml"
    settings_file.write_text(
        "model:\n"
        "  default: claude-sonnet-4-6\n"
        "  parser: claude-haiku-4-5-20251001\n"
        "  tailor: claude-opus-4-7\n"
        "tailor:\n"
        "  target_words: 550\n"
        "  candidate_pool:\n"
        "    max_experience: 8\n"
        "designer:\n"
        "  max_pages: 2\n"
    )
    monkeypatch.setattr("agents.shared.config.SETTINGS_PATH", settings_file)
    s = load_settings(cli_data_dir=str(tmp_path / "d"))
    assert s.model == "claude-sonnet-4-6"
    assert s.parser_model == "claude-haiku-4-5-20251001"
    assert s.tailor_model == "claude-opus-4-7"
    assert s.target_words == 550
    assert s.max_experience_pool == 8
    assert s.designer_max_pages == 2
    # Untouched values keep defaults.
    assert s.max_projects_pool == 6
