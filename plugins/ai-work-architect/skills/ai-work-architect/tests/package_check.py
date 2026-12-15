#!/usr/bin/env python3
"""Structural self-check of the AWA package. Stdlib only.

Verifies that the package is internally consistent before it is installed or
published. It checks structure, not behavioral efficacy.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from awa_vault import ALLOWED_OUTCOMES, EVENT_TYPES, SCHEMA_VERSION, VERSION, validate_event  # noqa: E402
from awa_cli import parser as cli_parser  # noqa: E402

SKIP_DIRS = {".git", "__pycache__", ".venv", "plugins", "dist"}
PACKAGE_DIRS = ("references", "templates", "scripts", "environments", "tests", "schemas")
PRIVATE_PATTERNS = [
    re.compile(r"[A-Za-z]:[\\/]+Users[\\/]"),
    re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+/"),
    re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"),
]
errors = []


def err(message):
    errors.append(message)


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def files(suffix):
    for path in sorted(ROOT.rglob(f"*{suffix}")):
        if not SKIP_DIRS.intersection(path.relative_to(ROOT).parts):
            yield path


def rel(path):
    return path.relative_to(ROOT).as_posix()


def check_frontmatter():
    text = read("SKILL.md")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return err("SKILL.md: missing frontmatter")
    block = match.group(1)
    name = re.search(r"^name:\s*(\S+)\s*$", block, re.M)
    manifest = json.loads(read("MANIFEST.json"))
    if not name or name.group(1) != manifest["name"]:
        err("SKILL.md: frontmatter name must match MANIFEST.json name")
    if name and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name.group(1)):
        err("SKILL.md: name must be lowercase kebab-case")
    desc = re.search(r"^description:\s*(?:>-?\s*\n((?:[ \t]+.*\n?)+)|(.+))$", block, re.M)
    if not desc:
        return err("SKILL.md: missing description")
    value = " ".join((desc.group(1) or desc.group(2)).split())
    # ChatGPT rejects skill descriptions longer than 500 characters (observed 2026-12-10).
    if not 1 <= len(value) <= 500:
        err(f"SKILL.md: description length {len(value)} outside 1..500 (ChatGPT limit)")
    if len(text.splitlines()) > 360:
        err(f"SKILL.md: line count {len(text.splitlines())} exceeds 360-line context budget")
    if "<" in value or ">" in value:
        err("SKILL.md: description must not contain angle brackets")
    if not (ROOT / manifest["entrypoint"]).is_file():
        err("MANIFEST.json: entrypoint does not exist")
    extra = [rel(p) for p in files(".md") if p.name == "SKILL.md" and p.parent != ROOT]
    if extra:
        err(f"only the root SKILL.md may have that name (upload-based hosts reject a second one): {extra}")


def check_versions():
    manifest = json.loads(read("MANIFEST.json"))
    found = {
        "MANIFEST.json": manifest.get("version"),
        "SKILL.md": (re.search(r"^Version: (\S+)$", read("SKILL.md"), re.M) or [None, None])[1],
        "docs/it/SKILL_IT.md": (re.search(r"^Versione: (\S+)$", read("docs/it/SKILL_IT.md"), re.M) or [None, None])[1],
        "README.md": (re.match(r"# AI Work Architect v(\S+)", read("README.md")) or [None, None])[1],
        "README_IT.md": (re.match(r"# AI Work Architect v(\S+)", read("README_IT.md")) or [None, None])[1],
        "templates/event.example.json": json.loads(read("templates/event.example.json")).get("architect_version"),
    }
    for name, value in found.items():
        if value != VERSION:
            err(f"{name}: version {value!r} differs from scripts/awa_vault.py VERSION {VERSION!r}")
    for name in ("CHANGELOG.md", "docs/it/CHANGELOG.md"):
        if not re.search(rf"^## {re.escape(VERSION)}\b", read(name), re.M):
            err(f"{name}: no section for version {VERSION}")
    for name in ("README.md", "README_IT.md"):
        for stale in set(re.findall(r"AWA v(\d+\.\d+\.\d+) ", read(name))) - {VERSION}:
            err(f"{name}: expected test output mentions v{stale}")


def check_links():
    for path in files(".md"):
        text = path.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", text):
            if re.match(r"[a-z]+:", target):
                continue
            if not (path.parent / target).exists():
                err(f"{rel(path)}: broken link {target}")
        for target in re.findall(r"`((?:%s)/[\w./-]+\.\w+)`" % "|".join(PACKAGE_DIRS), text):
            if not (ROOT / target).exists():
                err(f"{rel(path)}: path {target} does not exist in the package")


def check_languages():
    pairs = json.loads(read("docs/languages.json"))["pairs"]
    registered = set()
    for pair in pairs:
        for lang, other in (("en", "it"), ("it", "en")):
            path = ROOT / pair[lang]
            registered.add(pair[lang])
            if not path.is_file():
                err(f"docs/languages.json: missing {pair[lang]}")
                continue
            targets = re.findall(r"\]\(([^)#\s]+)\)", path.read_text(encoding="utf-8"))
            resolved = {(path.parent / t).resolve() for t in targets if not re.match(r"[a-z]+:", t)}
            if (ROOT / pair[other]).resolve() not in resolved:
                err(f"{pair[lang]}: no link to its counterpart {pair[other]}")
        en, it = (ROOT / pair["en"]), (ROOT / pair["it"])
        if en.is_file() and it.is_file():
            a, b = en.read_text(encoding="utf-8"), it.read_text(encoding="utf-8")
            if len(re.findall(r"^#+ ", a, re.M)) != len(re.findall(r"^#+ ", b, re.M)):
                err(f"{pair['en']}: heading count differs from {pair['it']}")
            if a.count("```") != b.count("```"):
                err(f"{pair['en']}: code block count differs from {pair['it']}")
    for path in files(".md"):
        if rel(path) not in registered:
            err(f"{rel(path)}: not registered in docs/languages.json")


def check_entrypoint_reach():
    skill = read("SKILL.md")
    for path in sorted((ROOT / "references").glob("*.md")):
        if rel(path) not in skill:
            err(f"SKILL.md: does not reference {rel(path)}")
    for needed in ("scripts/awa_cli.py", "environments/", "templates/"):
        if needed not in skill:
            err(f"SKILL.md: does not reference {needed}")


def check_cli_commands():
    sub = next(a for a in cli_parser()._actions if getattr(a, "choices", None) and a.dest == "cmd")
    known = set(sub.choices)
    for path in files(".md"):
        for cmd in re.findall(r"awa_cli\.py\s+(?:--config\s+\S+\s+)?([a-z][a-z-]+)", path.read_text(encoding="utf-8")):
            if cmd not in known:
                err(f"{rel(path)}: documents unknown CLI command {cmd}")


def check_json_and_privacy():
    for path in files(".json"):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            err(f"{rel(path)}: invalid JSON ({exc})")
    for suffix in (".md", ".json", ".py"):
        for path in files(suffix):
            if path.name == "package_check.py":
                continue
            text = path.read_text(encoding="utf-8")
            for pattern in PRIVATE_PATTERNS:
                hit = pattern.search(text)
                if hit:
                    err(f"{rel(path)}: possible private path or address {hit.group(0)!r}")


def check_event_schema():
    schema = json.loads(read("schemas/event.schema.json"))
    props = schema.get("properties", {})
    if props.get("schema_version", {}).get("const") != SCHEMA_VERSION:
        err("schemas/event.schema.json: schema_version differs from scripts/awa_vault.py")
    if set(props.get("event_type", {}).get("enum", [])) != EVENT_TYPES:
        err("schemas/event.schema.json: event types differ from scripts/awa_vault.py EVENT_TYPES")
    outcomes = [c["then"]["properties"]["payload"]["properties"]["outcome"]["enum"]
                for c in schema.get("allOf", []) if c["if"]["properties"]["event_type"].get("const") == "run.closed"]
    if not outcomes or set(outcomes[0]) != ALLOWED_OUTCOMES:
        err("schemas/event.schema.json: run.closed outcomes differ from scripts/awa_vault.py ALLOWED_OUTCOMES")
    problems = validate_event(json.loads(read("templates/event.example.json")))
    if problems:
        err(f"templates/event.example.json: invalid event ({'; '.join(problems)})")


def check_marketplace():
    from build_release import MARKETPLACE, PLUGIN_DIR, PLUGIN_ICON, marketplace, plugin_entries
    path = ROOT / MARKETPLACE
    if not path.is_file():
        return err(f"{MARKETPLACE.as_posix()}: missing; run python scripts/build_release.py --sync-plugin")
    if json.loads(path.read_text(encoding="utf-8")) != marketplace():
        err(f"{MARKETPLACE.as_posix()}: out of date; run python scripts/build_release.py --sync-plugin")
    from build_release import CLAUDE_MARKETPLACE, claude_marketplace
    claude_path = ROOT / CLAUDE_MARKETPLACE
    if not claude_path.is_file() or json.loads(claude_path.read_text(encoding="utf-8")) != claude_marketplace():
        err("Claude marketplace missing or out of date; run build_release.py --sync-plugin")
    target = ROOT / PLUGIN_DIR
    expected = plugin_entries()
    present = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()} if target.exists() else set()
    for rel in sorted(set(expected) - present):
        err(f"{PLUGIN_DIR.as_posix()}/{rel}: missing; run python scripts/build_release.py --sync-plugin")
    for rel in sorted(present - set(expected)):
        err(f"{PLUGIN_DIR.as_posix()}/{rel}: not part of the plugin; run python scripts/build_release.py --sync-plugin")
    for rel in sorted(present & set(expected)):
        data = (target / rel).read_bytes()
        if rel == PLUGIN_ICON:
            # Copying tools may add provenance metadata to an SVG; require only a readable icon.
            if b"<svg" not in data:
                err(f"{PLUGIN_DIR.as_posix()}/{rel}: not an SVG image")
        elif data.replace(b"\r\n", b"\n") != expected[rel].replace(b"\r\n", b"\n"):
            err(f"{PLUGIN_DIR.as_posix()}/{rel}: differs from the skill; run python scripts/build_release.py --sync-plugin")


ANTIGRAVITY_KEYS = {"$schema", "name", "displayName", "version", "description", "logo", "suggestedPrompts", "author",
                    "homepage", "repository", "license", "keywords", "skills", "disabled", "extensions"}


def check_antigravity_manifest():
    """Structural rules from Google's published schema (https://antigravity.google/schemas/v1/plugin.json)."""
    from build_release import antigravity_manifest, plugin_entries
    m = antigravity_manifest()
    unknown = set(m) - ANTIGRAVITY_KEYS
    if unknown:
        err(f"Antigravity manifest: keys not in the published schema: {sorted(unknown)}")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", str(m.get("name", ""))):
        err("Antigravity manifest: name must use letters, digits, '-' and '_' only")
    logo = str(m.get("logo", ""))
    if not re.search(r"\.(png|svg|jpe?g|webp)$", logo, re.I) or logo.startswith("/") or logo not in plugin_entries():
        err("Antigravity manifest: logo must be a relative image path inside the plugin")
    author = m.get("author")
    if isinstance(author, dict) and (set(author) - {"name", "email", "url"} or not str(author.get("url", "https://")).startswith("https://")):
        err("Antigravity manifest: author takes name, email and an https url only")
    if m.get("version") != VERSION:
        err("Antigravity manifest: version differs from VERSION")


