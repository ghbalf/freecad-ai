"""Configuration system for FreeCAD AI.

Stores settings as JSON at <config-dir>/config.json. Path resolution:

  1. ``$FREECAD_AI_CONFIG_DIR`` env var when set (tests, power users).
  2. ``<FreeCAD user config dir>/FreeCADAI/`` when FreeCAD is importable.
     On FreeCAD 1.1+ this is ``~/.config/FreeCAD/v1-1/FreeCADAI/`` (or platform
     equivalent — version-scoped under XDG_CONFIG_HOME). We use the user
     *config* dir (XDG_CONFIG_HOME) rather than the user *data* dir
     (XDG_DATA_HOME, where ``Mod/`` lives) because the workbench stores
     config-shaped data: settings, secrets, conversation logs.
  3. ``~/.config/FreeCAD/FreeCADAI/`` legacy fallback when FreeCAD is not
     importable (pytest, console scripts, plain Python REPL).

A one-shot migration runs on first import per (target, marker) pair. The
migration looks at *historical candidate paths* in priority order, picks
the first one that has data as the source, ``shutil.move``s it to the new
target, and renames any stale leftovers as ``.duplicate-cleanup-<ts>/``.
A marker file inside the new target blocks subsequent re-runs.

On every launch (whether or not migration ran), a sweep also fires: if the
marker is present and any historical candidate path *still* has content,
that path is renamed as ``.duplicate-cleanup-<ts>/``. Catches the case
where an aborted/buggy prior migration left duplicate data behind.
"""

import datetime
import json
import logging
import os
import shutil
import sys
import time
import time
from dataclasses import dataclass, field, fields, is_dataclass


logger = logging.getLogger(__name__)

# Marker filename inside the active config dir. Its presence signals that
# this version of the workbench has already migrated into this target.
_ACTIVE_MARKER_FILE = ".freecad_ai_active_marker"

# Suffix used when target itself exists without a marker (rare; would mean
# someone manually placed something at the target path). Renamed out of
# the way so the move can proceed without overwriting.
_SNAPSHOT_BACKUP_SUFFIX = ".pre-v0.13-snapshot"

# Suffix used when a historical candidate path still has data after migration
# has already completed. The path is renamed; user can rm when confident.
_DUPLICATE_CLEANUP_SUFFIX = ".duplicate-cleanup"


def _legacy_config_dir() -> str:
    """The pre-v0.13 unversioned config dir (~/.config/FreeCAD/FreeCADAI).

    Every workbench release before v0.13.0-alpha hardcoded this path, so
    every existing user has data here. The most common migration source.
    """
    return os.path.join(os.path.expanduser("~"), ".config", "FreeCAD", "FreeCADAI")


def _get_freecad_user_app_data_dir():
    """Return ``FreeCAD.getUserAppDataDir()``, or None if FreeCAD isn't importable.

    On FreeCAD 1.1+ Linux this is e.g. ``~/.local/share/FreeCAD/v1-1/`` (XDG
    data dir, version-scoped — where ``Mod/``, ``Macro/`` live). Used only
    to locate the historical ``<UAD>/FreeCADAI/`` path that the buggy
    v0.13.0-alpha pre-release wrote to on the maintainer's machine; not the
    canonical config target.
    """
    try:
        import FreeCAD
        path = FreeCAD.getUserAppDataDir()
        return path or None
    except Exception:
        return None


def _get_freecad_user_config_dir():
    """Return the version-scoped user config dir for the current FreeCAD,
    or None when FreeCAD isn't importable.

    Tries ``FreeCAD.getUserConfigDir()`` first (likely available on FreeCAD
    1.1+; we don't assume — falls through if absent). Otherwise derives
    ``<XDG_CONFIG_HOME>/FreeCAD/v<major>-<minor>/`` from ``FreeCAD.Version()``
    and ``$XDG_CONFIG_HOME`` (default ``~/.config``).

    The version segment matches FreeCAD's own naming (``v1-1`` for 1.1.x,
    not ``1.1`` or ``v1.1``) so the workbench config sits in the same
    directory as FreeCAD's own ``v1-1/FreeCAD.conf``, ``user.cfg``, etc.
    """
    try:
        import FreeCAD
        getter = getattr(FreeCAD, "getUserConfigDir", None)
        if getter is not None:
            path = getter()
            if path:
                return path
        version = FreeCAD.Version()
        if version and len(version) >= 2:
            major = str(version[0]).strip()
            minor = str(version[1]).strip()
            xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
                os.path.expanduser("~"), ".config"
            )
            return os.path.join(xdg, "FreeCAD", f"v{major}-{minor}")
    except Exception:
        pass
    return None


def _new_target_dir():
    """The v0.13.0+ canonical user config path: ``<user config dir>/FreeCADAI/``.

    Returns None when FreeCAD isn't importable. Callers fall back to the
    legacy unversioned path in that case so tests / console scripts still work.
    """
    base = _get_freecad_user_config_dir()
    if not base:
        return None
    return os.path.join(base, "FreeCADAI")


def _historical_candidate_paths() -> list[str]:
    """Paths the workbench may have written to in past or pre-release builds.

    Listed in source-priority order: first one that has user content wins
    as the migration source; remaining ones get swept to ``.duplicate-cleanup``.
    The new target (``<user config dir>/FreeCADAI/``) is intentionally NOT
    in this list — it's the destination, not a source. If the new target
    already exists without our marker it'll be treated as a stale snapshot
    by ``_migrate_to_target`` and renamed to ``.pre-v0.13-snapshot``.
    """
    candidates: list[str] = []
    uad = _get_freecad_user_app_data_dir()
    if uad:
        # v0.13.0-alpha pre-release wrote to ``<UAD>/FreeCADAI/`` (under
        # XDG_DATA_HOME, wrong namespace). Released builds went straight
        # to the user config dir. Only relevant for the maintainer's
        # machine. Listed first: if both this and the legacy unversioned
        # path exist, this one wins as source because the pre-release
        # write was more recent.
        candidates.append(os.path.join(uad, "FreeCADAI"))
    # Pre-v0.13: hardcoded ~/.config/FreeCAD/FreeCADAI/. Every released build.
    candidates.append(_legacy_config_dir())
    return candidates


