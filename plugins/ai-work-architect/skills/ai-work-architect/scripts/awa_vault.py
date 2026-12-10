#!/usr/bin/env python3
"""AI Work Architect persistent event vault (event schema 1.0).

Stdlib only. The canonical state is an immutable event store. A local SQLite
cache/index is disposable and can always be rebuilt from event files.

Modes:
- LOCAL: canonical event vault on this device.
- SHARED_GOOGLE_DRIVE: canonical event vault in a Google Drive-synced folder.

The same event schema can also be written by a cloud Drive adapter. Cloud
connectors should create final immutable JSON event files and never edit an
existing event.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

VERSION = "0.7.0"
SCHEMA_VERSION = "1.0"
# Bump when projection logic changes: a cache built by older logic is rebuilt from events.
CACHE_VERSION = "0.6"
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ALLOWED_OUTCOMES = {
    "FIRST_PASS_ACCEPTED",
    "MINOR_CORRECTION",
    "MAJOR_CORRECTION",
    "REROUTED",
    "FAILED",
    "ABANDONED",
    "OUTCOME_UNKNOWN",
}
# Event types this version writes and validates. Readers keep unknown types in the
# event table and ignore them in projections, so older versions survive newer events.
EVENT_TYPES = {
    "run.started",
    "run.recommended",
    "run.execution",
    "run.rerouted",
    "run.closed",
    "environment.profile_published",
    "capability.observed",
    "skill.observed",
    "pattern.observed",
    "event.retracted",
}
RESERVED_EVENT_TYPES = {"project.updated", "artifact.registered"}
RUN_EVENT_TYPES = {"run.started", "run.recommended", "run.execution", "run.rerouted", "run.closed"}
HEADER_KEYS = {
    "schema_version", "event_id", "occurred_at", "event_type", "architect_version", "environment",
    "device_id", "run_id", "project_id", "task_family", "summary", "payload",
}
REQUIRED_HEADER_KEYS = {"schema_version", "event_id", "occurred_at", "event_type", "architect_version",
                        "environment", "device_id", "payload"}
ULID_RE = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")
RUN_ID_RE = re.compile(r"^R_[0-7][0-9A-HJKMNP-TV-Z]{25}$")
UTC_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$")
FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.json$")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def _encode_crockford(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(CROCKFORD[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid() -> str:
    """Generate a sortable ULID-compatible 26-char identifier using stdlib only."""
    ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rnd = secrets.randbits(80)
    return _encode_crockford(ts_ms, 10) + _encode_crockford(rnd, 16)


def safe_slug(value: Optional[str], fallback: str = "na", max_len: int = 48) -> str:
    s = (value or "").strip()
    if not s:
        s = fallback
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-._")
    return (s or fallback)[:max_len]


def normalize_token(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip().lower()
    s = re.sub(r"[\s\-]+", "_", s)
    return re.sub(r"_+", "_", s)


def _is_utc_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not UTC_TIMESTAMP_RE.match(value):
        return False
    try:
        datetime.fromisoformat(value[:19])
    except ValueError:
        return False
    return True


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_event(event: Any, path: Optional[Path] = None) -> List[str]:
    """Return the problems that make `event` invalid for this version; empty means valid.

    The rules match schemas/event.schema.json. Writers without the CLI (cloud
    connectors, other agents) can run `awa_cli.py validate-event` before upload.
    """
    if not isinstance(event, dict):
        return ["event must be a JSON object"]
    errors: List[str] = []
    missing = sorted(REQUIRED_HEADER_KEYS - set(event))
    if missing:
        errors.append(f"missing header fields: {', '.join(missing)}")
    extra = sorted(set(event) - HEADER_KEYS)
    if extra:
        errors.append(f"unknown header fields: {', '.join(extra)}")
    if "schema_version" in event and event["schema_version"] != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}")
    eid = event.get("event_id")
    if "event_id" in event and not (isinstance(eid, str) and ULID_RE.match(eid)):
        errors.append("event_id must be a ULID: 26 characters, Crockford base32, uppercase")
    if "occurred_at" in event and not _is_utc_timestamp(event["occurred_at"]):
        errors.append("occurred_at must be a UTC timestamp like 2026-12-03T21:02:00.530Z")
    etype = event.get("event_type")
    if "event_type" in event:
        if etype in RESERVED_EVENT_TYPES:
            errors.append(f"event_type {etype!r} is reserved and not written by this version")
        elif etype not in EVENT_TYPES:
            errors.append(f"unknown event_type {etype!r}; known: {', '.join(sorted(EVENT_TYPES))}")
    for key in ("architect_version", "environment", "device_id"):
        if key in event and not _non_empty_str(event[key]):
            errors.append(f"{key} must be a non-empty string")
    for key in ("project_id", "task_family"):
        if event.get(key) is not None and not _non_empty_str(event[key]):
            errors.append(f"{key} must be null or a non-empty string")
    if "summary" in event and not (isinstance(event["summary"], str) and len(event["summary"]) <= 500):
        errors.append("summary must be a string of at most 500 characters")
    rid = event.get("run_id")
    if rid is not None and not (isinstance(rid, str) and RUN_ID_RE.match(rid)):
        errors.append("run_id must be null or R_ followed by a ULID")
    payload = event.get("payload")
    if "payload" in event and not isinstance(payload, dict):
        errors.append("payload must be a JSON object")
        payload = None
    if payload is not None and etype in EVENT_TYPES:
        errors.extend(_validate_payload(etype, event, payload))
    if path is not None:
        errors.extend(_validate_location(event, Path(path)))
    return errors


def _validate_payload(etype: str, event: Dict[str, Any], payload: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if etype in RUN_EVENT_TYPES and not event.get("run_id"):
        errors.append(f"{etype} requires run_id")
    if etype == "run.started" and not _non_empty_str(payload.get("description")):
        errors.append("run.started requires payload.description")
    if etype == "run.closed" and payload.get("outcome") not in ALLOWED_OUTCOMES:
        errors.append(f"run.closed requires payload.outcome in {sorted(ALLOWED_OUTCOMES)}")
    if etype == "environment.profile_published":
        if not isinstance(payload.get("capabilities"), dict):
            errors.append("environment.profile_published requires payload.capabilities as an object")
        if payload.get("last_verified") is not None and not _is_utc_timestamp(payload["last_verified"]):
            errors.append("payload.last_verified must be a UTC timestamp")
    required = {
        "capability.observed": ("resource_id", "capability", "assessment"),
        "skill.observed": ("skill_id", "outcome"),
        "pattern.observed": ("pattern_id", "outcome"),
        "event.retracted": ("reason",),
    }.get(etype, ())
    for key in required:
        if not _non_empty_str(payload.get(key)):
            errors.append(f"{etype} requires payload.{key}")
    if etype == "event.retracted":
        target = payload.get("target_event_id")
        if not (isinstance(target, str) and ULID_RE.match(target)):
            errors.append("event.retracted requires payload.target_event_id as a ULID")
        elif target == event.get("event_id"):
            errors.append("an event cannot retract itself")
    return errors


def _validate_location(event: Dict[str, Any], path: Path) -> List[str]:
    errors: List[str] = []
    if not FILENAME_RE.match(path.name):
        errors.append("file name must use only letters, digits, '.', '_' and '-' and end in .json")
    eid, etype = event.get("event_id"), event.get("event_type")
    if isinstance(eid, str) and isinstance(etype, str):
        prefix = f"{eid}__{safe_slug(etype, max_len=40)}__"
        if not path.name.startswith(prefix):
            errors.append(f"file name must start with {prefix}")
    occurred = event.get("occurred_at")
    month, year = path.parent.name, path.parent.parent.name
    if _is_utc_timestamp(occurred) and month.isdigit() and year.isdigit():
        if (year, month) != (occurred[:4], occurred[5:7]):
            errors.append(f"file is in {year}/{month} but occurred_at is in {occurred[:4]}/{occurred[5:7]}")
    return errors


def check_event_file(path: Path) -> Dict[str, Any]:
    """Validate one event file without a Vault or configuration; report size and SHA-256."""
    path = Path(path)
    raw = path.read_bytes()
    result: Dict[str, Any] = {"file": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    try:
        event = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return {**result, "valid": False, "errors": [f"not valid UTF-8 JSON: {exc}"]}
    errors = validate_event(event, path)
    if isinstance(event, dict):
        result.update({"event_id": event.get("event_id"), "event_type": event.get("event_type")})
    return {**result, "valid": not errors, "errors": errors}


LESSON_KEYS = ("applies_when", "scope", "observed", "solution", "avoid", "evidence")
_LESSON_SPLIT = re.compile(r";\s*(?=(?:%s)\s*:)" % "|".join(LESSON_KEYS))
_LESSON_PART = re.compile(r"\s*(%s)\s*:\s*(.*)\Z" % "|".join(LESSON_KEYS), re.S)


def parse_lesson_notes(notes: Any) -> Dict[str, str]:
    """Read the note convention ``applies_when: ...; observed: ...; solution: ...``.

    Only the known keys open a new field, so a ';' inside a value is kept.
    Text that does not follow the convention yields an empty dict; the raw
    notes are always returned alongside.
    """
    if not isinstance(notes, str) or not notes.strip():
        return {}
    out: Dict[str, str] = {}
    for part in _LESSON_SPLIT.split(notes.strip()):
        m = _LESSON_PART.match(part)
        if m:
            out[m.group(1)] = m.group(2).strip().rstrip(";").strip()
    return out


def atomic_write_json(path: Path, data: Any, *, replace_existing: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp-{new_ulid()}-{path.name}"
    raw = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with open(tmp, "x", encoding="utf-8", newline="\n") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    # Same-directory rename is atomic on normal local filesystems. Readers skip .tmp-*.
    if replace_existing:
        os.replace(tmp, path)
    else:
        os.rename(tmp, path)


ENV_ENVIRONMENT_ID = "AWA_ENVIRONMENT_ID"
ENV_DEVICE_ID = "AWA_DEVICE_ID"


# Host indicators that may suggest which environment is running, never applied
# automatically: they are undocumented, can change between versions, and several
# hosts share them (Claude Code and Claude's cloud workspace both set CLAUDECODE=1,
# so it is not used; ANTIGRAVITY_LS_VERSION starts with "cli-" in both Antigravity
# IDE and CLI, so it is not used either). Observed in Antigravity IDE and Antigravity
# CLI on Windows, December 2026. Each entry: variable, accepted values -> suggestion
# (None: the value itself), and whether only the last path component is read.
HOST_HINTS = (
    ("ANTIGRAVITY_AUTH_SUCCESS_APP", None, False),
    ("DATA_CLOUD_CURR_IDE_NAME", {"antigravityide": "antigravity-ide"}, False),
    ("ANTIGRAVITY_VSCODE_HOST", {"1": "antigravity-ide"}, False),
    ("ANTIGRAVITY_APP_DATA_DIR", {"antigravity-cli": "antigravity-cli"}, True),
    ("ANTIGRAVITY_PROJECT_ID", {"default-cli-project": "antigravity-cli"}, False),
)


def host_environment_hint(environ: Optional[Dict[str, str]] = None) -> Optional[Dict[str, Any]]:
    """Suggest an environment_id from host variables, or None when nothing is recognized.

    Only a suggestion for the agent or the user to confirm; identity comes from the
    option, the AWA_ENVIRONMENT_ID variable or the configuration file.
    """
    env = os.environ if environ is None else environ
    evidence, suggestions = [], set()
    for var, mapping, last_component in HOST_HINTS:
        raw = (env.get(var) or "").strip()
        if last_component:
            raw = re.split(r"[\\/]", raw.rstrip("\\/"))[-1]
        if not raw:
            continue
        value = safe_slug(raw.lower(), "", max_len=48) if mapping is None else mapping.get(raw.lower())
        if value:
            evidence.append(var)
            suggestions.add(value)
    if not evidence:
        return None
    return {"suggested_environment_id": suggestions.pop() if len(suggestions) == 1 else None,
            "evidence": evidence, "applied": False}


def default_config_path() -> Path:
    return Path(os.path.expanduser(os.environ.get("AWA_CONFIG_PATH", "~/.ai-work-architect/config.json")))


def default_local_vault() -> Path:
    return Path(os.path.expanduser("~/.ai-work-architect/vault"))


def _cache_path_for(vault_root: Path) -> Path:
    key = hashlib.sha256(str(vault_root.resolve()).encode("utf-8")).hexdigest()[:16]
    return Path(os.path.expanduser(f"~/.ai-work-architect/cache/{key}.db"))


@dataclass
class AWAConfig:
    mode: str
    vault_root: str
    device_id: str
    environment_id: str
    config_path: Path
    cache_db: Optional[str] = None
    shared_provider: Optional[str] = None
    # Where device_id and environment_id came from: "config", "env" or "cli".
    identity_source: Optional[Dict[str, str]] = None

    @property
    def environment_key(self) -> str:
        return f"{safe_slug(self.device_id)}__{safe_slug(self.environment_id)}"

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AWAConfig":
        p = Path(path or default_config_path())
        if not p.exists():
            raise FileNotFoundError(f"AWA is not initialized. Missing config: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        return cls(
            mode=data["mode"],
            vault_root=data["vault_root"],
            device_id=data["device_id"],
            environment_id=data["environment_id"],
            config_path=p,
            cache_db=data.get("cache_db"),
            shared_provider=data.get("shared_provider"),
        )

    def with_identity_overrides(self, *, environment_id: Optional[str] = None, device_id: Optional[str] = None,
                                environ: Optional[Dict[str, str]] = None) -> "AWAConfig":
        """Return a copy whose identity is overridden for this session only.

        Precedence, per field: explicit argument (CLI option) > environment variable
        (AWA_ENVIRONMENT_ID, AWA_DEVICE_ID) > configuration file. Several agents on one
        device can then share one configuration and Vault while each records events
        under its own environment. The copy cannot be saved, so an override never
        rewrites the shared configuration.
        """
        env = os.environ if environ is None else environ
        values = {"environment_id": self.environment_id, "device_id": self.device_id}
        sources = {"environment_id": "config", "device_id": "config"}
        for field, cli_value, var in (("environment_id", environment_id, ENV_ENVIRONMENT_ID),
                                      ("device_id", device_id, ENV_DEVICE_ID)):
            for source, value in (("cli", cli_value), ("env", env.get(var))):
                if value is None:
                    continue
                value = str(value).strip()
                if not value:
                    raise ValueError(f"{field} override is empty ({'option' if source == 'cli' else var})")
                values[field], sources[field] = value, source
                break
        return AWAConfig(mode=self.mode, vault_root=self.vault_root, device_id=values["device_id"],
                         environment_id=values["environment_id"], config_path=self.config_path,
                         cache_db=self.cache_db, shared_provider=self.shared_provider, identity_source=sources)

    def save(self) -> None:
        if self.identity_source and any(v != "config" for v in self.identity_source.values()):
            raise ValueError("refusing to save a configuration whose identity is overridden for this session")
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "schema_version": "0.4",
            "mode": self.mode,
            "vault_root": self.vault_root,
            "device_id": self.device_id,
            "environment_id": self.environment_id,
            "cache_db": self.cache_db,
            "shared_provider": self.shared_provider,
            "updated_at": now_iso(),
        }
        atomic_write_json(self.config_path, data, replace_existing=True)


CACHE_SCHEMA = r"""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seen_files (
  relpath TEXT PRIMARY KEY,
  event_id TEXT NOT NULL,
  size INTEGER,
  mtime_ns INTEGER,
  ingested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  schema_version TEXT NOT NULL,
  event_type TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  run_id TEXT,
  project_id TEXT,
  task_family TEXT,
  environment TEXT,
  device_id TEXT,
  summary TEXT,
  payload_json TEXT,
  architect_version TEXT,
  source_relpath TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id);
