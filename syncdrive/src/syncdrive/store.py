# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent storage for sync jobs and app settings."""

import json
import os
import tempfile
import uuid
from dataclasses import asdict, dataclass, field, fields

from . import rclone


@dataclass
class Job:
    name: str
    source_remote: str = "gdrive"
    source_path: str = ""
    dest_remote: str = "onedrive"
    dest_path: str = ""
    mode: str = "copy"
    bisync_ready: bool = False
    last_run: str = ""
    last_result: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @classmethod
    def from_dict(cls, data):
        known = {f.name for f in fields(cls)}
        job = cls(**{k: v for k, v in data.items() if k in known})
        if job.mode not in rclone.MODES:
            job.mode = "copy"
        return job

    def validate(self):
        """Return an error message, or None if the job is valid."""
        if not self.name.strip():
            return "name"
        if self.source_remote not in rclone.REMOTES or self.dest_remote not in rclone.REMOTES:
            return "remote"
        src = rclone.remote_path(self.source_remote, self.source_path)
        dst = rclone.remote_path(self.dest_remote, self.dest_path)
        if src == dst:
            return "same"
        if self.source_remote == self.dest_remote:
            a, b = src.rstrip("/") + "/", dst.rstrip("/") + "/"
            if a.startswith(b) or b.startswith(a) or a.endswith(":/") or b.endswith(":/"):
                return "overlap"
        return None


@dataclass
class Settings:
    auto_sync: bool = False
    interval_minutes: int = 60


class Store:
    def __init__(self, config_dir=None, cache_dir=None):
        default_config, default_cache = rclone.data_dirs()
        self.config_dir = config_dir or default_config
        self.cache_dir = cache_dir or default_cache
        self.path = os.path.join(self.config_dir, "syncdrive.json")
        self.rclone_config = os.path.join(self.config_dir, "rclone.conf")
        self.bisync_workdir = os.path.join(self.cache_dir, "bisync")
        self.jobs = []
        self.settings = Settings()
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as fp:
                data = json.load(fp)
        except (OSError, ValueError):
            return
        self.jobs = [Job.from_dict(j) for j in data.get("jobs", []) if isinstance(j, dict)]
        settings = data.get("settings", {})
        self.settings = Settings(
            auto_sync=bool(settings.get("auto_sync", False)),
            interval_minutes=max(5, int(settings.get("interval_minutes", 60))),
        )

    def save(self):
        os.makedirs(self.config_dir, exist_ok=True)
        data = {
            "version": 1,
            "jobs": [asdict(j) for j in self.jobs],
            "settings": asdict(self.settings),
        }
        fd, tmp = tempfile.mkstemp(dir=self.config_dir, prefix=".syncdrive-")
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            json.dump(data, fp, indent=2)
        os.replace(tmp, self.path)

    def get(self, job_id):
        return next((j for j in self.jobs if j.id == job_id), None)

    def upsert(self, job):
        for index, existing in enumerate(self.jobs):
            if existing.id == job.id:
                self.jobs[index] = job
                break
        else:
            self.jobs.append(job)
        self.save()

    def remove(self, job_id):
        self.jobs = [j for j in self.jobs if j.id != job_id]
        self.save()