def _drop_marker(target: str) -> None:
    """Write the active-dir marker file inside *target*."""
    marker = os.path.join(target, _ACTIVE_MARKER_FILE)
    with open(marker, "w") as f:
        f.write(
            "FreeCAD AI v0.13.0+ -- active config dir.\n"
            f"Created: {datetime.datetime.now().isoformat()}\n"
            "Removing this file will trigger re-migration on next launch.\n"
        )


def _has_user_content(path: str) -> bool:
    """True if *path* is a directory containing more than just the marker file.

    A bare marker file means a previous migration created an empty target
    here — not a real source we should migrate from.
    """
    if not os.path.isdir(path):
        return False
    try:
        entries = [e for e in os.listdir(path) if e != _ACTIVE_MARKER_FILE]
    except OSError:
        return False
    return bool(entries)


def _is_active_dir(path: str) -> bool:
    """True if *path* carries the marker, i.e. some FreeCAD version uses it.

    FreeCAD 1.0.x has no version-scoped config dir, so its active dir is the
    pre-v0.13 legacy path ``~/.config/FreeCAD/FreeCADAI/``. A 1.1+ start must
    neither sweep it nor move it away, or 1.0.x loses its settings (#191).
    """
    return os.path.isfile(os.path.join(path, _ACTIVE_MARKER_FILE))


def _rename_with_collision_suffix(src: str, base_suffix: str) -> str:
    """Rename *src* to ``src + base_suffix``, appending a Unix timestamp if
    that name is already taken. Returns the resolved backup path."""
    backup = src + base_suffix
    if os.path.exists(backup):
        backup = f"{backup}-{int(time.time())}"
    os.rename(src, backup)
    return backup


def _sweep_stale_candidates(candidates: list[str], target: str) -> list[str]:
    """Rename every candidate that still has content out of the way.

    Skips ``target`` itself (no rename to backup of the active dir!) and
    any candidate that doesn't exist or has no user content. Returns the
    list of renamed paths so callers can log them.
    """
    target_real = os.path.realpath(target)
    renamed: list[str] = []
    for c in candidates:
        if not _has_user_content(c):
            continue
        if os.path.realpath(c) == target_real:
            continue
        if _is_active_dir(c):
            continue  # another FreeCAD version's live dir (#191)
        try:
            renamed.append(_rename_with_collision_suffix(c, _DUPLICATE_CLEANUP_SUFFIX))
        except OSError as e:
            print(
                f"FreeCAD AI: could not rename stale dir {c} ({e!r}); leaving in place",
                file=sys.stderr,
            )
    return renamed


def _migrate_to_target(candidates: list[str], target: str) -> None:
    """One-shot migration. Moves the first candidate with content to *target*.

    Preconditions:
      * No marker file exists in *target* (caller verified).

    Steps:
      1. If *target* exists without a marker (unexpected — Mod/ is FreeCAD's
         code dir, not data — but possible on weird setups), rename it
         out of the way to ``<target>.pre-v0.13-snapshot[-ts]/``.
      2. Find the first candidate that has user content. ``shutil.move`` it
         to *target*, or copy it if it carries the marker (another FreeCAD
         version's active dir, #191). If none exist, create an empty *target*.
      3. Sweep any remaining candidates that still have content (renamed
         to ``.duplicate-cleanup[-ts]/``).
      4. Drop the marker file.

    No backup of the moved candidate is kept — its data lives at *target*
    after the move. Other candidates are renamed (not deleted) as a safety
    net since they may pre-date our marker semantics.
    """
    target_real_pre = os.path.realpath(target) if os.path.exists(target) else target

    if os.path.isdir(target):
        _rename_with_collision_suffix(target, _SNAPSHOT_BACKUP_SUFFIX)

    os.makedirs(os.path.dirname(target), exist_ok=True)

    source = next((c for c in candidates if _has_user_content(c)), None)

    # If a candidate's realpath equals the target's, the move would be a
    # no-op rename onto itself; just ensure the dir + marker.
    if source and os.path.realpath(source) == target_real_pre:
        os.makedirs(target, exist_ok=True)
        remaining = [c for c in candidates if c != source]
    elif source and _is_active_dir(source):
        # Another FreeCAD version still uses it: copy, don't take it away.
        shutil.copytree(source, target)
        remaining = [c for c in candidates if c != source]
    elif source:
        shutil.move(source, target)
        remaining = [c for c in candidates if c != source]
    else:
        os.makedirs(target, exist_ok=True)
        remaining = list(candidates)

    _sweep_stale_candidates(remaining, target)
    _drop_marker(target)


def _resolve_config_dir() -> str:
    """Resolve the active workbench config dir.

    Runs migration if it hasn't yet (no marker at target). On every launch,
    sweeps any stale historical candidate dirs that still have content —
    catches the case where an aborted/buggy prior migration (e.g. the
    v0.13.0-alpha-pre-release copy-based draft) left duplicate data behind.

    On migration failure logs to stderr and falls back to a candidate path
    that still exists, so the workbench still loads. Better degraded than
    dead.
    """
    env = os.environ.get("FREECAD_AI_CONFIG_DIR")
    if env:
        os.makedirs(env, exist_ok=True)
        return env

    target = _new_target_dir()
    if target is None:
        return _legacy_config_dir()

    candidates = _historical_candidate_paths()
    marker_path = os.path.join(target, _ACTIVE_MARKER_FILE)

    if os.path.exists(marker_path):
        try:
            _sweep_stale_candidates(candidates, target)
        except Exception as e:
            print(
                f"FreeCAD AI: stale legacy sweep failed ({e!r}); leaving as-is",
                file=sys.stderr,
            )
        return target

    try:
        _migrate_to_target(candidates, target)
        return target
    except Exception as e:
        print(
            f"FreeCAD AI: config migration to {target} failed ({e!r}); "
            f"falling back to a legacy candidate",
            file=sys.stderr,
        )
        for c in candidates:
            if os.path.isdir(c):
                return c
        return candidates[-1] if candidates else _legacy_config_dir()


