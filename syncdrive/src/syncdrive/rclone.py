# SPDX-License-Identifier: GPL-3.0-or-later
"""Helpers that build rclone command lines and parse its output.

This module has no GTK dependency so it can be unit tested on its own.
"""

import json
import os
import re
import shutil

# Remote name -> (rclone backend, display name)
REMOTES = {
    "gdrive": ("drive", "Google Drive"),
    "onedrive": ("onedrive", "OneDrive"),
}

MODES = ("copy", "sync", "bisync")

# rclone bisync exits with this code when the sync state is broken and a
# new --resync run is required.
BISYNC_NEEDS_RESYNC = 7

_AUTH_URL_RE = re.compile(r"https?://127\.0\.0\.1:\d+/auth\S*")


def find_rclone():
    return shutil.which("rclone")


def remote_path(remote, folder):
    folder = (folder or "").strip().strip("/")
    return f"{remote}:{folder}"


def display_path(remote, folder):
    name = REMOTES.get(remote, (None, remote))[1]
    folder = (folder or "").strip().strip("/")
    return f"{name}: /{folder}"


def base_command(rclone, config_path):
    return [rclone, "--config", config_path]


def authorize_command(rclone, config_path, remote):
    backend = REMOTES[remote][0]
    argv = base_command(rclone, config_path) + ["config", "create", remote, backend]
    if backend == "drive":
        argv.append("scope=drive")
    return argv


def delete_remote_command(rclone, config_path, remote):
    return base_command(rclone, config_path) + ["config", "delete", remote]


def list_remotes_command(rclone, config_path):
    return base_command(rclone, config_path) + ["listremotes"]


def about_command(rclone, config_path, remote):
    return base_command(rclone, config_path) + ["about", f"{remote}:", "--json"]


def parse_remotes(output):
    return {line.strip().rstrip(":") for line in output.splitlines() if line.strip()}


def job_commands(rclone, config_path, job, dry_run=False, workdir=None):
    """Build the list of argvs that run a sync job, in order.

    The first bisync run needs both folders to exist, so it is preceded by
    mkdir calls.
    """
    commands = []
    if job.mode == "bisync" and not job.bisync_ready and not dry_run:
        for remote, folder in ((job.source_remote, job.source_path), (job.dest_remote, job.dest_path)):
            commands.append(base_command(rclone, config_path) + ["mkdir", remote_path(remote, folder)])
    commands.append(job_command(rclone, config_path, job, dry_run, workdir))
    return commands


def job_command(rclone, config_path, job, dry_run=False, workdir=None):
    """Build the argv that runs the rclone copy, sync or bisync step."""
    if job.mode not in MODES:
        raise ValueError(f"unknown mode {job.mode!r}")
    argv = base_command(rclone, config_path) + [
        job.mode,
        remote_path(job.source_remote, job.source_path),
        remote_path(job.dest_remote, job.dest_path),
        "--use-json-log",
        "--color",
        "NEVER",
        "--stats",
        "1s",
        "--stats-log-level",
        "NOTICE",
        "-v",
    ]
    if job.mode == "bisync":
        if workdir:
            argv += ["--workdir", workdir]
        argv += ["--resilient", "--recover"]
        if not job.bisync_ready:
            argv.append("--resync")
    if dry_run:
        argv.append("--dry-run")
    return argv


def find_auth_url(line):
    match = _AUTH_URL_RE.search(line)
    return match.group(0) if match else None


def parse_log_line(line):
    """Turn one line of rclone --use-json-log output into an event dict.

    Returns {"kind": "stats", ...}, {"kind": "log", "level", "msg"} or,
    for anything that is not JSON, {"kind": "text", "msg"}.
    """
    line = line.strip()
    if not line:
        return None
    try:
        data = json.loads(line)
    except ValueError:
        return {"kind": "text", "msg": line}
    if not isinstance(data, dict):
        return {"kind": "text", "msg": line}

    stats = data.get("stats")
    if isinstance(stats, dict):
        return {
            "kind": "stats",
            "bytes": int(stats.get("bytes") or 0),
            "total_bytes": int(stats.get("totalBytes") or 0),
            "transfers": int(stats.get("transfers") or 0),
            "total_transfers": int(stats.get("totalTransfers") or 0),
            "errors": int(stats.get("errors") or 0),
            "speed": float(stats.get("speed") or 0),
            "eta": stats.get("eta"),
        }
    msg = str(data.get("msg", "")).strip()
    obj = data.get("object")
    if obj and msg:
        msg = f"{obj}: {msg}"
    return {
        "kind": "log",
        "level": str(data.get("level", "info")).lower(),
        "msg": msg,
    }


def stats_fraction(event):
    """Progress between 0 and 1 for a stats event, or None if unknown."""
    total = event.get("total_bytes") or 0
    if total > 0:
        return min(event.get("bytes", 0) / total, 1.0)
    total = event.get("total_transfers") or 0
    if total > 0:
        return min(event.get("transfers", 0) / total, 1.0)
    return None


def format_bytes(value):
    value = float(value or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(value) < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def format_eta(seconds):
    if seconds is None:
        return ""
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def parse_about(output):
    try:
        data = json.loads(output)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return {key: data.get(key) for key in ("total", "used", "free")}


def data_dirs():
    """Return (config_dir, cache_dir) for the app, honouring XDG variables."""
    home = os.path.expanduser("~")
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache")
    return os.path.join(config, "syncdrive"), os.path.join(cache, "syncdrive")
