"""Optional local lookup of exact HK registration entries, never a safety checker."""
import argparse
import hashlib
import json
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

URL = "https://www.drugoffice.gov.hk/eps/psi/DrugList.xml"
LIMIT = 20_000_000
WARNING = "仅香港登记快照的成分文字。未核别名、盐型、剂量、禁忌、复方风险或相互作用，不能据此判断合用安全。"


def load(data):
    if len(data) > LIMIT:
        raise ValueError("数据超限")
    text = data.decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("意外 XML 声明")
    root = ElementTree.fromstring(text)
    if root.tag != "drugs" or not root.findtext("lastUpdate"):
        raise ValueError("非预期数据结构")
    day = datetime.strptime(root.findtext("lastUpdate"), "%Y-%m-%d").date().isoformat()
    db = {}
    for r in root.findall("drug"):
        code = r.findtext("permitNo", "").strip()
        names = [v.text.strip() if v.text else "" for v in r.findall("activeIngs/activeIng")]
        product = r.findtext("productName", "").strip()
        holder = r.findtext("regCertHolderName", "").strip()
        if (not re.fullmatch(r"HK-[0-9]{5}", code) or code in db
                or not names or not all(names) or not product or not holder):
            raise ValueError("登记字段不全或重复")
        db[code] = dict(code=code, name=product, holder=holder, ingredients=names)
    if not db:
        raise ValueError("无登记项")
    return day, db


def lookup(db, codes):
    if not 1 <= len(codes) <= 2 or len(set(codes)) != len(codes) or not all(k in db for k in codes):
        raise ValueError("需一至两个不同且存在的完整香港注册号，无法确认时请核原包装")
    result = dict(records=[db[k] for k in codes], caution=WARNING)
    if len(codes) == 2:
        a, b = [{s.casefold() for s in db[k]["ingredients"]} for k in codes]
        result["matching_text_only"] = sorted(a & b)
    return result


def fetch(path):
    dest = path.expanduser().resolve()
    if any((p / ".git").exists() for p in (dest, *dest.parents)):
        raise ValueError("请在仓库之外保存")
    with urllib.request.urlopen(URL, timeout=40) as response:
        data = response.read(LIMIT + 1)
    day, db = load(data)
    info = dict(source=URL, retrieved=datetime.now(timezone.utc).isoformat(), format="XML",
                bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), lastUpdate=day, count=len(db))
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (dest / "registry.xml").open("xb") as f:
        f.write(data)
    with (dest / "receipt.json").open("x", encoding="utf-8") as f:
        json.dump(info, f)
    return info


def read_snapshot(path):
    src = path.expanduser().resolve()
    xml, receipt = src / "registry.xml", src / "receipt.json"
    if xml.is_symlink() or receipt.is_symlink() or xml.stat().st_size > LIMIT:
        raise ValueError("快照不合规")
    data = xml.read_bytes()
    info = json.loads(receipt.read_bytes())
    if info["source"] != URL or info["sha256"] != hashlib.sha256(data).hexdigest():
        raise ValueError("文件和收据不符")
    day, db = load(data)
    if info["lastUpdate"] != day or info["count"] != len(db) or info["bytes"] != len(data):
        raise ValueError("数据口径与收据不符")
    return day, db


def pairs(db):
    """Exactly 24 disjoint product pairs, from a specified registry snapshot."""
    rank = lambda code: hashlib.sha256(("mh7/" + code).encode()).digest()
    keys = sorted((k for k, r in db.items() if 2 <= len(r["ingredients"]) <= 6), key=rank)
    used = set()
    for target in (0, 1, 2):
        count = 0
        for a in keys:
            if a in used:
                continue
            for b in keys:
                if b in used or b == a:
                    continue
                # Reference uses a direct cross-product of source strings, no clinical normalisation.
                same = sorted({x.lower() for x in db[a]["ingredients"] for y in db[b]["ingredients"]
                               if x.lower() == y.lower()})
                if min(2, len(same)) == target:
                    used.update((a, b))
                    count += 1
                    yield [a, b], same
                    break
            if count == 8:
                break
        if count < 8:
            raise ValueError("本次快照缺少可比产品")


def audit(db):
    groups = [0, 0, 0]
    for codes, expected in pairs(db):
        if lookup(db, codes)["matching_text_only"] != expected:
            raise ValueError("与原始登记文本交集不符")
        groups[min(2, len(expected))] += 1
    return dict(no_common_text=groups[0], one=groups[1], multiple=groups[2], caution=WARNING)


def main():
    cli = argparse.ArgumentParser()
    sub = cli.add_subparsers(required=True, dest="cmd")
    for cmd in ("fetch", "check", "audit"):
        p = sub.add_parser(cmd)
        p.add_argument("snapshot", type=Path)
        if cmd == "check":
            p.add_argument("codes", nargs="+")
    args = cli.parse_args()
    if args.cmd == "fetch":
        result = fetch(args.snapshot)
    else:
        day, db = read_snapshot(args.snapshot)
        info = audit(db) if args.cmd == "audit" else lookup(db, args.codes)
        result = dict(lastUpdate=day, source=URL, **info)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