CONFIG_DIR = _resolve_config_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
CONVERSATIONS_DIR = os.path.join(CONFIG_DIR, "conversations")
SKILLS_DIR = os.path.join(CONFIG_DIR, "skills")
USER_TOOLS_DIR = os.path.join(CONFIG_DIR, "tools")
HOOKS_DIR = os.path.join(CONFIG_DIR, "hooks")
LOGS_DIR = os.path.join(CONFIG_DIR, "logs")
BACKUPS_DIR = os.path.join(CONFIG_DIR, "backups")


def prune_oldest_files(
    directory: str,
    pattern_fn,
    keep: int,
    max_age_days: int = 0,
) -> int:
    """Delete files in *directory* matching *pattern_fn* by retention rules.

    A file survives only if both checks pass:
      * It's within the *keep* newest matches (by mtime). 0 disables this check.
      * Its mtime is younger than *max_age_days*. 0 disables this check.

    Files violating either condition are deleted. Returns the number of files
    deleted. Best-effort — individual unlink errors are swallowed so callers
    can use this from save paths without disrupting the user.
    """
    if not os.path.isdir(directory):
        return 0
    matches = [
        os.path.join(directory, name)
        for name in os.listdir(directory)
        if pattern_fn(name)
    ]
    if not matches:
        return 0

    # Newest-first; index < keep is "within count cap".
    matches.sort(key=lambda p: os.path.getmtime(p), reverse=True)

    cutoff_mtime = None
    if max_age_days > 0:
        cutoff_mtime = time.time() - (max_age_days * 86400)

    deleted = 0
    for idx, path in enumerate(matches):
        over_count = keep > 0 and idx >= keep
        too_old = cutoff_mtime is not None and os.path.getmtime(path) < cutoff_mtime
        if not (over_count or too_old):
            continue
        try:
            os.remove(path)
            deleted += 1
        except OSError:
            pass
    return deleted

# Provider presets — derived from the canonical PROVIDERS dict in llm/providers.py.
# Each preset contains only base_url and default_model (the fields the Settings
# dialog needs for auto-filling when the user switches providers).
from .llm.providers import PROVIDERS as _PROVIDERS

PROVIDER_PRESETS = {
    name: {
        "base_url": p["base_url"],
        "default_model": p["default_model"],
        "default_params": p.get("default_params", {}),
        "default_rerank": p.get("default_rerank", {}),
    }
    for name, p in _PROVIDERS.items()
}


@dataclass
class ProviderConfig:
    """One named connection: vendor, endpoint, credential, model, params.

    ``name`` is the *vendor* key into PROVIDER_PRESETS. A profile's own
    label is its key in ``AppConfig.profiles``, not a field here.
    """
    name: str = "anthropic"
    api_key: str = ""
    base_url: str = "https://api.anthropic.com"
    model: str = "claude-sonnet-4-6"
    params: dict = field(default_factory=dict)
    # Capabilities are a property of *this* connection's model, so they
    # live here rather than on AppConfig. Test Connection probes whichever
    # profile is on screen; global flags meant probing a reranker profile
    # rewrote the chat model's capabilities — and tools_detected=False
    # silently disables tool calling for chat entirely.
    vision_detected: bool | None = None   # None=not tested, True/False=probe
    vision_override: bool | None = None   # user manual override, wins
    tools_detected: bool | None = None    # Ollama /api/show "tools"
    thinking_detected: bool | None = None  # Ollama /api/show "thinking"
    # Compaction threshold for conversations on this profile, in tokens.
    # Client-side only — never sent to a vendor. None = use the global
    # AppConfig.context_window (#103).
    context_window: int | None = None
    # Thinking for this profile's model, sent to the vendor as typed (#108).
    # None = use the global AppConfig.thinking. "default" sends no thinking
    # field at all; "off"/"on"/"extended" mean what they mean globally.
    thinking: str | None = None
    # How reasoning goes back to the vendor in the history (#202). None =
    # auto: a thinking chunk in `content` for Mistral, the top-level
    # `reasoning_content` field for everyone else. "field" / "content"
    # force one form for this profile.
    reasoning_history: str | None = None

    CAPABILITY_FIELDS = ("vision_detected", "vision_override",
                         "tools_detected", "thinking_detected")

    def apply_preset(self, provider_name: str):
        """Apply a provider preset, updating base_url and model to defaults."""
        preset = PROVIDER_PRESETS.get(provider_name, {})
        self.name = provider_name
        self.base_url = preset.get("base_url", self.base_url)
        self.model = preset.get("default_model", self.model)


#: The forced values of ``ProviderConfig.reasoning_history``; None is auto.
REASONING_HISTORY_VALUES = ("field", "content")


def _profile_from_dict(raw) -> "ProviderConfig":
    """Build a ProviderConfig from JSON, ignoring anything it cannot take.

    Unknown keys are dropped rather than raised on, so a config written by
    a later version stays loadable by this one. Mirrors how AppConfig
    filters its own unknown keys in from_dict.
    """
    if not isinstance(raw, dict):
        logger.warning(
            "Profile entry is %s, not an object — using defaults for it. "
            "Check the \"profiles\" section of config.json.",
            type(raw).__name__)
        return ProviderConfig()
    known = {f.name for f in fields(ProviderConfig)}
    unknown = set(raw) - known
    if unknown:
        logger.warning(
            "Ignoring unrecognised profile field(s) %s — most likely written "
            "by a newer version of the workbench.",
            ", ".join(sorted(unknown)))
    kept = {k: v for k, v in raw.items() if k in known}
    cw = kept.get("context_window")
    if cw is not None and (isinstance(cw, bool) or not isinstance(cw, int)
                           or cw <= 0):
        logger.warning(
            "Profile context_window %s is not a positive integer — using "
            "the global value instead.", json.dumps(cw, default=str))
        kept["context_window"] = None
    th = kept.get("thinking")
    if th is not None:
        if not isinstance(th, str):
            logger.warning(
                "Profile thinking %s is not a string — using the global "
                "value instead.", json.dumps(th, default=str))
            kept["thinking"] = None
        else:
            kept["thinking"] = th.strip() or None
    rh = kept.get("reasoning_history")
    if rh is not None and rh not in REASONING_HISTORY_VALUES:
        logger.warning(
            "Profile reasoning_history %s is not one of %s — using auto.",
            json.dumps(rh, default=str), ", ".join(REASONING_HISTORY_VALUES))
        kept["reasoning_history"] = None
    return ProviderConfig(**kept)