CREATE INDEX IF NOT EXISTS idx_events_project ON events(project_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_events_time ON events(occurred_at);

CREATE TABLE IF NOT EXISTS run_state (
  run_id TEXT PRIMARY KEY,
  project_id TEXT,
  task_family TEXT,
  description TEXT,
  environment TEXT,
  device_id TEXT,
  architect_version TEXT,
  status TEXT NOT NULL DEFAULT 'OPEN',
  outcome TEXT NOT NULL DEFAULT 'PENDING',
  started_at TEXT,
  ended_at TEXT,
  recommended_json TEXT,
  actual_json TEXT,
  failure_mode TEXT,
  notes TEXT,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_run_state_status ON run_state(status);
CREATE INDEX IF NOT EXISTS idx_run_state_project ON run_state(project_id);
CREATE INDEX IF NOT EXISTS idx_run_state_family ON run_state(task_family);

CREATE TABLE IF NOT EXISTS environment_profiles (
  environment_key TEXT PRIMARY KEY,
  device_id TEXT NOT NULL,
  environment_id TEXT NOT NULL,
  session_id TEXT,
  capabilities_json TEXT NOT NULL,
  last_verified TEXT NOT NULL,
  source_event_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS resource_observations (
  observation_id TEXT PRIMARY KEY,
  resource_id TEXT NOT NULL,
  environment_key TEXT,
  task_family TEXT,
  capability TEXT,
  assessment TEXT,
  confidence TEXT,
  evidence_type TEXT,
  configuration_json TEXT,
  metrics_json TEXT,
  notes TEXT,
  observed_at TEXT NOT NULL,
  source_event_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_resource_obs_task ON resource_observations(task_family);
CREATE INDEX IF NOT EXISTS idx_resource_obs_resource ON resource_observations(resource_id);

CREATE TABLE IF NOT EXISTS generic_observations (
  observation_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  object_id TEXT,
  environment_key TEXT,
  task_family TEXT,
  outcome TEXT,
  payload_json TEXT,
  observed_at TEXT NOT NULL,
  source_event_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_generic_kind ON generic_observations(kind);

CREATE TABLE IF NOT EXISTS retractions (
  target_event_id TEXT PRIMARY KEY,
  retraction_event_id TEXT NOT NULL,
  reason TEXT,
  retracted_at TEXT NOT NULL
);
"""


class AWAVault:
    def __init__(self, config: AWAConfig):
        self.config = config
        self.root = Path(os.path.expanduser(config.vault_root))
        self.events_root = self.root / "events"
        self.index_root = self.root / "index"
        self.meta_root = self.root / "meta"
        self.root.mkdir(parents=True, exist_ok=True)
        self.events_root.mkdir(parents=True, exist_ok=True)
        self.index_root.mkdir(parents=True, exist_ok=True)
        self.meta_root.mkdir(parents=True, exist_ok=True)
        cache_path = Path(os.path.expanduser(config.cache_db)) if config.cache_db else _cache_path_for(self.root)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path = cache_path
        self.conn = sqlite3.connect(str(cache_path), timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(CACHE_SCHEMA)
        row = self.conn.execute("SELECT value FROM meta WHERE key='cache_schema'").fetchone()
        if row and row[0] != CACHE_VERSION:
            # The cache is disposable: rebuild it rather than trust an older projection.
            self.rebuild_cache()
        self._stamp_meta()

    def _stamp_meta(self) -> None:
        self.conn.execute("INSERT INTO meta(key,value) VALUES('cache_schema',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (CACHE_VERSION,))
        self.conn.execute("INSERT INTO meta(key,value) VALUES('vault_root',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(self.root),))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- event store ----------
    def _event_path(self, event: Dict[str, Any]) -> Path:
        dt = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))
        etype = safe_slug(event["event_type"], max_len=40)
        rid = safe_slug(event.get("run_id"), "no-run", max_len=34)
        project = safe_slug(event.get("project_id"), "no-project", max_len=32)
        env = safe_slug(event.get("environment"), "unknown", max_len=28)
        filename = f"{event['event_id']}__{etype}__{rid}__{project}__{env}.json"
        return self.events_root / f"{dt.year:04d}" / f"{dt.month:02d}" / filename

    def write_event(
        self,
        event_type: str,
        *,
        run_id: Optional[str] = None,
        project_id: Optional[str] = None,
        task_family: Optional[str] = None,
        summary: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        event_id: Optional[str] = None,
        occurred_at: Optional[str] = None,
        environment: Optional[str] = None,
        device_id: Optional[str] = None,
        architect_version: str = VERSION,
    ) -> Dict[str, Any]:
        eid = event_id or new_ulid()
        event = {
            "schema_version": SCHEMA_VERSION,
            "event_id": eid,
            "occurred_at": occurred_at or now_iso(),
            "event_type": event_type,
            "architect_version": architect_version,
            "environment": environment or self.config.environment_id,
            "device_id": device_id or self.config.device_id,
            "run_id": run_id,
            "project_id": project_id,
            "task_family": normalize_token(task_family),
            "summary": (summary or "").strip()[:500],
            "payload": payload or {},
        }
        problems = validate_event(event)
        if problems:
            raise ValueError("invalid event: " + "; ".join(problems))
        path = self._event_path(event)
        atomic_write_json(path, event)
        self._ingest_file(path)
        return event

    def _ingest_file(self, path: Path) -> Optional[Dict[str, Any]]:
        if path.name.startswith(".tmp-") or path.suffix.lower() != ".json":
            return None
        rel = str(path.relative_to(self.root)).replace("\\", "/")
        if self.conn.execute("SELECT 1 FROM seen_files WHERE relpath=?", (rel,)).fetchone():
            return None
        try:
            event = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        required = {"event_id", "event_type", "occurred_at", "schema_version", "payload"}
        if not required.issubset(event):
            return None
        # Drive may permit duplicate filenames/objects. event_id is the semantic dedupe key.
        if self.conn.execute("SELECT 1 FROM events WHERE event_id=?", (event["event_id"],)).fetchone():
            stat = path.stat()
            self.conn.execute(
                "INSERT OR IGNORE INTO seen_files(relpath,event_id,size,mtime_ns,ingested_at) VALUES(?,?,?,?,?)",
                (rel, event["event_id"], stat.st_size, stat.st_mtime_ns, now_iso()),
            )
            self.conn.commit()
            return event
        self.conn.execute(
            """INSERT INTO events(event_id,schema_version,event_type,occurred_at,run_id,project_id,task_family,
               environment,device_id,summary,payload_json,architect_version,source_relpath) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                event["event_id"], event.get("schema_version", "1.0"), event["event_type"], event["occurred_at"],
                event.get("run_id"), event.get("project_id"), normalize_token(event.get("task_family")),
                event.get("environment"), event.get("device_id"), event.get("summary", ""),
                json.dumps(event.get("payload", {}), ensure_ascii=False, separators=(",", ":")),
                event.get("architect_version"), rel,
            ),
        )
        stat = path.stat()
        self.conn.execute(
            "INSERT INTO seen_files(relpath,event_id,size,mtime_ns,ingested_at) VALUES(?,?,?,?,?)",
            (rel, event["event_id"], stat.st_size, stat.st_mtime_ns, now_iso()),
        )
        self._project_event(event)
        self.conn.commit()
        return event

    def scan_new_events(self) -> int:
        count = 0
        if not self.events_root.exists():
            return 0
        # Sorted for determinism only: projection must not depend on arrival order.
        for path in sorted(self.events_root.rglob("*.json")):
            if path.name.startswith(".tmp-"):
                continue
            before = self.conn.total_changes
            self._ingest_file(path)
            if self.conn.total_changes > before:
                count += 1
        return count

    def rebuild_cache(self) -> int:
        self.conn.close()
        try:
            self.cache_path.unlink()
        except FileNotFoundError:
            pass
        self.conn = sqlite3.connect(str(self.cache_path), timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(CACHE_SCHEMA)
        self._stamp_meta()
        return self.scan_new_events()

    def _reproject_run(self, rid: str) -> None:
        """Derive mutable run state from every event of the run seen so far.

        Shared Vault events can arrive in any order (sync delay, another device,
        a cache rebuild), so the state must not depend on ingestion order.
        """
        if not self.conn.execute("SELECT 1 FROM run_state WHERE run_id=?", (rid,)).fetchone():
            return  # no run.started seen yet; it reprojects when it arrives
        recommended = actual = closed_at = None
        closed_payload: Dict[str, Any] = {}
        updated = None
        for r in self.conn.execute(
                "SELECT event_type,occurred_at,payload_json FROM events WHERE run_id=? "
                "AND event_id NOT IN (SELECT target_event_id FROM retractions) ORDER BY occurred_at,event_id", (rid,)):
            etype, ts = r["event_type"], r["occurred_at"]
            updated = ts if updated is None or ts > updated else updated
            if etype == "run.recommended":
                recommended = r["payload_json"]
            elif etype in {"run.execution", "run.rerouted"}:
                actual = r["payload_json"]
            elif etype == "run.closed":
                closed_at, closed_payload = ts, json.loads(r["payload_json"] or "{}")
        if closed_at:
            status = "CLOSED"
            outcome = str(closed_payload.get("outcome", "OUTCOME_UNKNOWN")).upper()
            if outcome not in ALLOWED_OUTCOMES:
                outcome = "OUTCOME_UNKNOWN"
        else:
            status, outcome = "OPEN", "PENDING"
        self.conn.execute(
            """UPDATE run_state SET status=?,outcome=?,ended_at=?,failure_mode=?,notes=?,recommended_json=?,actual_json=?,
               updated_at=COALESCE(?,updated_at) WHERE run_id=?""",
            (status, outcome, closed_at, closed_payload.get("failure_mode"), closed_payload.get("notes"),
             recommended, actual, updated, rid),
        )

    def _is_retracted(self, event_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM retractions WHERE target_event_id=?", (event_id,)).fetchone() is not None

    def _reproject_all(self) -> None:
        """Rebuild every projection from the event table, skipping retracted events.

        Called when a retraction arrives, so the result is the same whether the
        retraction is ingested before or after the event it retracts.
        """
        for table in ("run_state", "environment_profiles", "resource_observations", "generic_observations"):
            self.conn.execute(f"DELETE FROM {table}")
        rows = self.conn.execute(
            "SELECT * FROM events WHERE event_type != 'event.retracted' ORDER BY occurred_at,event_id").fetchall()
        for r in rows:
            self._project_event({
                "event_id": r["event_id"], "event_type": r["event_type"], "occurred_at": r["occurred_at"],
                "run_id": r["run_id"], "project_id": r["project_id"], "task_family": r["task_family"],
                "environment": r["environment"], "device_id": r["device_id"], "summary": r["summary"],
                "architect_version": r["architect_version"], "payload": json.loads(r["payload_json"] or "{}"),
            })

    def _project_event(self, event: Dict[str, Any]) -> None:
        etype = event["event_type"]
        payload = event.get("payload") or {}
        rid = event.get("run_id")
        ts = event["occurred_at"]
        if etype == "event.retracted":
            target = payload.get("target_event_id")
            if isinstance(target, str) and target and target != event["event_id"]:
                # Keep the earliest retraction of a target so the stored row does not depend on arrival order.
                self.conn.execute(
                    """INSERT INTO retractions(target_event_id,retraction_event_id,reason,retracted_at) VALUES(?,?,?,?)
                       ON CONFLICT(target_event_id) DO UPDATE SET retraction_event_id=excluded.retraction_event_id,
                       reason=excluded.reason,retracted_at=excluded.retracted_at
                       WHERE (excluded.retracted_at, excluded.retraction_event_id) < (retractions.retracted_at, retractions.retraction_event_id)""",
                    (target, event["event_id"], payload.get("reason"), ts),
                )
                self._reproject_all()
            return
        if self._is_retracted(event["event_id"]):
            return
        if etype == "run.started" and rid:
            desc = (event.get("summary") or payload.get("description") or event.get("task_family") or event.get("project_id") or "run").strip()
            self.conn.execute(
                """INSERT INTO run_state(run_id,project_id,task_family,description,environment,device_id,architect_version,
                   status,outcome,started_at,updated_at) VALUES(?,?,?,?,?,?,?,'OPEN','PENDING',?,?)
                   ON CONFLICT(run_id) DO UPDATE SET project_id=excluded.project_id,task_family=excluded.task_family,
                   description=excluded.description,environment=excluded.environment,device_id=excluded.device_id,
                   architect_version=excluded.architect_version,updated_at=excluded.updated_at""",
                (rid, event.get("project_id"), normalize_token(event.get("task_family")), desc, event.get("environment"),
                 event.get("device_id"), event.get("architect_version"), ts, ts),
            )
            self._reproject_run(rid)
        elif etype in {"run.recommended", "run.execution", "run.rerouted", "run.closed"} and rid:
            self._reproject_run(rid)
        elif etype == "environment.profile_published":
            env_id = str(payload.get("environment_id") or event.get("environment") or "unknown")
            dev_id = str(payload.get("device_id") or event.get("device_id") or "unknown")
            env_key = str(payload.get("environment_key") or f"{safe_slug(dev_id)}__{safe_slug(env_id)}")
            caps = payload.get("capabilities") or {}
            self.conn.execute(
                """INSERT INTO environment_profiles(environment_key,device_id,environment_id,session_id,capabilities_json,last_verified,source_event_id)
                   VALUES(?,?,?,?,?,?,?) ON CONFLICT(environment_key) DO UPDATE SET device_id=excluded.device_id,
                   environment_id=excluded.environment_id,session_id=excluded.session_id,capabilities_json=excluded.capabilities_json,
                   last_verified=excluded.last_verified,source_event_id=excluded.source_event_id
                   WHERE excluded.last_verified >= environment_profiles.last_verified""",
                (env_key, dev_id, env_id, payload.get("session_id"), json.dumps(caps, ensure_ascii=False, separators=(",", ":")),
                 payload.get("last_verified") or ts, event["event_id"]),
            )
        elif etype == "capability.observed":
            oid = str(payload.get("observation_id") or event["event_id"])
            self.conn.execute(
                """INSERT OR REPLACE INTO resource_observations(observation_id,resource_id,environment_key,task_family,capability,
                   assessment,confidence,evidence_type,configuration_json,metrics_json,notes,observed_at,source_event_id)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (oid, payload.get("resource_id") or "unknown", payload.get("environment_key"), normalize_token(payload.get("task_family") or event.get("task_family")),
                 normalize_token(payload.get("capability")), payload.get("assessment"), payload.get("confidence"), payload.get("evidence_type"),
                 json.dumps(payload.get("configuration") or {}, ensure_ascii=False, separators=(",", ":")),
                 json.dumps(payload.get("metrics") or {}, ensure_ascii=False, separators=(",", ":")), payload.get("notes"),
                 payload.get("observed_at") or ts, event["event_id"]),
            )
        elif etype in {"skill.observed", "pattern.observed"}:
            oid = str(payload.get("observation_id") or event["event_id"])
            kind = "skill" if etype.startswith("skill") else "pattern"
            object_id = payload.get("skill_id") if kind == "skill" else payload.get("pattern_id")
            self.conn.execute(
                """INSERT OR REPLACE INTO generic_observations(observation_id,kind,object_id,environment_key,task_family,outcome,payload_json,observed_at,source_event_id)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (oid, kind, object_id, payload.get("environment_key"), normalize_token(payload.get("task_family") or event.get("task_family")),
                 payload.get("outcome"), json.dumps(payload, ensure_ascii=False, separators=(",", ":")), payload.get("observed_at") or ts, event["event_id"]),
            )

    # ---------- high-level run API ----------
    def start_run(self, *, project_id: Optional[str], task_family: Optional[str], description: str,
                  parent_run_id: Optional[str] = None) -> Dict[str, Any]:
        description = (description or "").strip()
        if not description:
            raise ValueError("description is required")
        rid = f"R_{new_ulid()}"
        payload = {"description": description}
        if parent_run_id:
            payload["parent_run_id"] = parent_run_id
        event = self.write_event("run.started", run_id=rid, project_id=project_id, task_family=task_family,
                                 summary=description, payload=payload)
        return {"run_id": rid, "event_id": event["event_id"], "status": "OPEN", "outcome": "PENDING"}

    def recommend(self, run_id: str, recommendation: Dict[str, Any], summary: str = "routing recommendation") -> Dict[str, Any]:
        return self.write_event("run.recommended", run_id=run_id, summary=summary, payload=recommendation)

    def record_execution(self, run_id: str, actual: Dict[str, Any], summary: str = "actual execution") -> Dict[str, Any]:
        return self.write_event("run.execution", run_id=run_id, summary=summary, payload=actual)

    def reroute(self, run_id: str, details: Dict[str, Any], summary: str = "run rerouted") -> Dict[str, Any]:
        return self.write_event("run.rerouted", run_id=run_id, summary=summary, payload=details)

    def close_run(self, run_id: str, *, outcome: str, failure_mode: Optional[str] = None,
                  notes: Optional[str] = None, summary: str = "run closed") -> Dict[str, Any]:
        outcome = str(outcome).upper()
        if outcome not in ALLOWED_OUTCOMES:
            raise ValueError(f"invalid outcome: {outcome}; allowed={sorted(ALLOWED_OUTCOMES)}")
        return self.write_event("run.closed", run_id=run_id, summary=summary,
                                payload={"outcome": outcome, "failure_mode": failure_mode, "notes": notes})

    def pending(self, *, project_id: Optional[str] = None, task_family: Optional[str] = None,
                environment: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        self.scan_new_events()
        clauses = ["status='OPEN'"]
        params: List[Any] = []
        if project_id:
            clauses.append("lower(project_id)=lower(?)"); params.append(project_id)
        if task_family:
            clauses.append("lower(task_family)=lower(?)"); params.append(normalize_token(task_family))
        if environment:
            clauses.append("lower(environment)=lower(?)"); params.append(environment)
        sql = f"SELECT run_id,started_at,project_id,task_family,environment,device_id,description FROM run_state WHERE {' AND '.join(clauses)} ORDER BY started_at DESC LIMIT ?"
        params.append(limit)
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def close_latest(self, *, outcome: str, project_id: Optional[str] = None, task_family: Optional[str] = None,
                     environment: Optional[str] = None, failure_mode: Optional[str] = None, notes: Optional[str] = None) -> Dict[str, Any]:
        rows = self.pending(project_id=project_id, task_family=task_family, environment=environment, limit=1)
        if not rows:
            raise ValueError("no pending run matches the requested scope")
        rid = rows[0]["run_id"]
        self.close_run(rid, outcome=outcome, failure_mode=failure_mode, notes=notes)
        return {**rows[0], "status": "CLOSED", "outcome": outcome.upper()}

    # ---------- retractions ----------
    def retract(self, target_event_id: str, *, reason: str) -> Dict[str, Any]:
        """Exclude one event from every view by writing a new event; the original file is never touched."""
        reason = (reason or "").strip()
        if not reason:
            raise ValueError("a reason is required to retract an event")
        self.scan_new_events()
        row = self.conn.execute("SELECT event_type FROM events WHERE event_id=?", (target_event_id,)).fetchone()
        if not row:
            raise ValueError(f"event {target_event_id} is not in this Vault (or has not synced here yet): nothing retracted")
        if row["event_type"] == "event.retracted":
            raise ValueError("a retraction cannot be retracted")
        existing = self.conn.execute("SELECT * FROM retractions WHERE target_event_id=?", (target_event_id,)).fetchone()
        if existing:
            return {"already_retracted": True, **dict(existing)}
        event = self.write_event(
            "event.retracted", summary=f"retracted {row['event_type']} {target_event_id}: {reason}"[:500],
            payload={"target_event_id": target_event_id, "target_event_type": row["event_type"], "reason": reason[:1000]},
        )
        return {"already_retracted": False, "target_event_id": target_event_id, "target_event_type": row["event_type"],
                "retraction_event_id": event["event_id"], "reason": reason[:1000]}

    def retractions(self) -> List[Dict[str, Any]]:
        self.scan_new_events()
        rows = self.conn.execute(
            """SELECT r.target_event_id, e.event_type AS target_event_type, r.reason, r.retracted_at, r.retraction_event_id
               FROM retractions r LEFT JOIN events e ON e.event_id = r.target_event_id ORDER BY r.retracted_at""").fetchall()
        return [dict(r) for r in rows]

    # ---------- environment capability profiles ----------
    def publish_environment_profile(self, capabilities: Dict[str, Any], *, session_id: Optional[str] = None,
                                    last_verified: Optional[str] = None, summary: Optional[str] = None) -> Dict[str, Any]:
        payload = {
            "environment_key": self.config.environment_key,
            "device_id": self.config.device_id,
            "environment_id": self.config.environment_id,
            "session_id": session_id,
            "last_verified": last_verified or now_iso(),
            "capabilities": capabilities,
        }
        return self.write_event("environment.profile_published", summary=summary or f"capability profile {self.config.environment_key}", payload=payload)

    def environment_profiles(self) -> List[Dict[str, Any]]:
        self.scan_new_events()
        rows = self.conn.execute("SELECT * FROM environment_profiles ORDER BY last_verified DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r); d["capabilities"] = json.loads(d.pop("capabilities_json"))
            out.append(d)
        return out

    # ---------- learning observations ----------
    def observe_capability(self, *, resource_id: str, task_family: Optional[str], capability: str,
                           assessment: str, confidence: str, evidence_type: str,
                           configuration: Optional[Dict[str, Any]] = None,
                           metrics: Optional[Dict[str, Any]] = None,
                           notes: Optional[str] = None,
                           environment_key: Optional[str] = None,
                           applies_when: Optional[str] = None) -> Dict[str, Any]:
        payload = {
            "observation_id": f"O_{new_ulid()}",
            "resource_id": resource_id,
            "environment_key": environment_key or self.config.environment_key,
            "task_family": normalize_token(task_family),
            "capability": normalize_token(capability),
            "assessment": assessment,
            "confidence": confidence,
            "evidence_type": evidence_type,
            "configuration": configuration or {},
            "metrics": metrics or {},
            "notes": notes,
            "observed_at": now_iso(),
        }
        if applies_when:
            payload["applies_when"] = applies_when
        return self.write_event("capability.observed", task_family=task_family,
                                summary=f"{resource_id}: {capability}={assessment}", payload=payload)

    def _generic_payload(self, prefix: str, id_key: str, object_id: str, version: str, task_family: Optional[str],
                         outcome: str, metrics: Optional[Dict[str, Any]], notes: Optional[str],
                         environment_key: Optional[str], applies_when: Optional[str]) -> Dict[str, Any]:
        # The event header records who writes; environment_key names the environment the observation is about.
        payload = {"observation_id": f"{prefix}_{new_ulid()}", id_key: object_id, "version": version,
                   "environment_key": (environment_key or "").strip() or self.config.environment_key,
                   "task_family": normalize_token(task_family),
                   "outcome": outcome, "metrics": metrics or {}, "notes": notes, "observed_at": now_iso()}
        if applies_when:
            payload["applies_when"] = applies_when
        return payload

    def observe_skill(self, *, skill_id: str, version: str, task_family: Optional[str], outcome: str,
                      metrics: Optional[Dict[str, Any]] = None, notes: Optional[str] = None,
                      environment_key: Optional[str] = None, applies_when: Optional[str] = None) -> Dict[str, Any]:
        payload = self._generic_payload("SO", "skill_id", skill_id, version, task_family, outcome, metrics, notes,
                                        environment_key, applies_when)
        return self.write_event("skill.observed", task_family=task_family, summary=f"skill {skill_id} {outcome}", payload=payload)

    def observe_pattern(self, *, pattern_id: str, version: str, task_family: Optional[str], outcome: str,
                        metrics: Optional[Dict[str, Any]] = None, notes: Optional[str] = None,
                        environment_key: Optional[str] = None, applies_when: Optional[str] = None) -> Dict[str, Any]:
        payload = self._generic_payload("PO", "pattern_id", pattern_id, version, task_family, outcome, metrics, notes,
                                        environment_key, applies_when)
        return self.write_event("pattern.observed", task_family=task_family, summary=f"pattern {pattern_id} {outcome}", payload=payload)

    # ---------- reading observations back ----------
    @staticmethod
    def _lesson_fields(payload: Dict[str, Any]) -> Dict[str, Any]:
        lesson = parse_lesson_notes(payload.get("notes"))
        return {"applies_when": payload.get("applies_when") or lesson.get("applies_when"),
                "lesson": lesson, "notes": payload.get("notes")}

    def _env_filter(self, column: str, environment_key: Optional[str], clauses: List[str], params: List[Any]) -> None:
        if environment_key:
            clauses.append(f"lower({column})=lower(?)"); params.append(environment_key)

    def resource_observations(self, *, task_family: Optional[str] = None, capability: Optional[str] = None,
                              environment_key: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
        clauses, params = ["1=1"], []  # type: List[str], List[Any]
        if task_family:
            clauses.append("o.task_family=?"); params.append(normalize_token(task_family))
        if capability:
            clauses.append("o.capability=?"); params.append(normalize_token(capability))
        self._env_filter("o.environment_key", environment_key, clauses, params)
        rows = self.conn.execute(
            f"""SELECT o.resource_id,o.environment_key,o.task_family,o.capability,o.assessment,o.confidence,o.evidence_type,
                       o.observed_at,o.configuration_json,o.metrics_json,o.source_event_id,
                       e.payload_json AS event_payload,e.environment AS recorded_environment,e.device_id AS recorded_device
                FROM resource_observations o LEFT JOIN events e ON e.event_id=o.source_event_id
                WHERE {' AND '.join(clauses)} ORDER BY o.observed_at DESC, o.observation_id DESC LIMIT ?""",
            (*params, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            payload = json.loads(d.pop("event_payload") or "{}")
            d["configuration"] = json.loads(d.pop("configuration_json") or "{}")
            d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
            d["recorded_by"] = {"environment": d.pop("recorded_environment"), "device_id": d.pop("recorded_device")}
            d.update(self._lesson_fields(payload))
            out.append(d)
        return out

    def generic_observations(self, kind: str, *, task_family: Optional[str] = None,
                             environment_key: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
        """Pattern or skill observations still in effect (retracted ones are never projected)."""
        clauses, params = ["g.kind=?"], [kind]  # type: List[str], List[Any]
        if task_family:
            clauses.append("g.task_family=?"); params.append(normalize_token(task_family))
        self._env_filter("g.environment_key", environment_key, clauses, params)
        rows = self.conn.execute(
            f"""SELECT g.observation_id,g.object_id,g.environment_key,g.task_family,g.outcome,g.payload_json,g.observed_at,
                       g.source_event_id,e.environment AS recorded_environment,e.device_id AS recorded_device
                FROM generic_observations g LEFT JOIN events e ON e.event_id=g.source_event_id
                WHERE {' AND '.join(clauses)} ORDER BY g.observed_at DESC, g.observation_id DESC LIMIT ?""",
            (*params, limit)).fetchall()
        out = []
        for r in rows:
            payload = json.loads(r["payload_json"] or "{}")
            item = {"kind": kind, f"{kind}_id": r["object_id"], "version": payload.get("version"),
                    "outcome": r["outcome"], "environment_key": r["environment_key"], "task_family": r["task_family"],
                    "metrics": payload.get("metrics") or {}, "observed_at": r["observed_at"],
                    "observation_id": r["observation_id"], "source_event_id": r["source_event_id"],
                    "recorded_by": {"environment": r["recorded_environment"], "device_id": r["recorded_device"]}}
            item.update(self._lesson_fields(payload))
            out.append(item)
        return out

    # ---------- compact views ----------
    def _atomic_index(self, name: str, data: Any) -> Path:
        path = self.index_root / name
        atomic_write_json(path, data, replace_existing=True)
        return path

    def compact(self, recent_limit: int = 100) -> Dict[str, Any]:
        new_count = self.scan_new_events()
        pending = self.pending(limit=1000)
        recent = [dict(r) for r in self.conn.execute(
            "SELECT run_id,project_id,task_family,environment,device_id,description,status,outcome,started_at,ended_at,updated_at,failure_mode,notes FROM run_state ORDER BY updated_at DESC LIMIT ?",
            (recent_limit,)).fetchall()]
        envs = self.environment_profiles()
        # Compact views: latest 200 observations each, deliberately not a giant registry dump.
        caps = self.resource_observations(limit=200)
        lessons = self.generic_observations("pattern", limit=200) + self.generic_observations("skill", limit=200)
        paths = {
            "pending": str(self._atomic_index("pending.json", pending)),
            "recent_runs": str(self._atomic_index("recent-runs.json", recent)),
            "environments": str(self._atomic_index("environments.json", envs)),
            "capabilities": str(self._atomic_index("capability-view.json", caps)),
            "patterns": str(self._atomic_index("patterns.json", lessons)),
        }
        meta = {"schema_version": "0.4", "generated_at": now_iso(), "new_events_ingested": new_count,
                "event_count": self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                "run_count": self.conn.execute("SELECT COUNT(*) FROM run_state").fetchone()[0],
                "retracted_count": self.conn.execute("SELECT COUNT(*) FROM retractions").fetchone()[0],
                "indexes": sorted(Path(v).name for v in paths.values())}
        self._atomic_index("manifest.json", meta)
        return {"ok": True, "meta": meta, "paths": paths}

    def query_context(self, *, task_family: Optional[str] = None, capability: Optional[str] = None,
                      current_environment_only: bool = False, environment_key: Optional[str] = None,
                      limit: int = 5) -> Dict[str, Any]:
        """Compact evidence for a decision.

        Observations are filtered by the environment they apply to: ``environment_key``
        when given, otherwise the current environment when ``current_environment_only``
        is set. Runs are filtered by the environment that ran them.
        """
        self.scan_new_events()
        tf = normalize_token(task_family)
        run_clauses = ["1=1"]; run_params: List[Any] = []
        if tf:
            run_clauses.append("task_family=?"); run_params.append(tf)
        if current_environment_only:
            run_clauses.append("lower(environment)=lower(?)"); run_params.append(self.config.environment_id)
        runs = [dict(r) for r in self.conn.execute(
            f"SELECT run_id,project_id,task_family,environment,device_id,description,outcome,failure_mode,notes,updated_at FROM run_state WHERE {' AND '.join(run_clauses)} ORDER BY updated_at DESC LIMIT ?",
            (*run_params, limit)).fetchall()]
        obs_env = environment_key or (self.config.environment_key if current_environment_only else None)
        observations = self.resource_observations(task_family=tf, capability=capability, environment_key=obs_env, limit=limit)
        patterns = self.generic_observations("pattern", task_family=tf, environment_key=obs_env, limit=limit)
        skills = self.generic_observations("skill", task_family=tf, environment_key=obs_env, limit=limit)
        current_key = self.config.environment_key
        row = self.conn.execute("SELECT * FROM environment_profiles WHERE environment_key=?", (current_key,)).fetchone()
        current_profile = None
        if row:
            current_profile = dict(row); current_profile["capabilities"] = json.loads(current_profile.pop("capabilities_json"))
        alternates = []
        for e in self.environment_profiles():
            if e["environment_key"] != current_key:
                alternates.append(e)
            if len(alternates) >= limit:
                break
        return {
            "current_environment": current_profile,
            "relevant_runs": runs,
            "resource_observations": observations,
            "pattern_observations": patterns,
            "skill_observations": skills,
            "known_alternate_environments": alternates,
        }

    def _identity_hint(self) -> Dict[str, Any]:
        hint = host_environment_hint()
        if not hint:
            return {"host_hint": None}
        out: Dict[str, Any] = {"host_hint": hint}
        suggested = hint["suggested_environment_id"]
        if suggested and suggested != self.config.environment_id:
            out["identity_note"] = (f"environment_id is '{self.config.environment_id}' but the host looks like '{suggested}'; "
                                    f"if this is {suggested}, pass --environment-id {suggested} or set AWA_ENVIRONMENT_ID")
        return out

    def status(self) -> Dict[str, Any]:
        self.scan_new_events()
        return {
            "version": VERSION,
            "mode": self.config.mode,
            "shared_provider": self.config.shared_provider,
            "vault_root": str(self.root),
            "cache_db": str(self.cache_path),
            "device_id": self.config.device_id,
            "environment_id": self.config.environment_id,
            "environment_key": self.config.environment_key,
            "identity_source": self.config.identity_source or {"environment_id": "config", "device_id": "config"},
            **self._identity_hint(),
            "events": self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
            "runs": self.conn.execute("SELECT COUNT(*) FROM run_state").fetchone()[0],
            "pending": self.conn.execute("SELECT COUNT(*) FROM run_state WHERE status='OPEN'").fetchone()[0],
            "retracted": self.conn.execute("SELECT COUNT(*) FROM retractions").fetchone()[0],
        }


def detect_local_capabilities() -> Dict[str, Any]:
    def run_tool(cmd: str, args: List[str]) -> Dict[str, Any]:
        """A tool counts as AVAILABLE only if it ran in this session, not merely because it is installed."""
        exe = shutil.which(cmd)
        if not exe:
            return {"status": "UNAVAILABLE", "evidence": "not_found"}
        try:
            p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=4)
        except Exception as exc:
            return {"status": "UNAVAILABLE", "evidence": "installed_not_runnable", "note": type(exc).__name__}
        out = (p.stdout or p.stderr).strip().splitlines()
        if p.returncode != 0:
            return {"status": "UNAVAILABLE", "evidence": "installed_not_runnable", "note": f"exit {p.returncode}"}
        return {"status": "AVAILABLE", "evidence": "tested", "value": out[0][:180] if out else None}

    caps: Dict[str, Any] = {
        "os": {"status": "AVAILABLE", "evidence": "tested", "value": platform.platform()},
        "python": {"status": "AVAILABLE", "evidence": "tested", "value": platform.python_version()},
        "shell": {"status": "AVAILABLE", "evidence": "tested"},
        "git": run_tool("git", ["--version"]),
    }
    return caps
