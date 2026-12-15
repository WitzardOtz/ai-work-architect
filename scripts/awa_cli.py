#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

from awa_vault import (AWAConfig, AWAVault, ENV_CONFIG_PATH, ENV_DEVICE_ID, ENV_ENVIRONMENT_ID, IsolationViolationError,
                       ReadOnlyVaultReader, VERSION, _cache_path_for, _ensure_within_perimeter,
                       _inspect_existing_config_isolation, _is_within_dir,
                       check_event_file, default_config_path, default_global_home, default_local_vault,
                       detect_local_capabilities, resolve_isolated_root)


READ_ONLY_ALLOWED_COMMANDS = frozenset({"status", "pending", "env-list", "retracted", "query-context", "validate-event"})


def emit(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True))


def parse_json_arg(value: str | None) -> Dict[str, Any]:
    if not value:
        return {}
    p = Path(value)
    try:
        is_file = p.exists()
    except (OSError, ValueError):
        # Inline JSON longer than the OS file-name limit (Linux/macOS) is not a path.
        is_file = False
    if is_file:
        return json.loads(p.read_text(encoding="utf-8"))
    return json.loads(value)


def load_config(path: str | None, *, isolated_root: Path | None = None) -> AWAConfig:
    return AWAConfig.load(Path(path) if path else None, isolated_root=isolated_root)


def _common_flag_parser(*, include_identity: bool, include_vault: bool = True) -> argparse.ArgumentParser:
    cp = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    cp.add_argument("--config", dest="sub_config", help="Path to AWA config.json")
    cp.add_argument("--isolated-root", dest="sub_isolated_root",
                    help="Perimeter directory: all configs, Vault, events, indexes, and SQLite cache must stay inside")
    cp.add_argument("--read-only", dest="sub_read_only", action="store_true",
                    help="Consult the Vault in pure read-only mode (zero directory/SQLite/WAL writes)")
    if include_vault:
        cp.add_argument("--vault", dest="sub_vault_path",
                        help="Explicit Vault root path (overrides config vault_root within active perimeter)")
    cp.add_argument("--index-only", dest="sub_index_only", action="store_true",
                    help="In --read-only mode, read index/*.json only (reports PARTIAL_INDEX_ONLY)")
    cp.add_argument("--allow-degraded", dest="sub_allow_degraded", action="store_true",
                    help="Return structured UNAVAILABLE persistence diagnostic when isolated/target config is missing or invalid instead of exiting 2")
    if include_identity:
        cp.add_argument("--environment-id", dest="sub_override_environment_id",
                        help=f"Environment that records events in this call, instead of the configured one "
                             f"(also {ENV_ENVIRONMENT_ID}); the configuration file is not changed")
        cp.add_argument("--device-id", dest="sub_override_device_id",
                        help=f"Device that records events in this call, instead of the configured one "
                             f"(also {ENV_DEVICE_ID}); the configuration file is not changed")
    return cp


def _merge_cli_flags(args: argparse.Namespace) -> Path | None:
    """Merge pre- and post-subcommand options strictly so post-flags cannot weaken isolation or read-only."""
    args.read_only = bool(getattr(args, "read_only", False) or getattr(args, "sub_read_only", False))
    args.index_only = bool(getattr(args, "index_only", False) or getattr(args, "sub_index_only", False))
    args.allow_degraded = bool(getattr(args, "allow_degraded", False) or getattr(args, "sub_allow_degraded", False))

    for pre_k, sub_k, label in (
        ("config", "sub_config", "--config"),
        ("vault_path", "sub_vault_path", "--vault"),
        ("override_environment_id", "sub_override_environment_id", "--environment-id"),
        ("override_device_id", "sub_override_device_id", "--device-id"),
    ):
        v1 = getattr(args, pre_k, None)
        v2 = getattr(args, sub_k, None)
        if v1 is not None and v2 is not None:
            norm1 = str(Path(os.path.expanduser(v1)).resolve()) if label in {"--config", "--vault"} else str(v1).strip()
            norm2 = str(Path(os.path.expanduser(v2)).resolve()) if label in {"--config", "--vault"} else str(v2).strip()
            if norm1 != norm2:
                raise ValueError(f"conflicting {label} options specified before and after subcommand")
        if v1 is None and v2 is not None:
            setattr(args, pre_k, v2)

    active_iso = resolve_isolated_root(cli_isolated_root=getattr(args, "isolated_root", None))
    sub_iso = getattr(args, "sub_isolated_root", None)
    if sub_iso is not None:
        sub_p = Path(os.path.expanduser(str(sub_iso))).resolve()
        if active_iso is not None and not _is_within_dir(sub_p, active_iso):
            raise IsolationViolationError(
                f"subcommand --isolated-root ({sub_p}) cannot widen outer perimeter ({active_iso})"
            )
        active_iso = resolve_isolated_root(cli_isolated_root=sub_iso)
    return active_iso