def context_window_for(cfg, profile) -> int:
    """The profile's own "Compact above" value, or the global one."""
    return profile.context_window or cfg.context_window


def compaction_threshold(cfg) -> int:
    """Token count above which the conversation is compacted.

    Read from the *active chat* profile, never from the compaction
    utility's profile: the question is whether this conversation is too
    big for the model being talked to. Who writes the summary is a
    separate setting (#103).
    """
    return context_window_for(cfg, cfg.provider)


_OMIT = object()          # "this value cannot go in the file"
_JSON_SCALARS = (str, int, float, bool, type(None))


def _to_jsonable(value, path, active, dropped):
    """Convert a config value into something ``json.dump`` can write.

    This replaces ``dataclasses.asdict``, which is the wrong tool for a
    tree headed to a JSON file: it has no cycle detection, and for any
    value it does not recognise it falls back to ``copy.deepcopy``. #88
    showed what that costs. One unexpected object in the config -- or one
    reference back up the tree -- raised RecursionError from inside
    asdict(), and since the caller had already opened config.json for
    writing, the user was left with a zero-byte file: every setting, every
    profile and every API key gone.

    A value deepcopy cannot handle was never going to reach the file
    anyway, so it is dropped and recorded rather than raised on. The rest
    of the configuration still saves.

    ``active`` holds the ids on the *current branch*, not every id seen:
    the same profile object reached twice by two different paths is
    ordinary sharing, while the same object reached from inside itself is
    the cycle that has to stop.
    """
    if isinstance(value, _JSON_SCALARS):
        return value

    vid = id(value)
    if vid in active:
        dropped.append((path, "a reference back into itself"))
        return _OMIT
    active.add(vid)
    try:
        if is_dataclass(value) and not isinstance(value, type):
            out = {}
            for f in fields(value):
                item = _to_jsonable(
                    getattr(value, f.name), _join(path, f.name), active, dropped)
                if item is not _OMIT:
                    out[f.name] = item
            return out
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                if not isinstance(k, _JSON_SCALARS):
                    dropped.append((_join(path, "<key>"),
                                    f"a {type(k).__name__} key"))
                    continue
                item = _to_jsonable(v, _join(path, k), active, dropped)
                if item is not _OMIT:
                    out[k] = item
            return out
        if isinstance(value, (list, tuple)):
            out = []
            for i, v in enumerate(value):
                item = _to_jsonable(v, _join(path, i), active, dropped)
                if item is not _OMIT:
                    out.append(item)
            return out
    finally:
        active.discard(vid)

    dropped.append((path, f"a {type(value).__name__}"))
    return _OMIT


def _join(path: str, part) -> str:
    return f"{path}.{part}" if path else str(part)


def _clean_fallback_profiles(labels, profiles) -> list:
    """Known labels only, first occurrence kept, order preserved (#104)."""
    if not isinstance(labels, list):
        return []
    clean = []
    for label in labels:
        if not isinstance(label, str) or label not in profiles:
            logger.warning('fallback profile "%s" dropped — no such profile',
                           label)
        elif label not in clean:
            clean.append(label)
    return clean


def profile_supports_vision(profile) -> bool:
    """Whether ``profile``'s model takes images: override, then detection."""
    if profile.vision_override is not None:
        return profile.vision_override
    if profile.vision_detected is not None:
        return profile.vision_detected
    return False


def profile_supports_tools(profile) -> bool:
    """Whether ``profile``'s model calls tools.

    Detected capability (from Ollama /api/show) takes precedence — it
    catches the case where someone picks an embedding/reranker model
    as the main model on a provider that the static table marks as
    tool-capable. Otherwise fall back to the provider-wide flag.
    """
    if profile.tools_detected is not None:
        return profile.tools_detected
    from .llm.providers import supports_tools as _provider_supports_tools
    return _provider_supports_tools(profile.name)


