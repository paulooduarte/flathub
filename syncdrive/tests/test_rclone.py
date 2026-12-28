# SPDX-License-Identifier: GPL-3.0-or-later
import json
import unittest

from syncdrive import rclone
from syncdrive.store import Job


class JobCommandTests(unittest.TestCase):
    def test_copy(self):
        job = Job(name="Photos", source_path="/Photos/", dest_path="Backup/Photos")
        argv = rclone.job_command("rclone", "/c/rclone.conf", job)
        self.assertEqual(
            argv[:6], ["rclone", "--config", "/c/rclone.conf", "copy", "gdrive:Photos", "onedrive:Backup/Photos"]
        )
        self.assertIn("--use-json-log", argv)
        self.assertNotIn("--dry-run", argv)
        self.assertNotIn("--resync", argv)

    def test_dry_run(self):
        job = Job(name="x", mode="sync")
        argv = rclone.job_command("rclone", "c", job, dry_run=True)
        self.assertEqual(argv[3:6], ["sync", "gdrive:", "onedrive:"])
        self.assertEqual(argv[-1], "--dry-run")

    def test_bisync_first_run_resyncs(self):
        job = Job(name="x", mode="bisync")
        argv = rclone.job_command("rclone", "c", job, workdir="/w")
        self.assertIn("--resync", argv)
        self.assertEqual(argv[argv.index("--workdir") + 1], "/w")
        job.bisync_ready = True
        self.assertNotIn("--resync", rclone.job_command("rclone", "c", job, workdir="/w"))

    def test_first_bisync_creates_folders(self):
        job = Job(name="x", mode="bisync", source_path="A", dest_path="B")
        commands = rclone.job_commands("rclone", "c", job, workdir="/w")
        self.assertEqual([c[3:] for c in commands[:2]], [["mkdir", "gdrive:A"], ["mkdir", "onedrive:B"]])
        self.assertEqual(commands[2][3], "bisync")
        self.assertEqual(len(rclone.job_commands("rclone", "c", job, dry_run=True)), 1)
        job.bisync_ready = True
        self.assertEqual(len(rclone.job_commands("rclone", "c", job)), 1)
        self.assertEqual(len(rclone.job_commands("rclone", "c", Job(name="x"))), 1)

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            rclone.job_command("rclone", "c", Job(name="x", mode="move"))

    def test_authorize(self):
        self.assertEqual(
            rclone.authorize_command("rclone", "c", "gdrive")[3:],
            ["config", "create", "gdrive", "drive", "scope=drive"],
        )
        self.assertEqual(
            rclone.authorize_command("rclone", "c", "onedrive")[3:],
            ["config", "create", "onedrive", "onedrive"],
        )


class ParseTests(unittest.TestCase):
    def test_stats(self):
        line = json.dumps(
            {
                "level": "notice",
                "msg": "...",
                "stats": {
                    "bytes": 50,
                    "totalBytes": 200,
                    "transfers": 1,
                    "totalTransfers": 4,
                    "errors": 0,
                    "speed": 10.5,
                    "eta": 15,
                },
            }
        )
        event = rclone.parse_log_line(line)
        self.assertEqual(event["kind"], "stats")
        self.assertEqual(rclone.stats_fraction(event), 0.25)
        self.assertEqual(event["eta"], 15)

    def test_stats_without_bytes_uses_transfers(self):
        event = rclone.parse_log_line('{"stats": {"transfers": 3, "totalTransfers": 4}}')
        self.assertEqual(rclone.stats_fraction(event), 0.75)
        self.assertIsNone(rclone.stats_fraction(rclone.parse_log_line('{"stats": {}}')))

    def test_log_and_text(self):
        self.assertEqual(
            rclone.parse_log_line('{"level":"ERROR","msg":" boom "}'),
            {"kind": "log", "level": "error", "msg": "boom"},
        )
        self.assertEqual(
            rclone.parse_log_line('{"level":"info","msg":"Copied (new)","object":"a/b.jpg"}')["msg"],
            "a/b.jpg: Copied (new)",
        )
        self.assertEqual(rclone.parse_log_line("plain"), {"kind": "text", "msg": "plain"})
        self.assertIsNone(rclone.parse_log_line("   "))

    def test_auth_url(self):
        line = "NOTICE: If your browser doesn't open automatically go to the following link: http://127.0.0.1:53682/auth?state=abc123"
        self.assertEqual(rclone.find_auth_url(line), "http://127.0.0.1:53682/auth?state=abc123")
        self.assertIsNone(rclone.find_auth_url("nothing here"))

    def test_remotes_and_about(self):
        self.assertEqual(rclone.parse_remotes("gdrive:\nonedrive:\n\n"), {"gdrive", "onedrive"})
        self.assertEqual(
            rclone.parse_about('{"total": 100, "used": 40, "free": 60, "trashed": 1}'),
            {"total": 100, "used": 40, "free": 60},
        )
        self.assertIsNone(rclone.parse_about("not json"))

    def test_format(self):
        self.assertEqual(rclone.format_bytes(512), "512 B")
        self.assertEqual(rclone.format_bytes(1536), "1.5 KB")
        self.assertEqual(rclone.format_bytes(5 * 1024**4), "5.0 TB")
        self.assertEqual(rclone.format_eta(65), "1:05")
        self.assertEqual(rclone.format_eta(3725), "1:02:05")
        self.assertEqual(rclone.format_eta(None), "")


if __name__ == "__main__":
    unittest.main()
