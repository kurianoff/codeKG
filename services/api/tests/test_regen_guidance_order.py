"""CLAUDE.md / AGENTS.md must name only files the publish will write.

On a fresh store (every CI scan) the guidance was generated before empty files were
auto-hidden, so it told agents to read `.codekg/policies/active.md` and
`.codekg/insights/index.md` — files the bundle then left out.
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

os.environ.setdefault("NEO4J_URI", "bolt://localhost:7687")
os.environ.setdefault("NEO4J_USER", "neo4j")
os.environ.setdefault("NEO4J_PASSWORD", "test")
_TMP = tempfile.mkdtemp(prefix="codekg-test-repos-")
os.environ.setdefault("REPOS_PATH", _TMP)
os.environ.setdefault("AGENT_INDEX_DB", os.path.join(_TMP, "agent_index.db"))
os.environ.setdefault("TELEMETRY_DB", os.path.join(_TMP, "telemetry.db"))
os.environ.setdefault("AUDIT_DB_PATH", os.path.join(_TMP, "llm_audit.db"))

with patch("neo4j.GraphDatabase.driver", return_value=MagicMock()):
    sys.path.insert(0, str(__file__).replace("/tests/test_regen_guidance_order.py", ""))
    import main  # noqa: E402
    from agent_index import generator as gen  # noqa: E402
    from agent_index import store  # noqa: E402


class _Store:
    """The few store calls a regen makes, in memory. New rows start visible, as in SQLite."""

    def __init__(self):
        self.rows: dict[str, dict] = {}

    def upsert_file(self, *, repo_id, file_key, directory, filename, description, content, trigger):
        row = self.rows.setdefault(file_key, {"hidden": False})
        row.update(file_key=file_key, directory=directory, filename=filename, content=content)

    def toggle_hidden(self, repo_id, file_key, hidden, table=None):
        self.rows[file_key]["hidden"] = hidden

    def list_files(self, repo_id):
        return list(self.rows.values())


def test_guidance_names_only_files_that_survive_the_empty_file_hiding(monkeypatch):
    fake = _Store()
    for name in ("upsert_file", "toggle_hidden", "list_files"):
        monkeypatch.setattr(store, name, getattr(fake, name))
    registry = [
        {"key": "architecture/modules", "directory": "architecture", "filename": "modules.md",
         "description": "", "trigger": "any_change", "generator": lambda r: "# Modules\n\n" + "- `app` — the application package\n" * 4},
        # A policy file with nothing to say: hidden by the regen, never published.
        {"key": "policies/active", "directory": "policies", "filename": "active.md",
         "description": "", "trigger": "any_change", "generator": lambda r: ""},
        {"key": "claude_md", "directory": "", "filename": "CLAUDE.md", "description": "",
         "trigger": "any_change", "generator": None},
        {"key": "agents_md", "directory": "", "filename": "AGENTS.md", "description": "",
         "trigger": "any_change", "generator": None},
    ]
    monkeypatch.setattr(gen, "FILE_REGISTRY", registry)

    def guidance(repo_id, visible_keys=None):
        lines = [f"- `.codekg/{k}.md`" for k in sorted(visible_keys or ()) if "_md" not in k]
        return "Read these index files before writing any code in this repository:\n" + "\n".join(lines)

    monkeypatch.setattr(gen, "generate_claude_md_snippet", guidance)
    monkeypatch.setattr(gen, "generate_agents_md_snippet", guidance)
    monkeypatch.setattr(gen, "generate_index", lambda repo_id, files, recent_commits=None: "# Index")
    monkeypatch.setattr(main, "run_query", lambda *a, **k: [])
    monkeypatch.setattr(main, "_load_registry", lambda: {})

    main._ai_regen_all("r")

    assert fake.rows["policies/active"]["hidden"] is True
    for key in ("claude_md", "agents_md"):
        content = fake.rows[key]["content"]
        assert "policies/active" not in content, content
        assert ".codekg/architecture/modules.md" in content


def test_agents_md_names_policies_only_when_the_bundle_has_them(monkeypatch):
    """AGENTS.md's no-MCP list named `.codekg/policies/active.md` unconditionally."""
    monkeypatch.setattr(gen, "run_query", lambda *a, **k: [{"id": "app", "name": "app"}])
    monkeypatch.setattr(gen, "get_repo_total_loc", lambda repo_id: 500_000)
    without = gen.generate_agents_md_snippet("r", visible_keys={"architecture/modules"})
    assert "policies/active" not in without and "architecture/hotspots" not in without
    with_both = gen.generate_agents_md_snippet(
        "r", visible_keys={"architecture/modules", "policies/active", "architecture/hotspots"}
    )
    assert "`.codekg/policies/active.md`" in with_both
    assert "`.codekg/architecture/hotspots.md`" in with_both
    monkeypatch.setattr(gen, "get_repo_total_loc", lambda repo_id: 100)
    small = gen.generate_agents_md_snippet("r", visible_keys=set())
    assert "policies/active" not in small and "modules/combined.md" in small