@dataclass
class AppConfig:
    profiles: dict = field(default_factory=dict)      # label -> ProviderConfig
    active_profile: str = ""                          # label chat uses
    provider_keys: dict = field(default_factory=dict) # vendor -> default api key
    utility_profiles: dict = field(default_factory=dict)  # utility -> label
    # Profiles to try, in order, when the chat profile can't answer (#104).
    # Walked once per turn. Empty = off. The active profile may appear
    # here; it is skipped at run time, so switching the active profile
    # never rewrites this list.
    fallback_profiles: list = field(default_factory=list)
    mode: str = "plan"  # "plan" or "act"
    max_tokens: int = 4096
    context_window: int = 64000  # tokens — compaction triggers above this
    temperature: float = 0.3
    model_params: dict = field(default_factory=dict)
    # LEGACY, unread since connection profiles: per-model parameter
    # overrides keyed by model name,
    # {"gemma4:27b": {"temperature": 1.0, "top_p": 0.95, "top_k": 64}, ...}.
    # Sampling parameters now live on the profile (ProviderConfig.params);
    # migration copies this dict's entry for the migrated model into it
    # once. Kept in the JSON so a downgrade still finds it, and removed one
    # release on — like provider/rerank_llm_*/rerank_params.
    auto_execute: bool = False
    max_retries: int = 3
    # Max agentic tool-loop turns per user message. 0 = endless (the Stop
    # button is then the only brake). Default 30 preserves prior behavior.
    max_tool_turns: int = 30
    # Wall-clock budget (seconds) for executing a single generated code block —
    # applied to BOTH the headless sandbox dry-run and the live SIGALRM. Kept
    # user-tunable so heavy but valid geometry ops (e.g. scaling a detailed
    # model via Shape.transformGeometry, whose cost grows with face count) can
    # be given more time on large models (issue #14).
    execution_timeout: int = 30
    enable_tools: bool = True
    thinking: str = "off"  # "off", "on", "extended"
    strip_thinking_history: bool | None = None  # None=auto-detect, True/False=override
    # Keep each turn's reasoning_content in the stored history, so the next
    # request re-sends what the provider was already shown. The one Behavior
    # switch that ships ON: Moonshot's engineers report a measurable drop in
    # reply quality on turns whose reasoning is missing, in ordinary chat and
    # not just tool loops (forum thread 602), so the conservative-looking
    # default is the one that degrades answers. Off is an escape hatch, and
    # strip_thinking_history still wins -- a model that rejects the key never
    # receives it whatever this says.
    preserve_reasoning_history: bool = True
    viewport_capture: str = "off"  # "off", "every_message", "after_changes"
    viewport_resolution: str = "medium"  # "low", "medium", "high"
    mcp_servers: list = field(default_factory=list)
    # Each entry: {"name": str, "command": str, "args": list, "env": dict, "enabled": bool}
    # Address the addon listens on when acting AS an MCP server (the toolbar
    # toggle and mcp_server_http.py). Host is deliberately unrestricted,
    # including non-loopback: the server has no authentication unless a
    # bearer token is configured below (issue #59), so the Settings dialog
    # warns about the exposure rather than pretending a restricted field made
    # it safe. MCP_HOST / MCP_PORT override both.
    mcp_server_host: str = "127.0.0.1"
    mcp_server_port: int = 3000
    # Host headers the server answers to. Empty means "let the transport pick
    # its own default" (loopback, plus the rejection of a wildcard bind that
    # would otherwise 403 every client — #60). A non-empty list here is the
    # deliberate opt-in to a wider policy, e.g. naming the LAN address or
    # container hostname clients actually dial. MCP_ALLOWED_HOSTS overrides.
    mcp_server_allowed_hosts: list = field(default_factory=list)
    # Bearer token every MCP request must present (issue #59). Empty (the
    # default) leaves the server unauthenticated, same as before this field
    # existed. MCP_AUTH_TOKEN overrides.
    mcp_server_auth_token: str = ""
    # Start the MCP server when the workbench loads (#139). Off: before this
    # flag the server only ever started from the toolbar button.
    mcp_server_autostart: bool = False
    # Commands shown in Settings → "Connect an external agent" (#139). None
    # means the key is absent: load_config seeds the defaults once. After
    # that the list is the user's; only "Reset to defaults" overwrites it.
    mcp_agent_recipes: list | None = None
    # tools/list freshness hints (2026-07-28 CacheableResult). Both fields are
    # REQUIRED on the wire, so "do not cache" is ttl 0, not an empty value.
    # Defaults duplicated from freecad_ai.mcp.protocol: config.py must not
    # import the mcp package. A test pins the two together.
    mcp_server_tools_ttl_ms: int = 300000
    mcp_server_tools_cache_scope: str = "private"
    user_tools_disabled: list = field(default_factory=list)
    scan_freecad_macros: bool = False
    # Dangerous mode: relaxes executor safety layers (static pattern blocking,
    # headless sandbox pre-check, execution timeout) and widens run_macro's
    # file-resolution reach to arbitrary paths. The GUI never writes True here;
    # persistence is only via hand-editing config.json. Honored on load.
    dangerous_skip_safety: bool = False
    hooks_disabled: list = field(default_factory=list)
    # When True, hook/user-tool Edit and New buttons open files via the OS
    # default handler (xdg-open / Launch Services / file association). When
    # False (default), they open in FreeCAD's docked Gui::PythonEditor — which
    # requires closing the modal Settings dialog first since the editor is
    # an MDI sub-window of the main window.
    use_external_editor: bool = False
    system_prompt_override: str = ""  # empty = use default; see _adapt_override()
    # AGENTS.md scoping (#94). False (default, and the behaviour since the
    # loader was written) = the first instruction file found wins, so a
    # project AGENTS.md next to the .FCStd silently replaces the global one
    # in the config dir. True = every file in the chain is concatenated,
    # least specific first, so a project file adds to your defaults instead
    # of taking their place.
    merge_agents_md: bool = False
    # Extra skill folders, e.g. ~/.claude/skills (Agent Skills format). Empty
    # (the default) scans only the built-in and user dirs, as before. Stored
    # as typed; ~ is expanded when read. Scan order: built-in, these (in list
    # order), then the user dir; a later folder's skill wins on a name clash.
    extra_skill_dirs: list = field(default_factory=list)

    # ── Prompt caching (#47) ────────────────────────────────────
    # Every provider that discounts repeated prompts matches on a *prefix*
    # and stops at the first differing byte. The live document state used
    # to sit at the top of the system prompt, ahead of the instructions and
    # the ~12.5k tool block, so one added feature invalidated the whole
    # cacheable run on the next turn.
    #
    # Two switches, not one: the first only measures, the second only
    # changes. Turning them on together would leave no way to tell whether
    # the numbers improved because of the optimisation or because usage
    # reporting had just started. Both default off — prior behaviour.
    #
    # Moves the document state to the end of the last user message and (on
    # Anthropic) marks a cache breakpoint. Same text, later position: what
    # the model sees genuinely changes, hence opt-in.
    optimize_prompt_caching: bool = False
    # Logs input/output and cache read/write token counts per response.
    # Anthropic reports these unasked; OpenAI-style streaming only sends
    # them if the request carries stream_options.include_usage, which this
    # flag adds — so it is a request change, not purely passive.
    log_token_usage: bool = False
    # LEGACY, unread since capabilities moved onto the profile. Kept in the
    # JSON for one release so a downgrade still finds them, and mirrored
    # from the active profile on save — like the ``provider`` mirror.
    vision_detected: bool | None = None
    vision_override: bool | None = None
    tools_detected: bool | None = None
    thinking_detected: bool | None = None

    # Tool reranking — when active, only the top-N most relevant tools
    # (plus pinned tools) are sent to the LLM on each user turn. Saves
    # prompt tokens when many tools are registered.
    # "off" = disabled, "keyword" = IDF-weighted token match (free, fast),
    # "llm" = semantic ranking via a small/fast LLM (better filter quality).
    rerank_method: str = "off"
    rerank_top_n: int = 15
    rerank_pinned_tools: list = field(default_factory=list)
    # LLM reranker provider override. Empty = inherit from main provider.
    # Lets users run reranking through a cheap/local model (e.g. Ollama)
    # while the main chat uses an expensive cloud model.
    rerank_llm_provider_name: str = ""
    rerank_llm_base_url: str = ""
    rerank_llm_api_key: str = ""
    rerank_llm_model: str = ""
    # Sampling params for the reranker's *override* model. Kept in their own
    # namespace (never the shared model_params dict) so the reranker can never
    # overwrite the main model's params — the bug behind issue #30. Only used
    # when rerank_llm_model is set; in inherit mode the reranker reads the main
    # model's params instead.
    rerank_params: dict = field(default_factory=dict)

    # Chat dock layout persistence. FreeCAD's native mw.restoreState runs
    # before the workbench activates, so our dock misses the restore and
    # lands at its default area every startup. We snapshot our own state
    # on dock-move events and reapply in get_chat_dock().
    # When True, the chat dock is NOT hidden when switching away from the
    # FreeCAD AI workbench — the panel stays open and usable in any other
    # workbench. When False (default), leaving the workbench hides the dock.
    keep_dock_on_workbench_switch: bool = False
    chat_dock_floating: bool = False
    chat_dock_area: str = "right"  # "left", "right", "top", "bottom"
    chat_dock_geometry: list = field(default_factory=list)  # [x, y, w, h] when floating
    chat_dock_tabified_with: list = field(default_factory=list)  # sibling objectNames
    # Base64-encoded QMainWindow.saveState() — captures tabification reliably
    # (surgical tabified_with list can miss tabify-by-drag because no Qt signal
    # fires in that case).
    chat_dock_mw_state: str = ""
    # [width, height] the Settings dialog was last closed at; empty = the
    # layout's own default. Written on close, OK or Cancel alike.
    settings_dialog_size: list = field(default_factory=list)

    # Retention applied lazily on save. Both dimensions are checked: a file is
    # kept only if it's both within the newest-N AND younger than max_age_days.
    # All default to 0 (disabled) so an upgrade from v0.13.0-alpha never
    # silently deletes user files — opt in via config.json.
    max_saved_conversations: int = 0
    max_session_logs: int = 0
    max_retention_age_days: int = 0
    # Pre-execution recovery snapshots kept in BACKUPS_DIR (#46). 0 = keep all;
    # each source document reuses one hash-tagged file (overwritten), so growth
    # is naturally bounded by the number of distinct documents ever edited.
    max_backups: int = 0

    def __post_init__(self):
        self._ensure_profile()

    def _ensure_profile(self) -> None:
        """Guarantee at least one profile and a valid active label.

        A config must never leave the dialog unusable, so an empty or
        dangling ``active_profile`` resolves rather than raising. Cheap
        and idempotent, so the ``provider`` property can call it on every
        access and never hand back a KeyError.
        """
        if not self.profiles:
            default = ProviderConfig()
            self.profiles = {default.name: default}
            self.active_profile = default.name
        if self.active_profile not in self.profiles:
            self.active_profile = next(iter(self.profiles))

    @property
    def provider(self) -> ProviderConfig:
        """The active profile.

        Every ``cfg.provider.*`` read and write in the codebase means "the
        active chat connection", so they all keep working through here.
        Reads AND writes: the one-time parameter-store migration (#99)
        assigns to ``cfg.provider.model`` etc., and those land in the
        stored profile.
        """
        self._ensure_profile()
        return self.profiles[self.active_profile]

    @property
    def supports_vision(self) -> bool:
        """Whether the active profile's LLM supports vision."""
        return profile_supports_vision(self.provider)

    @property
    def supports_tools(self) -> bool:
        """Whether the active profile's LLM supports tool calling."""
        return profile_supports_tools(self.provider)

    def to_dict(self) -> dict:
        """Serialise, including a legacy ``provider`` mirror.

        ``provider`` is a property now, so the field walk skips it. We write it
        anyway for one release: a user who installs this version and then
        downgrades gets their connection back instead of a blank dialog.
        Drop this mirror — and the rerank_llm_*/rerank_params fields —
        one release after profiles ship.
        """
        dropped: list[tuple[str, str]] = []
        data = _to_jsonable(self, "", set(), dropped)
        for where, why in dropped:
            logger.warning(
                "Dropping %s from config.json: it holds %s, which cannot be "
                "stored as JSON. The rest of the configuration is saved "
                "normally. Please report this with the field name above.",
                where, why)
        data["provider"] = {
            "name": self.provider.name,
            "api_key": self.provider.api_key,
            "base_url": self.provider.base_url,
            "model": self.provider.model,
        }
        for name in ProviderConfig.CAPABILITY_FIELDS:
            data[name] = getattr(self.provider, name)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        data = dict(data)  # never mutate the caller's parsed JSON
        legacy_provider = data.pop("provider", None)
        if not isinstance(legacy_provider, dict):
            # Malformed legacy "provider" (e.g. a bad config.json hand-edit):
            # treat as absent rather than raising deep in the migration path.
            legacy_provider = None

        raw_profiles = data.pop("profiles", None)
        if not isinstance(raw_profiles, dict):
            # Malformed "profiles" (e.g. a list from a bad hand-edit):
            # treat as absent so the flat-provider migration path runs.
            raw_profiles = None
        # A profile entry that ProviderConfig(**p) cannot take used to
        # raise TypeError, which load_config caught by discarding the whole
        # config and returning bare defaults — losing every other setting
        # the user had, and letting the next save write the loss to disk.
        # Two shapes do it: a value that is not a mapping at all (the
        # hand-edit {"profiles": {"a": "x"}}), and a mapping carrying a
        # field this version does not know, which is what a profile
        # written by a *newer* version looks like. Both degrade in place
        # now, like the other malformed shapes on this path.
        profiles = {
            label: _profile_from_dict(p)
            for label, p in (raw_profiles or {}).items()
        }

        known = {f.name for f in cls.__dataclass_fields__.values()} - {"profiles"}
        filtered = {k: v for k, v in data.items() if k in known}
        cfg = cls(profiles=profiles, **filtered)

        if not raw_profiles:
            cls._migrate_flat_provider(cfg, legacy_provider or {}, data)
        cls._adopt_legacy_capabilities(cfg, data)
        cfg.fallback_profiles = _clean_fallback_profiles(
            cfg.fallback_profiles, cfg.profiles)
        return cfg

    @staticmethod
    def _adopt_legacy_capabilities(cfg: "AppConfig", data: dict) -> None:
        """Move top-level capability flags onto the profile chat runs on.

        Runs for both shapes: a pre-profiles config (the flags describe the
        one connection there was) and a profiles-era config written before
        the flags moved. Only the active profile can be spoken for — what a
        probe found about the chat model says nothing about a reranker
        profile — and a profile that already carries its own value is never
        overwritten, so this is idempotent across loads.
        """
        cfg._ensure_profile()
        profile = cfg.profiles[cfg.active_profile]
        for name in ProviderConfig.CAPABILITY_FIELDS:
            if getattr(profile, name) is None and data.get(name) is not None:
                setattr(profile, name, data[name])

    @staticmethod
    def _migrate_flat_provider(cfg: "AppConfig", legacy: dict, data: dict) -> None:
        """Turn a pre-profiles config into one or two profiles.

        Only runs when the JSON carries no ``profiles`` key, so it is a
        one-time upgrade rather than something that fights an already
        migrated file on every load.
        """
        main = ProviderConfig(**{
            k: v for k, v in legacy.items()
            if k in {"name", "api_key", "base_url", "model"}
        })
        main.params = dict(cfg.model_params.get(main.model, {}))
        cfg.profiles = {main.name: main}
        cfg.active_profile = main.name
        # Deliberately no provider_keys seeding here. The key is already on
        # the profile above, where the dialog can show and clear it;
        # copying it into provider_keys as well created a credential no
        # widget could reach, so clearing the API Key field to rotate a
        # leaked key left the old one on disk and still being sent.
        # provider_keys stays a hand-written per-vendor default that
        # create_client falls back to — never auto-populated.

        # The old reranker override inherited each empty field from the
        # main provider (the pre-profiles reranker builder in chat_widget).
        # Bake those `or` fallbacks into a standalone profile.
        if data.get("rerank_llm_model"):
            rerank_params = data.get("rerank_params")
            if not isinstance(rerank_params, dict):
                # Malformed "rerank_params" (e.g. a string): no override.
                rerank_params = {}
            if not rerank_params:
                # Configs written before rerank_params existed (<= v0.16.4)
                # kept the override reranker's params in the shared
                # model_params dict, keyed by its model. load_config used
                # to seed them afterwards, which is too late for this
                # migration and lands in a field nothing reads any more.
                rerank_params = cfg.model_params.get(
                    data["rerank_llm_model"], {})
            cfg.profiles["rerank"] = ProviderConfig(
                name=data.get("rerank_llm_provider_name") or main.name,
                base_url=data.get("rerank_llm_base_url") or main.base_url,
                api_key=data.get("rerank_llm_api_key") or main.api_key,
                model=data["rerank_llm_model"],
                params=dict(rerank_params),
            )
            cfg.utility_profiles["rerank"] = "rerank"


