"""Offline synthetic contract checks for the self-care tools. Never query patient files."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"integrations"))
import tcm
import library

SAFE = {"safety": "clear"}
SHIFT = dict(goal="睡眠", shifts="夜夜休白白加休", eligible=True, **SAFE)
TEA = dict(items=["西洋参", "灵芝", "杜仲"], form="浓缩", taken="planned", risks=["抗凝"], **SAFE)
PRESS = dict(method="印堂", goal="紧张", checks="clear", trained=False, adult=True, **SAFE)
LOG = dict(shifts="夜休夜", done="yny", goal="yy?", harm="n?n", changed=True, **SAFE)
RECORD = dict(types=["气虚质", "痰湿质"], evidence="report", **SAFE)
ASK = dict(goal="脾胃", record="different", **SAFE)


class Gates(unittest.TestCase):
    def test_transitions(self):
        examples = dict(totals=dict(days=7,done=2,goal=3,harm="n",**SAFE), week=SHIFT, tea=TEA, practice=PRESS, follow=LOG, constitution=RECORD, interview=ASK)
        self.assertEqual(set(examples), set(tcm.MODES))
        for mode, value in examples.items():
            for state in ("urgent", "unknown", "changed"):
                r = tcm.MODES[mode](value | dict(safety=state))
                self.assertEqual(r["state"], "triage_first")
                self.assertEqual(set(r), {"state", "action"})

    def test_no_fuzzy(self):
        for mode, value in [(tcm.interview, ASK), (tcm.practice, PRESS), (tcm.week, SHIFT),
                            (tcm.tea, TEA), (tcm.follow, LOG), (tcm.constitution, RECORD)]:
            for bad in [value | {"safety": "unclear"}, value | {"patient":"synthetic"},
                        {k:v for k,v in value.items() if k != "safety"}]:
                with self.assertRaises(ValueError):
                    mode(bad)

    def test_identity(self):
        self.assertEqual(len(tcm.TYPES), 9)
        for name in tcm.TYPES:
            got = tcm.constitution(RECORD | dict(types=[name]))
            self.assertEqual(list(got["revisit"]), [name])
        for e in ("self", "unknown"):
            self.assertFalse(tcm.constitution(RECORD | dict(evidence=e))["revisit"])
        with self.assertRaises(ValueError):
            tcm.constitution(RECORD | dict(types=["气虚证"]))

    def test_ask(self):
        self.assertEqual(len(tcm.GOALS), 6)
        for g in tcm.GOALS:
            for source in ("none", "same", "different", "uncertain"):
                answer = tcm.interview(ASK | dict(goal=g, record=source))
                self.assertEqual(answer["state"], "history_only")
                self.assertTrue(answer["question"])

    def test_cli(self):
        for args, blob, rc in [(["catalog"], b"", 0), (["practice"], json.dumps(PRESS).encode(), 0),
                               (["week"], b'{"goal":1,"goal":2}', 2), (["week"], b" "*8193, 2),
                               (["week", "extra"], b"", 2), (["other"], b"{}", 2),
                               (["tea"], b"\xff", 2), (["practice"], b"null", 2)]:
            r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", tcm.__file__, *args],
                               input=blob, capture_output=True)
            self.assertEqual(r.returncode, rc)
            self.assertIn("status" if rc else "record", json.loads(r.stdout))
            self.assertFalse(r.stderr)


class Daily(unittest.TestCase):
    def test_schedule(self):
        for g in tcm.GOALS:
            r = tcm.week(SHIFT | dict(goal=g))
            self.assertEqual("".join(x["shift"] for x in r["days"]), SHIFT["shifts"])
            self.assertEqual(r["days"][5]["plan"], r["fallback"])
            self.assertNotEqual(r["days"][0]["when"], r["days"][4]["when"])

    def test_meals(self):
        for place, (main, quick) in tcm.MEALS.items():
            obj = SHIFT | dict(goal="备餐",meal=place)
            r = tcm.week(obj)
            self.assertEqual(r["days"][0]["plan"], main)
            self.assertEqual(r["days"][5]["plan"], quick)
            self.assertNotIn("days", tcm.week(obj | dict(eligible=False)))
            self.assertEqual([d["day"] for d in r["days"] if "review" in d],[1,3,7])
            with self.assertRaises(ValueError):
                tcm.week(SHIFT | dict(meal=place))

    def test_schedule_inputs(self):
        self.assertNotIn("days", tcm.week(SHIFT | dict(eligible=False)))
        for bad in [dict(shifts="白"*6),dict(shifts="白"*8),dict(shifts="白"*6+"?"),
                    dict(shifts=[]), dict(eligible=1), dict(goal="自动开药")]:
            with self.assertRaises(ValueError):
                tcm.week(SHIFT | bad)

    def test_selected_foods(self):
        f = dict(goal="备餐", meal="素食", foods=["米饭","豆腐","熟青菜"])
        answer = tcm.week(SHIFT | f)
        self.assertTrue(all(s in answer["usual"] for s in f["foods"]))
        for bad in [[], ["米饭","蒸蛋","熟青菜"], ["米饭","豆腐","未知"], "米饭"]:
            with self.assertRaises(ValueError):
                tcm.week(SHIFT | f | dict(foods=bad))

    def test_totals(self):
        for n in range(1,8):
            ids = range(1<<n)
            groups = {}
            for i, j in itertools.product(ids,repeat=2):
                groups.setdefault((i.bit_count(),j.bit_count()), set()).add((i & j).bit_count())
            for (a,b), seen in groups.items():
                r = tcm.totals(dict(days=n,done=a,goal=b,harm="n",**SAFE))
                self.assertEqual((r["min_both"], r["max_both"]), (min(seen), max(seen)))

    def test_totals_guard(self):
        q = dict(days=7,done=6,goal=6,harm="n",**SAFE)
        for harm in "y?":
            self.assertNotIn("min_both", tcm.totals(q | dict(harm=harm)))
        for obj in (dict(days=32),dict(days=True),dict(done=False),dict(goal=7.5),dict(done=8),dict(goal=-1)):
            with self.assertRaises(ValueError):
                tcm.totals(q | obj)

    def test_limit(self):
        for method, (purpose, *_rest) in tcm.PRACTICES.items():
            base = PRESS | dict(method=method, goal=purpose, trained=True)
            self.assertEqual(tcm.practice(base)["state"], "optional")
            for bad in [dict(adult=False), dict(checks="risk"), dict(checks="unknown"),
                        dict(goal="活动" if purpose != "活动" else "恶心")]:
                self.assertNotIn("detail", tcm.practice(base | bad))
            if purpose == "活动":
                self.assertEqual(tcm.practice(base | dict(trained=False))["state"], "learn_first")

    def test_log_specific(self):
        r = tcm.follow(LOG)
        self.assertEqual(r["state"], "check_harm")
        self.assertEqual(r["total"]["both"], 1)
        self.assertEqual(r["by_shift"]["夜"]["days"], 2)
        self.assertEqual(r["total"]["counts"]["goal"], {"y":2, "n":0, "?":1})

    def test_all_two_day_combinations(self):
        for a,b,c,d,e,f in itertools.product("yn?",repeat=6):
            r = tcm.follow(dict(done=a+b, goal=c+d, harm=e+f, shifts="白夜", changed=False, **SAFE))
            self.assertEqual(r["total"]["both"], int(a==c=="y")+int(b==d=="y"))
            self.assertEqual(r["state"]=="reassess", "y" in e+f)
            for values in r["total"]["counts"].values():
                self.assertEqual(sum(values.values()), 2)

    def test_log_bound(self):
        for bad in [dict(shifts="夜"), dict(done="yyy?"), dict(harm="Nnn"), dict(changed=1),
                    dict(shifts="白"*32,done="y"*32,goal="y"*32,harm="n"*32)]:
            with self.assertRaises(ValueError):
                tcm.follow(LOG | bad)

    def test_no_inference(self):
        base = dict(shifts="白", done="y", goal="y", harm="n", changed=False, **SAFE)
        for change,state in [(dict(),"discuss"), (dict(done="n"),"simplify"), (dict(goal="n"),"review_goal"),
                             (dict(done="?"),"missing"), (dict(changed=True),"separate")]:
            self.assertEqual(tcm.follow(base | change)["state"],state)


class Ingredients(unittest.TestCase):
    def test_repeat(self):
        items = ["甘草", "甘草片", "?", "?", "甘草", "杜仲", "杜仲叶"]
        r = tcm.tea(TEA | dict(items=items))
        self.assertEqual([x["position"] for x in r["entries"] if x["repeat"]], [5])
        self.assertIn(6,r["unresolved_catalog"])
        self.assertEqual(r["entries"][6]["part"],"叶")

    def test_cross_product(self):
        x = TEA | dict(items=["西洋参","西洋参","灵芝","西洋参","?","?"],products=[1,1,2,2,3,4])
        rows = tcm.tea(x)["entries"]
        self.assertFalse(rows[1]["across"])
        self.assertEqual(rows[3]["earlier"], [1,2])
        self.assertTrue(rows[3]["across"])
        self.assertFalse(rows[5]["repeat"])
        for invalid in [[], [2,2,2], [1,3,3], [1,2,1], [1,True,2], [1,1,1,2], None]:
            with self.assertRaises(ValueError):
                tcm.tea(TEA | dict(products=invalid))

    def test_all_pairs(self):
        for a,b in itertools.product(tcm.INGREDIENTS, repeat=2):
            rows = tcm.tea(TEA | dict(items=[a,b],products=[1,2]))["entries"]
            self.assertFalse(rows[0]["repeat"])
            self.assertEqual(rows[1]["across"], a == b != "?")

    def test_no_invented_coverage(self):
        self.assertEqual(len(tcm.PARTS),13)
        for v in tcm.INGREDIENTS:
            r = tcm.tea(TEA | dict(items=[v]))
            self.assertEqual(1 in r["unresolved_catalog"],v not in tcm.PARTS)
            self.assertEqual(1 in r["no_specific_warning"],v not in tcm.RISKS)
            self.assertEqual("catalog" in r["entries"][0], v in tcm.PARTS)

    def test_status(self):
        for value, expected in [("planned","hold_addition"), ("used","review_exposure"), ("unknown","confirm_use")]:
            self.assertEqual(tcm.tea(TEA | dict(taken=value))["state"],expected)

    def test_priority(self):
        for item, risk in [("黄芪","免疫抑制"), ("西洋参","抗凝"), ("灵芝","抗血小板"), ("甘草片","高血压")]:
            r = tcm.tea(TEA | dict(form="茶饮",items=[item],risks=[risk]))
            self.assertTrue(r["priority"])
        self.assertIn("15238367", tcm.tea(TEA)["entries"][0]["study"])

    def test_errors(self):
        for bad in [dict(items=[]), dict(items=["麦冬"]*25), dict(items=["完整病史"]),
                    dict(risks=["不明","不明"]), dict(risks=[False]), dict(taken=False)]:
            with self.assertRaises(ValueError):
                tcm.tea(TEA | bad)

    def test_guide_scope(self):
        for group, (_, patterns) in library.FOOD.items():
            for name in patterns:
                obj = dict(group=group, pattern=name, stable=True, documented=True, restrictions_checked=True)
                for change, expected in [({}, "reference_only"), ({"scope":"unknown"}, "reference_only"),
                                         ({"scope":"comorbidity"}, "reference_only"),
                                         ({"scope":"guided"}, "existing_plan")]:
                    r = library.food(obj | change)
                    self.assertEqual(r["state"],expected)
                    self.assertNotIn("everyday_example",r)
                    self.assertTrue(r["scope_source"].endswith("#page=4"))
                with self.assertRaises(ValueError):
                    library.food(obj | {"scope":True})
                self.assertEqual(library.food(obj | dict(scope="guided", stable=False))["state"],"triage_first")

    def test_guide(self):
        for name, pattern, page in [("成人2型糖尿病","气阴两虚证",16),("成人高尿酸血症与痛风","湿热证",21)]:
            obj = dict(group=name, pattern=pattern, stable=True, documented=True, restrictions_checked=True, scope="uncomplicated")
            self.assertTrue(library.food(obj)["source"].endswith("#page="+str(page)))
            for key in ("stable","documented","restrictions_checked"):
                self.assertNotIn("everyday_example", library.food(obj | {key:False}))


if __name__ == "__main__":
    unittest.main()
