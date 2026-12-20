import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
import yaml
from scripts.guard import check, reserve, ROOT, CST


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "slots.db"
        self.c = self.load("family")
        self.now = datetime(2026, 1, 1, 7, tzinfo=CST)

    def load(self, name):
        c = yaml.safe_load((ROOT / "examples" / (name + ".yaml")).read_text(encoding="utf8"))
        c["account_name"] = "测试"
        return c

    def run_slot(self, name="morning", who="测试", delta=0):
        reserve(self.c, name, who, self.db, self.now + timedelta(minutes=delta))

    def test_profiles(self):
        for profile, slot, hour, minute in [("family","morning",7,0),("tech","tutorial",18,0),
                                             ("food","lunch",10,30)]:
            self.c = self.load(profile)
            self.now = self.now.replace(hour=hour, minute=minute)
            self.run_slot(slot)

    def test_account(self):
        self.assertRaises(ValueError, self.run_slot, who="错误账号")

    def test_draft(self):
        self.c["mode"] = "draft"
        self.assertRaises(ValueError, self.run_slot)
        self.assertFalse(self.db.exists())

    def test_time(self):
        for d in [-1,30]:
            self.assertRaises(ValueError, self.run_slot, delta=d)
        self.run_slot(delta=29)
        self.run_slot(delta=1440)

    def test_summary(self):
        self.assertRaises(ValueError, self.run_slot, "recap", delta=870)

    def test_invalid(self):
        self.c["profile"]["topics"] = {"测试": 0.6}
        self.assertRaises(ValueError, check, self.c)
        self.c = self.load("food")
        self.c["schedule"]["lunch"]["words"] = [500,100]
        self.assertRaises(ValueError, check, self.c)

    def test_concurrency(self):
        import sqlite3
        def attempt(_):
            try:
                self.run_slot()
                return 1
            except sqlite3.IntegrityError:
                return 0
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(8))), 1)


if __name__ == "__main__":
    unittest.main()