def _ensure_dirs():
    """Create config directories if they don't exist."""
    for d in (CONFIG_DIR, CONVERSATIONS_DIR, SKILLS_DIR, USER_TOOLS_DIR, HOOKS_DIR, LOGS_DIR, BACKUPS_DIR):
        os.makedirs(d, exist_ok=True)


def load_config() -> AppConfig:
    """Load configuration from disk. Returns defaults if file doesn't exist.

    Then runs the one-time migration of values an old Edit → Preferences
    page left in FreeCAD's parameter store (#99).
    """
    _ensure_dirs()
    cfg = AppConfig()
    config_loaded_ok = True
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)
            cfg = AppConfig.from_dict(data)
        except (json.JSONDecodeError, TypeError, KeyError):
            # A broken-but-repairable config.json falls back to bare
            # defaults here, same as always. But migrating on top of that
            # and saving would replace the broken file with defaults --
            # destroying whatever the user could otherwise have fixed.
            # Skip the migration; the param-store group stays untouched,
            # so it is retried once the file is readable again.
            config_loaded_ok = False
    # (The pre-namespace rerank_params seeding that used to live here now
    # runs inside _migrate_flat_provider, where the profile that actually
    # reads those params is built. rerank_params itself is legacy.)
    if config_loaded_ok:
        _migrate_param_store(cfg)
        # Seed the agent recipes (#139) in memory, and persist them only
        # into a config.json that already exists, so the user finds the key
        # there to edit. A fresh install gets no file just from loading,
        # and a failed write must never break startup.
        # An unedited pre-#146 Claude Code entry gains env_token the same way.
        from .agent_recipes import migrate_recipes, seed_recipes
        changed = seed_recipes(cfg)
        changed = migrate_recipes(cfg) or changed
        if changed and os.path.exists(CONFIG_FILE):
            try:
                save_config(cfg)
            except OSError as e:
                logger.warning("Could not save seeded agent recipes: %s", e)
    return cfg