def check_release_packages():
    import tempfile
    import zipfile
    from build_release import NAME, PLUGIN_ZIP, SKILL_ZIP, build, antigravity_manifest, claude_manifest
    with tempfile.TemporaryDirectory() as td:
        build(Path(td))
        with zipfile.ZipFile(Path(td) / SKILL_ZIP) as z:
            names = set(z.namelist())
            for needed in ("SKILL.md", "references/resource-registry.md", "scripts/awa_cli.py", "schemas/event.schema.json"):
                if f"{NAME}/{needed}" not in names:
                    err(f"{SKILL_ZIP}: missing {NAME}/{needed}")
            if any(".github/" in n or "__pycache__" in n or not n.startswith(NAME + "/") for n in names):
                err(f"{SKILL_ZIP}: unexpected entries outside the skill folder")
        with zipfile.ZipFile(Path(td) / PLUGIN_ZIP) as z:
            names = set(z.namelist())
            if f"skills/{NAME}/SKILL.md" not in names:
                err(f"{PLUGIN_ZIP}: missing skills/{NAME}/SKILL.md")
            try:
                manifest = json.loads(z.read(".codex-plugin/plugin.json"))
            except (KeyError, ValueError) as exc:
                err(f"{PLUGIN_ZIP}: cannot read .codex-plugin/plugin.json ({exc})")
                return
            if manifest.get("version") != VERSION or manifest.get("name") != NAME:
                err(f"{PLUGIN_ZIP}: manifest name/version {manifest.get('name')}/{manifest.get('version')} differ from {NAME}/{VERSION}")
            if manifest.get("skills") != "./skills/" or not manifest.get("author", {}).get("name"):
                err(f"{PLUGIN_ZIP}: manifest must declare skills './skills/' and author.name")
            for path, expected in ((".claude-plugin/plugin.json", claude_manifest()), (".antigravity-plugin/plugin.json", antigravity_manifest())):
                if path not in names or json.loads(z.read(path)) != expected:
                    err(f"{PLUGIN_ZIP}: invalid or missing {path}")
            ui = manifest.get("interface", {})
            for key in ("displayName", "shortDescription", "longDescription", "developerName"):
                if not str(ui.get(key, "")).strip():
                    err(f"{PLUGIN_ZIP}: interface.{key} is required and must be non-empty")
            if len(str(ui.get("longDescription", ""))) > 4000:
                err(f"{PLUGIN_ZIP}: interface.longDescription must be 4,000 characters or fewer")
            caps = ui.get("capabilities")
            if not isinstance(caps, list) or not all(isinstance(c, str) and c.strip() for c in caps):
                err(f"{PLUGIN_ZIP}: interface.capabilities must be a list of strings")
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(ui.get("brandColor", ""))):
                err(f"{PLUGIN_ZIP}: interface.brandColor must be a six-digit hex color")
            prompts = ui.get("defaultPrompt")
            if not (isinstance(prompts, list) and 1 <= len(prompts) <= 3
                    and all(isinstance(x, str) and 0 < len(x) <= 128 and "\n" not in x for x in prompts)):
                err(f"{PLUGIN_ZIP}: interface.defaultPrompt must be 1-3 one-line strings of at most 128 characters")
            for key in ("websiteURL", "privacyPolicyURL", "termsOfServiceURL"):
                if key in ui and not str(ui[key]).startswith("https://"):
                    err(f"{PLUGIN_ZIP}: interface.{key} must be an https URL")
            for key in ("logo", "composerIcon"):
                ref = str(ui.get(key, ""))
                if not ref.startswith("./") or ref[2:] not in names:
                    err(f"{PLUGIN_ZIP}: interface.{key} must point to a file inside the package")


def main():
    for check in (check_frontmatter, check_versions, check_links, check_languages,
                  check_entrypoint_reach, check_cli_commands, check_json_and_privacy, check_event_schema, check_marketplace, check_antigravity_manifest,
                  check_release_packages):
        check()
    if errors:
        for message in errors:
            print(f"FAIL {message}")
        raise SystemExit(1)
    print(f"AWA v{VERSION} package check: PASS")


if __name__ == "__main__":
    main()