def _build_r1_kwargs(args: argparse.Namespace) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if getattr(args, "technical_verification", None):
        out["technical_verification"] = parse_json_arg(args.technical_verification)
    if getattr(args, "execution_status", None):
        out["execution_status"] = args.execution_status
    if getattr(args, "delivery_status", None):
        out["delivery_status"] = args.delivery_status
    if getattr(args, "delivery_id", None):
        out["delivery_id"] = args.delivery_id
    if getattr(args, "rectify_reason", None):
        out["rectification"] = {"reason": str(args.rectify_reason)}
    if getattr(args, "behavioral_signals", None):
        out["behavioral_signals"] = [s.strip() for s in str(args.behavioral_signals).split(",") if s.strip()]
    acc: Dict[str, Any] = {}
    if getattr(args, "acceptance_provenance", None):
        acc["provenance"] = args.acceptance_provenance
    if getattr(args, "attested_by", None):
        acc["attested_by"] = args.attested_by
    if getattr(args, "provenance_limitation", None):
        acc["provenance_limitation"] = args.provenance_limitation
    if getattr(args, "source_ref", None):
        acc["source_ref"] = args.source_ref
    if getattr(args, "target_run_id", None):
        acc["target_run_id"] = args.target_run_id
    if getattr(args, "delivery_id", None) and acc:
        acc["delivery_id"] = args.delivery_id
    if getattr(args, "actor_type", None):
        acc["actor_type"] = args.actor_type
    if getattr(args, "confirmed_after_delivery", False):
        acc["confirmed_after_delivery"] = True
    if getattr(args, "pertinent_to_result", False):
        acc["pertinent_to_result"] = True
    if getattr(args, "prior_correction_required", False):
        acc["prior_correction_required"] = True
    if acc:
        out["acceptance"] = acc
    return out


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=f"AI Work Architect CLI v{VERSION}")
    p.add_argument("--version", action="version", version=f"awa {VERSION}")
    p.add_argument("--config", help="Path to AWA config.json")
    p.add_argument("--isolated-root", dest="isolated_root",
                   help="Perimeter directory: all configs, Vault, events, indexes, and SQLite cache must stay inside")
    p.add_argument("--environment-id", dest="override_environment_id",
                   help=f"Environment that records events in this call, instead of the configured one "
                        f"(also {ENV_ENVIRONMENT_ID}); the configuration file is not changed")
    p.add_argument("--device-id", dest="override_device_id",
                   help=f"Device that records events in this call, instead of the configured one "
                        f"(also {ENV_DEVICE_ID}); the configuration file is not changed")
    p.add_argument("--read-only", action="store_true",
                   help="Consult the Vault in pure read-only mode (zero directory/SQLite/WAL writes)")
    p.add_argument("--vault", dest="vault_path",
                   help="Explicit Vault root path (used with --read-only even without config.json)")
    p.add_argument("--index-only", action="store_true",
                   help="In --read-only mode, read index/*.json only (reports PARTIAL_INDEX_ONLY)")
    p.add_argument("--allow-degraded", action="store_true",
                   help="Allow structured persistence-unavailable diagnostics without global fallback")

    common_id = [_common_flag_parser(include_identity=True, include_vault=True)]
    common_init = [_common_flag_parser(include_identity=False, include_vault=False)]
    common_ro = [_common_flag_parser(include_identity=False, include_vault=True)]
    sub = p.add_subparsers(dest="cmd", required=True)

    x = sub.add_parser("init-local", parents=common_init, help="Initialize single-device local persistence")
    x.add_argument("--device-id", required=True)
    x.add_argument("--environment-id", required=True)
    x.add_argument("--vault", default=None)
    x.add_argument("--cache-db", dest="cache_db", help="Explicit SQLite cache path")

    x = sub.add_parser("init-shared", parents=common_init, help="Initialize a shared Google Drive-backed AWA Vault")
    x.add_argument("--device-id", required=True)
    x.add_argument("--environment-id", required=True)
    x.add_argument("--vault", required=True, help="Local path to the Google Drive-synced AWA folder")
    x.add_argument("--provider", default="GOOGLE_DRIVE")
    x.add_argument("--cache-db", dest="cache_db", help="Explicit SQLite cache path")

    sub.add_parser("status", parents=common_id)
    sub.add_parser("compact", parents=common_id)
    sub.add_parser("rebuild-cache", parents=common_id)

    x = sub.add_parser("probe", parents=common_id, help="Publish current local environment capability profile")
    x.add_argument("--extra", help="JSON object or JSON file merged into detected capabilities")
    x.add_argument("--session-id")

    sub.add_parser("env-list", parents=common_id)

    x = sub.add_parser("run-start", parents=common_id)
    x.add_argument("--project-id")
    x.add_argument("--task-family")
    x.add_argument("--description", required=True)
    x.add_argument("--parent-run-id")

    x = sub.add_parser("run-recommend", parents=common_id)
    x.add_argument("run_id")
    x.add_argument("--json", required=True, help="JSON object or file")
    x.add_argument("--summary", default="routing recommendation")

    x = sub.add_parser("run-execution", parents=common_id)
    x.add_argument("run_id")
    x.add_argument("--json", required=True)
    x.add_argument("--summary", default="actual execution")

    x = sub.add_parser("run-reroute", parents=common_id)
    x.add_argument("run_id")
    x.add_argument("--json", required=True)
    x.add_argument("--summary", default="run rerouted")

    x = sub.add_parser("run-close", parents=common_id)
    x.add_argument("run_id")
    x.add_argument("--outcome", required=True)
    x.add_argument("--failure-mode")
    x.add_argument("--notes")
    x.add_argument("--technical-verification")
    x.add_argument("--execution-status")
    x.add_argument("--delivery-status")
    x.add_argument("--delivery-id")
    x.add_argument("--rectify-reason")
    x.add_argument("--behavioral-signals")
    x.add_argument("--acceptance-provenance")
    x.add_argument("--attested-by")
    x.add_argument("--source-ref")
    x.add_argument("--target-run-id")
    x.add_argument("--actor-type")
    x.add_argument("--provenance-limitation")
    x.add_argument("--confirmed-after-delivery", action="store_true")
    x.add_argument("--pertinent-to-result", action="store_true")
    x.add_argument("--prior-correction-required", action="store_true")

    x = sub.add_parser("record-feedback", parents=common_id, help="Append subsequent human or behavioral feedback immutably")
    x.add_argument("run_id")
    x.add_argument("--outcome")
    x.add_argument("--failure-mode")
    x.add_argument("--notes")
    x.add_argument("--technical-verification")
    x.add_argument("--execution-status")
    x.add_argument("--delivery-status")
    x.add_argument("--delivery-id")
    x.add_argument("--rectify-reason")
    x.add_argument("--behavioral-signals")
    x.add_argument("--scope-extension", action="store_true")
    x.add_argument("--acceptance-provenance")
    x.add_argument("--attested-by")
    x.add_argument("--source-ref")
    x.add_argument("--target-run-id")
    x.add_argument("--actor-type")
    x.add_argument("--provenance-limitation")
    x.add_argument("--confirmed-after-delivery", action="store_true")
    x.add_argument("--pertinent-to-result", action="store_true")
    x.add_argument("--prior-correction-required", action="store_true")

    x = sub.add_parser("pending", parents=common_id)
    x.add_argument("--project-id")
    x.add_argument("--task-family")
    x.add_argument("--environment")
    x.add_argument("--limit", type=int, default=20)

    x = sub.add_parser("close-latest", parents=common_id)
    x.add_argument("--outcome", required=True)
    x.add_argument("--project-id")
    x.add_argument("--task-family")
    x.add_argument("--environment")
    x.add_argument("--failure-mode")
    x.add_argument("--notes")
    x.add_argument("--technical-verification")
    x.add_argument("--execution-status")
    x.add_argument("--delivery-status")
    x.add_argument("--delivery-id")
    x.add_argument("--rectify-reason")
    x.add_argument("--behavioral-signals")
    x.add_argument("--acceptance-provenance")
    x.add_argument("--attested-by")
    x.add_argument("--source-ref")
    x.add_argument("--target-run-id")
    x.add_argument("--actor-type")
    x.add_argument("--provenance-limitation")
    x.add_argument("--confirmed-after-delivery", action="store_true")
    x.add_argument("--pertinent-to-result", action="store_true")
    x.add_argument("--prior-correction-required", action="store_true")

    x = sub.add_parser("observe-capability", parents=common_id)
    x.add_argument("--resource-id", required=True)
    x.add_argument("--task-family")
    x.add_argument("--capability", required=True)
    x.add_argument("--assessment", required=True)
    x.add_argument("--confidence", required=True)
    x.add_argument("--evidence-type", required=True)
    x.add_argument("--configuration")
    x.add_argument("--metrics")
    x.add_argument("--notes")
    x.add_argument("--environment-key", help="Environment the observation applies to (default: this environment)")
    x.add_argument("--applies-when", help="Conditions under which the observation holds")

    x = sub.add_parser("observe-skill", parents=common_id)
    x.add_argument("--skill-id", required=True)
    x.add_argument("--version", required=True)
    x.add_argument("--task-family")
    x.add_argument("--outcome", required=True)
    x.add_argument("--metrics")
    x.add_argument("--notes")
    x.add_argument("--environment-key", help="Environment the observation applies to (default: this environment)")
    x.add_argument("--applies-when", help="Conditions under which the observation holds")
    x.add_argument("--technical-verification")
    x.add_argument("--behavioral-signals")
    x.add_argument("--acceptance-provenance")
    x.add_argument("--attested-by")
    x.add_argument("--source-ref")
    x.add_argument("--actor-type")
    x.add_argument("--provenance-limitation")
    x.add_argument("--confirmed-after-delivery", action="store_true")
    x.add_argument("--pertinent-to-result", action="store_true")

    x = sub.add_parser("observe-pattern", parents=common_id)
    x.add_argument("--pattern-id", required=True)
    x.add_argument("--version", required=True)
    x.add_argument("--task-family")
    x.add_argument("--outcome", required=True)
    x.add_argument("--metrics")
    x.add_argument("--notes")
    x.add_argument("--environment-key", help="Environment the observation applies to (default: this environment)")
    x.add_argument("--applies-when", help="Conditions under which the observation holds")
    x.add_argument("--technical-verification")
    x.add_argument("--behavioral-signals")
    x.add_argument("--acceptance-provenance")
    x.add_argument("--attested-by")
    x.add_argument("--source-ref")
    x.add_argument("--actor-type")
    x.add_argument("--provenance-limitation")
    x.add_argument("--confirmed-after-delivery", action="store_true")
    x.add_argument("--pertinent-to-result", action="store_true")

    x = sub.add_parser("retract", parents=common_id, help="Exclude one event from every view by writing a retraction event")
    x.add_argument("event_id", help="event_id (ULID) of the event to retract")
    x.add_argument("--reason", required=True)

    sub.add_parser("retracted", parents=common_id, help="List retracted events")

    x = sub.add_parser("validate-event", parents=common_ro, help="Check event files against the event schema; needs no configuration")
    x.add_argument("files", nargs="+")

    x = sub.add_parser("query-context", parents=common_id)
    x.add_argument("--task-family")
    x.add_argument("--capability")
    x.add_argument("--current-environment-only", action="store_true")
    x.add_argument("--environment-key", help="Only observations that apply to this environment key")
    x.add_argument("--query", help="Free-text filter for cross-cutting environment lessons")
    x.add_argument("--include-device", action="store_true", help="Include lessons from other environments on this device")
    x.add_argument("--full-profiles", action="store_true", help="Return full JSON for known_alternate_environments")
    x.add_argument("--include-superseded", action="store_true", help="Include superseded/obsolete/stale lessons in environment_lessons")
    x.add_argument("--limit", type=int, default=5)
    return p


def fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(2)


def main() -> None:
    args = parser().parse_args()
    try:
        run(args)
    except IsolationViolationError as exc:
        fail(str(exc))
    except FileNotFoundError as exc:
        fail(str(exc))
    except json.JSONDecodeError as exc:
        fail(f"invalid JSON input: {exc}")
    except ValueError as exc:
        fail(str(exc))


def _emit_degraded(cmd: str, exc: Exception, *, isolated_root: Path | None) -> None:
    emit({
        "ok": False,
        "command": cmd,
        "degraded_mode": True,
        "persistence_status": "UNAVAILABLE",
        "fallback_to_global": False,
        "can_continue_without_persistence": True,
        "isolation_mode": "ISOLATED" if isolated_root is not None else "ORDINARY",
        "isolated_root": str(isolated_root) if isolated_root is not None else None,
        "sqlite_touched": False,
        "error": str(exc),
    })


def run(args: argparse.Namespace) -> None:
    active_iso = _merge_cli_flags(args)
    if args.read_only and args.cmd not in READ_ONLY_ALLOWED_COMMANDS:
        raise ValueError(f"command '{args.cmd}' cannot execute in --read-only mode (no writes permitted)")
    raw_cfg_arg = getattr(args, "config", None)
    cfg_path = Path(os.path.expanduser(raw_cfg_arg)).resolve() if raw_cfg_arg else default_config_path(isolated_root=active_iso)
    if active_iso is not None and raw_cfg_arg:
        _ensure_within_perimeter(cfg_path, active_iso, "config_path")

    if args.cmd == "validate-event":
        results = [check_event_file(Path(f)) for f in args.files]
        emit(results if len(results) > 1 else results[0])
        if not all(r["valid"] for r in results):
            raise SystemExit(1)
        return

    if args.cmd in {"init-local", "init-shared"}:
        if getattr(args, "override_environment_id", None) or getattr(args, "override_device_id", None):
            raise ValueError(f"{args.cmd} sets the identity with its own --device-id and --environment-id "
                             "placed after the command name")
        eff_iso = _inspect_existing_config_isolation(cfg_path, active_iso=active_iso)
        mode = "LOCAL" if args.cmd == "init-local" else "SHARED_GOOGLE_DRIVE"
        raw_vault = args.vault if args.vault is not None else default_local_vault(isolated_root=eff_iso, config_path=cfg_path)
        vault_abs = Path(os.path.expanduser(str(raw_vault))).resolve()
        _ensure_within_perimeter(vault_abs, eff_iso, "vault_root")
        raw_cache = getattr(args, "cache_db", None)
        if raw_cache is not None:
            cache_abs = str(_ensure_within_perimeter(Path(os.path.expanduser(str(raw_cache))).resolve(), eff_iso, "cache_db"))
        elif eff_iso is not None or not _is_within_dir(cfg_path, default_global_home()):
            cache_abs = str(_cache_path_for(vault_abs, isolated_root=eff_iso, config_path=cfg_path))
        else:
            cache_abs = None
        cfg = AWAConfig(
            mode=mode,
            vault_root=str(vault_abs),
            device_id=args.device_id,
            environment_id=args.environment_id,
            config_path=cfg_path,
            cache_db=cache_abs,
            shared_provider=None if mode == "LOCAL" else args.provider,
            isolated_root=str(eff_iso) if eff_iso is not None else None,
        )
        cfg.save()
        v = AWAVault(cfg)
        try:
            # Every environment gets an initial local capability profile.
            v.publish_environment_profile(detect_local_capabilities(), summary=f"initial profile {cfg.environment_key}")
            v.compact()
            emit({"initialized": True, **v.status(), "config": str(cfg_path)})
        finally:
            v.close()
        return

    allow_degraded = bool(getattr(args, "allow_degraded", False))
    degradable_cmds = {"status", "pending", "env-list", "retracted", "query-context"}

    if args.read_only:
        explicit_cfg_selected = bool(raw_cfg_arg) or ((ENV_CONFIG_PATH in os.environ) and cfg_path.exists())
        eff_iso_for_diag = active_iso
        try:
            if getattr(args, "vault_path", None):
                env_override = getattr(args, "override_environment_id", None)
                dev_override = getattr(args, "override_device_id", None)
                if env_override is not None and not str(env_override).strip():
                    raise ValueError("environment_id override is empty (option)")
                if dev_override is not None and not str(dev_override).strip():
                    raise ValueError("device_id override is empty (option)")
                if explicit_cfg_selected:
                    cfg = load_config(str(cfg_path), isolated_root=active_iso).with_identity_overrides(
                        environment_id=env_override,
                        device_id=dev_override,
                    )
                    eff_iso = resolve_isolated_root(
                        cli_isolated_root=active_iso,
                        cfg_isolated_root=cfg.isolated_root,
                    )
                    eff_iso_for_diag = eff_iso
                    reader = ReadOnlyVaultReader(
                        vault_root=Path(args.vault_path),
                        device_id=cfg.device_id,
                        environment_id=cfg.environment_id,
                        index_only=bool(getattr(args, "index_only", False)),
                        identity_source=cfg.identity_source,
                        mode=cfg.mode,
                        shared_provider=cfg.shared_provider,
                        isolated_root=eff_iso,
                        config_path=cfg.config_path,
                    )
                else:
                    env_id = env_override or os.environ.get(ENV_ENVIRONMENT_ID) or "readonly"
                    dev_id = dev_override or os.environ.get(ENV_DEVICE_ID) or "local"
                    reader = ReadOnlyVaultReader(
                        vault_root=Path(args.vault_path),
                        device_id=str(dev_id).strip(),
                        environment_id=str(env_id).strip(),
                        index_only=bool(getattr(args, "index_only", False)),
                        identity_source={"environment_id": "cli" if env_override else "default",
                                         "device_id": "cli" if dev_override else "default"},
                        mode="READ_ONLY_PATH",
                        isolated_root=active_iso,
                        config_path=None,
                    )
            else:
                cfg = load_config(str(cfg_path), isolated_root=active_iso).with_identity_overrides(
                    environment_id=getattr(args, "override_environment_id", None),
                    device_id=getattr(args, "override_device_id", None),
                )
                eff_iso_for_diag = cfg.effective_isolated_root() or active_iso
                reader = ReadOnlyVaultReader(
                    vault_root=Path(cfg.vault_root),
                    device_id=cfg.device_id,
                    environment_id=cfg.environment_id,
                    index_only=bool(getattr(args, "index_only", False)),
                    identity_source=cfg.identity_source,
                    mode=cfg.mode,
                    shared_provider=cfg.shared_provider,
                    isolated_root=eff_iso_for_diag,
                    config_path=cfg.config_path,
                )
            if args.cmd == "status":
                emit(reader.status())
            elif args.cmd == "env-list":
                emit(reader.environment_profiles())
            elif args.cmd == "pending":
                emit(reader.pending(project_id=args.project_id, task_family=args.task_family, environment=args.environment, limit=args.limit))
            elif args.cmd == "retracted":
                emit(reader.retractions())
            elif args.cmd == "query-context":
                emit(reader.query_context(
                    task_family=args.task_family, capability=args.capability,
                    current_environment_only=args.current_environment_only,
                    environment_key=args.environment_key, limit=args.limit,
                    query=args.query, include_device=args.include_device,
                    full_profiles=args.full_profiles,
                    include_superseded=args.include_superseded,
                ))
        except IsolationViolationError:
            raise
        except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            if allow_degraded:
                _emit_degraded(args.cmd, exc, isolated_root=eff_iso_for_diag)
                return
            raise
        return

    try:
        cfg = load_config(str(cfg_path), isolated_root=active_iso).with_identity_overrides(
            environment_id=getattr(args, "override_environment_id", None),
            device_id=getattr(args, "override_device_id", None),
        )
        if getattr(args, "vault_path", None):
            eff_iso = cfg.effective_isolated_root() or active_iso
            vpath = _ensure_within_perimeter(Path(os.path.expanduser(args.vault_path)).resolve(), eff_iso, "vault_root")
            cfg = AWAConfig(mode=cfg.mode, vault_root=str(vpath), device_id=cfg.device_id,
                            environment_id=cfg.environment_id, config_path=cfg.config_path,
                            cache_db=cfg.cache_db, shared_provider=cfg.shared_provider,
                            identity_source=cfg.identity_source, isolated_root=cfg.isolated_root)
        vault = AWAVault(cfg)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        if allow_degraded and args.cmd in degradable_cmds:
            _emit_degraded(args.cmd, exc, isolated_root=active_iso)
            return
        raise

    try:
        if args.cmd == "status":
            emit(vault.status())
        elif args.cmd == "compact":
            emit(vault.compact())
        elif args.cmd == "rebuild-cache":
            emit({"events_ingested": vault.rebuild_cache(), **vault.status()})
        elif args.cmd == "probe":
            caps = detect_local_capabilities()
            extra = parse_json_arg(args.extra)
            caps.update(extra)
            event = vault.publish_environment_profile(caps, session_id=args.session_id)
            emit({"event_id": event["event_id"], "environment_key": cfg.environment_key, "capabilities": caps})
        elif args.cmd == "env-list":
            emit(vault.environment_profiles())
        elif args.cmd == "run-start":
            emit(vault.start_run(project_id=args.project_id, task_family=args.task_family, description=args.description, parent_run_id=args.parent_run_id))
        elif args.cmd == "run-recommend":
            emit(vault.recommend(args.run_id, parse_json_arg(args.json), args.summary))
        elif args.cmd == "run-execution":
            emit(vault.record_execution(args.run_id, parse_json_arg(args.json), args.summary))
        elif args.cmd == "run-reroute":
            emit(vault.reroute(args.run_id, parse_json_arg(args.json), args.summary))
        elif args.cmd == "run-close":
            emit(vault.close_run(args.run_id, outcome=args.outcome, failure_mode=args.failure_mode, notes=args.notes, **_build_r1_kwargs(args)))
        elif args.cmd == "record-feedback":
            r1k = _build_r1_kwargs(args)
            emit(vault.record_feedback(
                args.run_id,
                outcome=args.outcome,
                failure_mode=args.failure_mode,
                notes=args.notes,
                technical_verification=r1k.get("technical_verification"),
                execution_status=r1k.get("execution_status"),
                delivery_status=r1k.get("delivery_status"),
                delivery_id=r1k.get("delivery_id"),
                rectification=r1k.get("rectification"),
                behavioral_signals=r1k.get("behavioral_signals"),
                acceptance=r1k.get("acceptance"),
                scope_extension=bool(getattr(args, "scope_extension", False)),
            ))
        elif args.cmd == "pending":
            emit(vault.pending(project_id=args.project_id, task_family=args.task_family, environment=args.environment, limit=args.limit))
        elif args.cmd == "close-latest":
            emit(vault.close_latest(outcome=args.outcome, project_id=args.project_id, task_family=args.task_family,
                                    environment=args.environment, failure_mode=args.failure_mode, notes=args.notes, **_build_r1_kwargs(args)))
        elif args.cmd == "observe-capability":
            emit(vault.observe_capability(resource_id=args.resource_id, task_family=args.task_family, capability=args.capability,
                                           assessment=args.assessment, confidence=args.confidence, evidence_type=args.evidence_type,
                                           configuration=parse_json_arg(args.configuration), metrics=parse_json_arg(args.metrics),
                                           notes=args.notes, environment_key=args.environment_key,
                                           applies_when=args.applies_when))
        elif args.cmd == "observe-skill":
            r1k = _build_r1_kwargs(args)
            emit(vault.observe_skill(skill_id=args.skill_id, version=args.version, task_family=args.task_family,
                                     outcome=args.outcome, metrics=parse_json_arg(args.metrics), notes=args.notes,
                                     environment_key=args.environment_key, applies_when=args.applies_when,
                                     technical_verification=r1k.get("technical_verification"),
                                     behavioral_signals=r1k.get("behavioral_signals"),
                                     acceptance=r1k.get("acceptance")))
        elif args.cmd == "observe-pattern":
            r1k = _build_r1_kwargs(args)
            emit(vault.observe_pattern(pattern_id=args.pattern_id, version=args.version, task_family=args.task_family,
                                       outcome=args.outcome, metrics=parse_json_arg(args.metrics), notes=args.notes,
                                       environment_key=args.environment_key, applies_when=args.applies_when,
                                       technical_verification=r1k.get("technical_verification"),
                                       behavioral_signals=r1k.get("behavioral_signals"),
                                       acceptance=r1k.get("acceptance")))
        elif args.cmd == "retract":
            emit(vault.retract(args.event_id, reason=args.reason))
        elif args.cmd == "retracted":
            emit(vault.retractions())
        elif args.cmd == "query-context":
            emit(vault.query_context(task_family=args.task_family, capability=args.capability,
                                     current_environment_only=args.current_environment_only,
                                     environment_key=args.environment_key, limit=args.limit,
                                     query=args.query, include_device=args.include_device,
                                     full_profiles=args.full_profiles,
                                     include_superseded=args.include_superseded))
        else:
            raise SystemExit(f"unsupported command: {args.cmd}")
    finally:
        vault.close()


if __name__ == "__main__":
    main()