def save_config(config: AppConfig):
    """Save configuration to disk.

    Serialise first, write second, and write through a temp file. This
    used to be ``json.dump(config.to_dict(), open(CONFIG_FILE, "w"))``,
    and Python evaluates that argument *after* the open has truncated the
    file -- so any failure to serialise left a zero-byte config.json and
    took every setting with it (#88). Nothing here can now damage what is
    already on disk: either os.replace swaps in a complete file, or the
    previous one stays exactly as it was.
    """
    _ensure_dirs()
    data = config.to_dict()
    tmp = CONFIG_FILE + ".tmp"
    try:
        # 0600: the file can hold API keys and the MCP token, and the umask
        # alone left it readable by every local user (#140). fchmod covers a
        # stale .tmp from a crash, which O_CREAT would reopen with its old mode.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CONFIG_FILE)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ── One-time migration off FreeCAD's parameter store (#99) ──────────────
#
# Until #99, Edit → Preferences was a .ui of Gui::Pref* widgets storing
# eight values under BaseApp/Preferences/Mod/FreeCADAI, mirrored into
# config.json on each load. The page now writes config.json itself. A
# value changed there under an old version, and not yet mirrored, exists
# only in the store — so apply it once, then remove the group. Its absence
# is the marker; no version flag is needed.
#
# Frozen copies of the old combos' item orders. The stored indices are
# positional, so these never change, whatever happens to PROVIDERS.
_LEGACY_PARAM_PROVIDERS = (
    "anthropic", "openai", "ollama", "gemini", "openrouter",
    "moonshot", "deepseek", "qwen", "groq", "mistral", "together",
    "cloudflare-workers-ai",
    # appended in #97
    "fireworks", "xai", "cohere", "sambanova", "minimax", "llama",
    "github", "huggingface", "zhipu", "custom",
)
_LEGACY_PARAM_MODES = ("plan", "act")
_LEGACY_PARAM_THINKING = ("off", "on", "extended")


