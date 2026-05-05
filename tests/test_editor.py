from unittest.mock import patch

from agents.shared.editor import pick_editor, build_editor_argv


def test_pick_editor_prefers_env(monkeypatch):
    monkeypatch.setenv("EDITOR", "vim")
    assert pick_editor() == "vim"


def test_pick_editor_uses_code_when_available(monkeypatch):
    monkeypatch.delenv("EDITOR", raising=False)
    with patch("agents.shared.editor.shutil.which", side_effect=lambda c: "/usr/bin/code" if c == "code" else None):
        assert pick_editor() == "code -w"


def test_pick_editor_falls_back_to_nano(monkeypatch):
    monkeypatch.delenv("EDITOR", raising=False)
    with patch("agents.shared.editor.shutil.which", return_value=None):
        assert pick_editor() == "nano"


def test_build_editor_argv_splits_command(monkeypatch):
    monkeypatch.setenv("EDITOR", "code -w")
    argv = build_editor_argv("/tmp/foo.md")
    assert argv == ["code", "-w", "/tmp/foo.md"]


def test_build_editor_argv_handles_quoted_paths(monkeypatch):
    monkeypatch.setenv("EDITOR", "vim")
    argv = build_editor_argv("/tmp/with space.md")
    assert argv == ["vim", "/tmp/with space.md"]
