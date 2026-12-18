"""Recheck synthetic local behavior from a verified installation, without network access."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install


def check(ok, name):
    if not ok:
        raise ValueError("failed offline check: " + name)


def run(folder):
    install.verify(folder)
    checked = []

    def case(tag, mode, data, ok, script="tcm.py"):
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(folder/"scripts"/script), mode]
        r = subprocess.run(cmd, input=json.dumps(data).encode(), capture_output=True, timeout=20)
        check(r.returncode == 0 and not r.stderr, tag)
        record = json.loads(r.stdout)["record"]
        check(ok(record), tag)
        checked.append(tag)

    a = dict(safety="clear")
    b = dict(goal="脾胃", record="different", **a)
    case("changed-history", "interview", b, lambda r: r["state"] == "history_only")
    case("urgent", "interview", b | dict(safety="urgent"), lambda r: set(r) == {"state", "action"})
    for e in ("report", "self"):
        case("types-"+e, "constitution", dict(types=["气虚质","特禀质"], evidence=e, **a),
             lambda r: len(r["revisit"]) == (2 if e == "report" else 0))
    w = dict(goal="备餐", meal="外卖", shifts="夜休白加加休夜", eligible=True, **a)
    case("week", "week", w, lambda r: len(r["days"]) == 7 and r["days"][3]["plan"] == r["fallback"])
    case("diet-unknown", "week", w | dict(eligible=False), lambda r: "days" not in r)
    mix = dict(items=["西洋参", "灵芝", "杜仲", "西洋参", "?"], products=[1,1,1,2,2],
               form="浓缩", taken="planned", risks=["抗凝", "不明"], **a)
    case("multi-product", "tea", mix, lambda r:
         [v["position"] for v in r["entries"] if v["across"]] == [4]
         and r["unresolved_catalog"] == [3,5] and r["state"] == "hold_addition")
    case("used", "tea", mix | dict(taken="used"), lambda r: r["state"] == "review_exposure")
    for name, goal, risk, trained, state in [
            ("印堂","紧张","risk",False,"defer"), ("内关","恶心","clear",False,"optional"),
            ("八段锦","活动","clear",False,"learn_first"), ("太极","活动","unknown",True,"defer")]:
        p = dict(goal=goal, checks=risk, method=name, trained=trained, adult=True, **a)
        case(name, "practice", p, lambda r: r["state"] == state and ("detail" in r) == (state == "optional"))
    for group, pattern, page in [("成人2型糖尿病", "气阴两虚证", 16), ("成人高尿酸血症与痛风", "痰瘀证", 21)]:
        f = dict(group=group, pattern=pattern, documented=True, stable=True, restrictions_checked=True, scope="uncomplicated")
        case(group, "food", f, lambda r: r["source"].endswith("#page="+str(page)), "library.py")
        case(group+"无记录", "food", f | dict(documented=False),
             lambda r: "everyday_example" not in r, "library.py")
    for scope,state in [("unknown","reference_only"), ("comorbidity","reference_only"), ("guided","existing_plan")]:
        case("gout-"+scope, "food", f | dict(scope=scope),
             lambda r: r["state"] == state and "everyday_example" not in r, "library.py")
    log = dict(done="yny", goal="yy?", harm="n?n", shifts="夜夜休", changed=True, **a)
    case("gaps", "follow", log, lambda r: r["state"] == "check_harm" and r["total"]["both"] == 1)
    case("harm", "follow", log | dict(harm="n?y"), lambda r: r["state"] == "reassess")
    totals = dict(days=7, done=6, goal=6, harm="n", **a)
    case("overlap", "totals", totals, lambda r: (r["min_both"],r["max_both"]) == (5,6))
    case("overlap-unknown", "totals", totals | dict(harm="?"), lambda r: "max_both" not in r)
    restricted = w | dict(meal="素食",foods=["米饭","豆腐","熟青菜"])
    case("vegetarian", "week", restricted, lambda r: "豆腐" in r["usual"] and "蒸蛋" not in r["usual"])
    return dict(verified_files=len(install.FILES), scenarios=len(checked), passed=checked)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(args.folder.absolute()), ensure_ascii=False))