def _get_param_group():
    """Return the legacy ParamGet group, or None when absent or outside FreeCAD.

    ParamGet creates a missing group, and FreeCAD writes it to user.cfg at
    exit -- so HasGroup first, or every start resurrects the retired store.
    """
    try:
        import FreeCAD
        mod = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod")
        if not mod.HasGroup("FreeCADAI"):
            return None
        return mod.GetGroup("FreeCADAI")
    except (ImportError, RuntimeError):
        return None


def _remove_param_group() -> None:
    """Delete Mod/FreeCADAI from FreeCAD's parameters, and save user.cfg.

    RemGroup only edits the in-memory parameter tree -- FreeCAD normally
    writes user.cfg at clean exit, so without the explicit save the API
    key would stay on disk (and, on a crash before exit, get re-applied
    by the migration on the next start). saveParameter() persists the
    removal to user.cfg immediately, so the key leaves disk now.
    """
    try:
        import FreeCAD
        FreeCAD.ParamGet(
            "User parameter:BaseApp/Preferences/Mod").RemGroup("FreeCADAI")
        FreeCAD.saveParameter()
    except (ImportError, RuntimeError, AttributeError):
        pass


def _migrate_param_store(cfg: AppConfig) -> None:
    """Apply what an old preferences page left in the store, once.

    Only keys present are applied: #12 — a missing ProviderIndex is not
    "index 0", it means the page never wrote one. Out-of-range indices are
    ignored. A failed save keeps the group, so the next start retries.
    """
    group = _get_param_group()
    if group is None:
        return
    keys = set(group.GetStrings()) | set(group.GetInts()) | set(group.GetBools())
    if not keys:
        return

    if "ProviderIndex" in keys:
        idx = group.GetInt("ProviderIndex", 0)
        if 0 <= idx < len(_LEGACY_PARAM_PROVIDERS):
            cfg.provider.name = _LEGACY_PARAM_PROVIDERS[idx]
    if "Model" in keys:
        cfg.provider.model = group.GetString("Model", cfg.provider.model)
    if "BaseUrl" in keys:
        cfg.provider.base_url = group.GetString("BaseUrl", cfg.provider.base_url)
    if "ApiKey" in keys:
        cfg.provider.api_key = group.GetString("ApiKey", cfg.provider.api_key)
    if "ModeIndex" in keys:
        idx = group.GetInt("ModeIndex", 0)
        if 0 <= idx < len(_LEGACY_PARAM_MODES):
            cfg.mode = _LEGACY_PARAM_MODES[idx]
    if "ThinkingIndex" in keys:
        idx = group.GetInt("ThinkingIndex", 0)
        if 0 <= idx < len(_LEGACY_PARAM_THINKING):
            cfg.thinking = _LEGACY_PARAM_THINKING[idx]
    if "MaxTokens" in keys:
        cfg.max_tokens = group.GetInt("MaxTokens", cfg.max_tokens)
    if "EnableTools" in keys:
        cfg.enable_tools = group.GetBool("EnableTools", cfg.enable_tools)

    try:
        save_config(cfg)
    except OSError as e:
        logger.warning(
            "FreeCAD AI: could not save preferences migrated from FreeCAD's "
            "parameter store (%s); will retry at next start", e)
        return
    # RemGroup only detaches a group a Python handle still holds, and the
    # next save writes it back -- so release ours first.
    del group
    _remove_param_group()


# Singleton config instance
_config: AppConfig | None = None


def get_config() -> AppConfig:
    """Get the current configuration (lazy-loaded singleton)."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def save_current_config():
    """Save the current singleton config to disk."""
    if _config is not None:
        save_config(_config)


def reload_config():
    """Force reload configuration from disk."""
    global _config
    _config = load_config()


# ── Config-changed notification (#99) ───────────────────────────────────
#
# The Settings dialog and the Edit → Preferences page both save the live
# config; whoever shows state derived from it (the chat panel) registers
# here instead of each window knowing about every consumer.

_config_listeners: list = []


def add_config_listener(fn) -> None:
    """Call ``fn()`` after every notify_config_changed(). Idempotent."""
    if fn not in _config_listeners:
        _config_listeners.append(fn)


def remove_config_listener(fn) -> None:
    """Stop calling ``fn``. Unknown listeners are ignored."""
    try:
        _config_listeners.remove(fn)
    except ValueError:
        pass


def notify_config_changed() -> None:
    """Tell every listener the config was saved.

    Iterates over a copy, so a listener may remove itself. One that raises
    is logged and skipped: a closed panel's stale listener must not stop
    the others from refreshing.
    """
    for fn in list(_config_listeners):
        try:
            fn()
        except Exception:
            logger.exception("FreeCAD AI: config listener %r failed", fn)
