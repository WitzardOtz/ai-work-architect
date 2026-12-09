#!/usr/bin/env python3
"""Build the two installable AWA packages attached to each GitHub release.

Stdlib only. Run from anywhere:

    python scripts/build_release.py [output-folder]

It writes, by default into ``dist/``:

- ``ai-work-architect-skill.zip``: the skill folder ``ai-work-architect/`` with
  ``SKILL.md`` at its root, for Claude, Claude Code, Antigravity and any agent
  that reads a skills folder or accepts a skill upload.
- ``ai-work-architect-codex-plugin.zip``: the same skill under
  ``skills/ai-work-architect/`` plus ``.codex-plugin/plugin.json``, the manifest
  Codex reads to show the plugin name, version, descriptions and icon
  (``assets/icon.svg``).

``python scripts/build_release.py --sync-plugin`` also rewrites the Codex
marketplace files kept in the repository, so Codex can install the plugin
straight from GitHub: ``.agents/plugins/marketplace.json`` and the plugin folder
``plugins/ai-work-architect/`` (the same content as the plugin ZIP). The
package check fails when that folder is out of date.

Only the files listed in INCLUDE are packaged, so private files placed in the
folder (configuration, Vault data, caches) never end up in a package. Archive
timestamps are fixed so the same sources give the same archives.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from awa_vault import VERSION  # noqa: E402

NAME = "ai-work-architect"
REPO = "https://github.com/WitzardOtz/ai-work-architect"
SKILL_ZIP = "ai-work-architect-skill.zip"
PLUGIN_ZIP = "ai-work-architect-codex-plugin.zip"
PLUGIN_ICON = "assets/icon.svg"
LONG_DESCRIPTION = (
    "AI Work Architect helps you decide how to do a piece of AI-assisted work before you start it.\n\n"
    "It breaks the work into steps, routes each step to a model, tool and effort level that the current "
    "environment actually offers, keeps the context small, defines how the result will be checked, and "
    "records what worked in an optional Vault of immutable events that local and cloud agents can share.\n\n"
    "Model facts come from a public, dated resource registry; your own Vault evidence takes over once it "
    "is strong enough. Instructions only: the optional command-line tool needs Python 3.9 or later."
)
INCLUDE = [
    "SKILL.md", "MANIFEST.json", "LICENSE", "README.md", "README_IT.md", "USER_GUIDE_EN.md",
    "USER_GUIDE_IT.md", "CHANGELOG.md", "SOURCES.md", "AGENTS.md",
    "docs", "environments", "references", "schemas", "scripts", "templates", "tests",
]
SKIP_PARTS = {"__pycache__", ".git", ".github", "dist", "plugins", ".agents"}
PLUGIN_DIR = Path("plugins") / NAME
MARKETPLACE = Path(".agents") / "plugins" / "marketplace.json"
CLAUDE_MARKETPLACE = Path(".claude-plugin") / "marketplace.json"
SKIP_SUFFIXES = {".pyc", ".pyo", ".db", ".db-shm", ".db-wal", ".zip"}
FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def package_files() -> list[Path]:
    files = []
    for entry in INCLUDE:
        path = ROOT / entry
        if not path.exists():
            raise SystemExit(f"missing package entry: {entry}")
        candidates = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        for p in candidates:
            rel = p.relative_to(ROOT)
            if SKIP_PARTS.intersection(rel.parts) or p.suffix in SKIP_SUFFIXES:
                continue
            files.append(rel)
    return files


def plugin_manifest() -> dict:
    return {
        "name": NAME,
        "version": VERSION,
        "description": "Plan AI-assisted work before execution: decompose it, route each step to verified models, tools and effort, and keep project continuity.",
        "author": {"name": "WitzardOtz", "url": "https://github.com/WitzardOtz"},
        "homepage": REPO,
        "repository": REPO,
        "license": "Apache-2.0",
        "keywords": ["planning", "routing", "model-selection", "agents", "skills"],
        "skills": "./skills/",
        "interface": {
            "displayName": "AI Work Architect",
            "shortDescription": "Plan AI-assisted work before execution",
            "longDescription": LONG_DESCRIPTION,
            "developerName": "WitzardOtz",
            "category": "Productivity",
            "capabilities": ["Interactive", "Read", "Write"],
            "brandColor": "#1F3A5F",
            "defaultPrompt": [
                "Plan how to approach this project before we start.",
                "Which model, tool and effort should I use for this task?",
                "Break this work into steps we can verify.",
            ],
            "logo": f"./{PLUGIN_ICON}",
            "composerIcon": f"./{PLUGIN_ICON}",
            "websiteURL": REPO,
        },
    }


def marketplace() -> dict:
    return {
        "name": "witzardotz",
        "interface": {"displayName": "WitzardOtz"},
        "plugins": [{
            "name": NAME,
            "source": {"source": "local", "path": f"./{PLUGIN_DIR.as_posix()}"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Productivity",
        }],
    }


def claude_manifest() -> dict:
    return {"name": NAME, "version": VERSION,
            "description": "Plan and verify AI-assisted work across environments.",
            "author": {"name": "WitzardOtz"}, "homepage": REPO, "license": "Apache-2.0"}


def claude_marketplace() -> dict:
    return {"name": "witzardotz", "owner": {"name": "WitzardOtz"},
            "description": "AI Work Architect plugins by WitzardOtz.",
            "plugins": [{"name": NAME, "source": f"./{PLUGIN_DIR.as_posix()}",
                         "description": claude_manifest()["description"]}]}


def antigravity_manifest() -> dict:
    return {"$schema": "https://antigravity.google/schemas/v1/plugin.json",
            "name": NAME, "displayName": "AI Work Architect", "version": VERSION,
            "description": "Plan and verify AI-assisted work across environments.",
            "logo": PLUGIN_ICON,
            "author": {"name": "WitzardOtz", "url": "https://github.com/WitzardOtz"},
            "homepage": REPO, "repository": REPO, "license": "Apache-2.0"}


def plugin_entries() -> dict:
    """Every file of the Codex plugin, as {path inside the plugin: bytes}."""
    entries = {".antigravity-plugin/plugin.json": (json.dumps(antigravity_manifest(), indent=2) + "\n").encode("utf-8"),
               ".codex-plugin/plugin.json":
               (json.dumps(plugin_manifest(), ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
               PLUGIN_ICON: (ROOT / PLUGIN_ICON).read_bytes(),
               ".claude-plugin/plugin.json": (json.dumps(claude_manifest(), indent=2) + "\n").encode("utf-8")}
    for rel in package_files():
        entries[f"skills/{NAME}/{rel.as_posix()}"] = (ROOT / rel).read_bytes()
    return entries


def sync_plugin_dir() -> dict:
    """Write the plugin folder and the marketplace file into the repository."""
    target = ROOT / PLUGIN_DIR
    entries = plugin_entries()
    removed = 0
    if target.exists():
        for path in sorted(target.rglob("*"), reverse=True):
            rel = path.relative_to(target).as_posix()
            if path.is_file() and rel not in entries:
                path.unlink(); removed += 1
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
    written = 0
    for rel, data in entries.items():
        path = target / rel
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data); written += 1
    market = ROOT / MARKETPLACE
    market.parent.mkdir(parents=True, exist_ok=True)
    market.write_text(json.dumps(marketplace(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    claude_market = ROOT / CLAUDE_MARKETPLACE
    claude_market.parent.mkdir(parents=True, exist_ok=True)
    claude_market.write_text(json.dumps(claude_marketplace(), indent=2) + "\n", encoding="utf-8")
    return {"files": len(entries), "written": written, "removed": removed}


def _write(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    info = zipfile.ZipInfo(arcname, date_time=FIXED_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, data)


def build(out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = package_files()
    skill_path = out_dir / SKILL_ZIP
    plugin_path = out_dir / PLUGIN_ZIP
    with zipfile.ZipFile(skill_path, "w") as skill:
        for rel in files:
            _write(skill, f"{NAME}/{rel.as_posix()}", (ROOT / rel).read_bytes())
    with zipfile.ZipFile(plugin_path, "w") as plugin:
        for arcname, data in plugin_entries().items():
            _write(plugin, arcname, data)
    return {"version": VERSION, "files": len(files), "skill": str(skill_path), "plugin": str(plugin_path)}


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--sync-plugin"]
    if "--sync-plugin" in sys.argv[1:]:
        result = sync_plugin_dir()
        print(f"Codex plugin folder {PLUGIN_DIR.as_posix()}: {result['files']} files, "
              f"{result['written']} written, {result['removed']} removed; {MARKETPLACE.as_posix()} updated")
    out_dir = Path(args[0]) if args else ROOT / "dist"
    result = build(out_dir)
    print(f"AWA v{result['version']} packages: {result['files']} files")
    print(result["skill"])
    print(result["plugin"])


if __name__ == "__main__":
    main()
