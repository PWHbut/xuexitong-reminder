"""提醒引擎单元测试：python -m unittest discover -s tests -v"""
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from xxt_reminder import engine  # noqa: E402


def item(key, status="未交", deadline=None, **kw):
    d = {"key": key, "course": "测试课", "title": key, "status": status,
         "deadline": deadline}
    d.update(kw)
    return d


class TestStages(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 7, 12, 0)

    def test_stage_boundaries(self):
        n = self.now
        self.assertEqual(engine.stage_for(n + timedelta(days=2), n), "mention")
        self.assertEqual(engine.stage_for(n + timedelta(hours=20), n), "remind")
        self.assertEqual(engine.stage_for(n + timedelta(hours=3), n), "escalate")
        self.assertEqual(engine.stage_for(n + timedelta(minutes=30), n), "urgent")
        self.assertEqual(engine.stage_for(n - timedelta(hours=1), n), "overdue")
        self.assertIsNone(engine.stage_for(n + timedelta(days=5), n))

    def test_no_duplicate_stage(self):
        dl = self.now + timedelta(hours=3)
        items = {"a": item("a", deadline=dl)}
        state = {}
        ev1 = engine.evaluate({}, items, state, self.now, quiet=(0, 0, 0))
        ev2 = engine.evaluate(items, items, state, self.now, quiet=(0, 0, 0))
        self.assertEqual(len([e for e in ev1 if e.kind == "ddl"]), 1)
        self.assertEqual(ev2, [])

    def test_escalation_notifies_once_at_highest(self):
        dl = self.now + timedelta(minutes=40)
        items = {"a": item("a", deadline=dl)}
        state = {}
        ev = engine.evaluate({}, items, state, self.now, quiet=(0, 0, 0))
        ddl = [e for e in ev if e.kind == "ddl"]
        self.assertEqual(len(ddl), 1)
        self.assertEqual(ddl[0].level, "strong")
        self.assertIn("1 小时", ddl[0].title)

    def test_graded_event(self):
        prev = {"a": item("a", status="待批阅")}
        curr = {"a": item("a", status="已完成", score=88, max_score=100)}
        ev = engine.evaluate(prev, curr, {}, self.now, quiet=(0, 0, 0))
        self.assertTrue(any(e.kind == "graded" and "88" in e.body for e in ev))

    def test_returned_event(self):
        prev = {"a": item("a", status="待批阅")}
        curr = {"a": item("a", status="未交")}
        ev = engine.evaluate(prev, curr, {}, self.now, quiet=(0, 0, 0))
        self.assertTrue(any(e.kind == "returned" and e.level == "strong" for e in ev))

    def test_submitted_never_reminded(self):
        dl = self.now + timedelta(minutes=10)
        items = {"a": item("a", status="待批阅", deadline=dl)}
        ev = engine.evaluate({}, items, {}, self.now, quiet=(0, 0, 0))
        self.assertEqual([e for e in ev if e.kind == "ddl"], [])

    def test_quiet_hours_suppress_normal_only(self):
        night = datetime(2026, 12, 7, 23, 30)
        dl = night + timedelta(days=2)  # mention: normal
        items = {"a": item("a", deadline=dl)}
        state = {}
        ev = engine.evaluate({}, items, state, night)  # 默认免打扰 23:00-07:30
        self.assertEqual(ev, [])
        self.assertEqual(state["a"]["stages"], [])  # 未记阶段，早上还会提醒
        # strong 级在免打扰内照常放行
        dl2 = night + timedelta(minutes=30)  # urgent: strong
        items2 = {"b": item("b", deadline=dl2)}
        ev2 = engine.evaluate({}, items2, {}, night)
        self.assertEqual(len([e for e in ev2 if e.kind == "ddl"]), 1)

    def test_board_sorted_by_deadline(self):
        items = {
            "a": item("a", deadline=self.now + timedelta(days=2)),
            "b": item("b", deadline=self.now + timedelta(hours=1)),
            "c": item("c", status="已完成"),
        }
        board = engine.render_board(items, self.now)
        self.assertLess(board.index("《b》"), board.index("《a》"))
        self.assertNotIn("《c》", board)


if __name__ == "__main__":
    unittest.main()
