# SPDX-License-Identifier: GPL-3.0-or-later
import os
import tempfile
import unittest

from syncdrive.store import Job, Store


class JobValidationTests(unittest.TestCase):
    def test_valid(self):
        self.assertIsNone(Job(name="a", source_path="A", dest_path="B").validate())

    def test_errors(self):
        self.assertEqual(Job(name=" ").validate(), "name")
        self.assertEqual(Job(name="a", dest_remote="dropbox").validate(), "remote")
        self.assertEqual(Job(name="a", dest_remote="gdrive", source_path="A", dest_path="/A/").validate(), "same")
        self.assertEqual(Job(name="a", dest_remote="gdrive", source_path="A", dest_path="A/B").validate(), "overlap")
        self.assertEqual(Job(name="a", dest_remote="gdrive", source_path="", dest_path="B").validate(), "overlap")
        self.assertIsNone(Job(name="a", dest_remote="gdrive", source_path="A", dest_path="AB").validate())

    def test_from_dict_ignores_unknown_and_bad_mode(self):
        job = Job.from_dict({"name": "x", "mode": "move", "extra": 1})
        self.assertEqual(job.mode, "copy")


class StoreTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(config_dir=os.path.join(tmp, "cfg"), cache_dir=tmp)
            job = Job(name="Docs", source_path="Docs", dest_path="Docs", mode="bisync")
            store.upsert(job)
            store.settings.auto_sync = True
            store.settings.interval_minutes = 30
            store.save()

            again = Store(config_dir=os.path.join(tmp, "cfg"), cache_dir=tmp)
            self.assertEqual(again.jobs, [job])
            self.assertTrue(again.settings.auto_sync)
            self.assertEqual(again.settings.interval_minutes, 30)

            job.name = "Renamed"
            again.upsert(job)
            self.assertEqual(len(again.jobs), 1)
            again.remove(job.id)
            self.assertEqual(Store(config_dir=os.path.join(tmp, "cfg"), cache_dir=tmp).jobs, [])

    def test_corrupt_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "syncdrive.json"), "w") as fp:
                fp.write("{not json")
            self.assertEqual(Store(config_dir=tmp, cache_dir=tmp).jobs, [])


if __name__ == "__main__":
    unittest.main()
