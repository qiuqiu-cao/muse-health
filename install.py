"""Install or verify the thirteen Muse Health files using only Python 3.10+."""
import argparse
import hashlib
import os
import re
import stat
import sys
import tempfile
import urllib.request
import zipfile
from http.client import HTTPException
from pathlib import Path

BASE = "https://raw.githubusercontent.com/qiuqiu-cao/muse-health/"
ROOT = Path(__file__).resolve().parent
MAX = 2_500_000
# Write the entry point last. Keys are paths under the installed skill only.
FILES = {
    "scripts/hk_registry.py": ("integrations/hk_registry.py",
                               "83684362dc47f3721dda85afb54ea4e9e940d450a147225493f0e4a2b5959491"),
    "scripts/source_check.py": ("integrations/source_check.py",
                                "0143a1ffa4b7df9f67321079fe239be46a20805e70c14b3a1e1bc45d9d2be993"),
    "scripts/muse_db.py": ("integrations/muse_db.py",
                           "9757e26fceb865c5f381482385ee551a2635cf5b8ea29c3c9730dcc2bb6defd7"),
    "scripts/clinical.py": ("integrations/clinical.py",
                            "249e1cd73e9ad17cfec981cc89c734b79c9551b9905b4439c977dbb7862abfcb"),
    "scripts/library.py": ("integrations/library.py",
                           "3cdbdbcc039a706e30ddc2c14cb691e6bdfc6fc8b7fd2372f7966b74a1df8883"),
    "scripts/tcm.py": ("integrations/tcm.py",
                       "fb31f64ffd665a3a3b6167e910dd1e0095a9679955cf2cf60a93868d7612a7df"),
    "scripts/catalog.json.gz": ("integrations/catalog.json.gz",
                                "a1746231fc64b0d95e8e3fb238cc1fa9673ae85ac15ec2e82ed1091be9a4337b"),
    "scripts/review.py": ("integrations/review.py",
        "da58d0b703f6649070af95d80b3bf7cfc4111c4e866d7898034af74d0cb7c98f"),
    "references/diagnosis.md": ("skills/muse-health/references/diagnosis.md",
        "f680569748fd9f6db4c409d8d5da8417bb2ea939eef368611b755a45dfb1a2b4"),
    "references/medicines.md": ("skills/muse-health/references/medicines.md",
        "f6ba95484ae27fe811ff24aa3dbe01d8f15d81b9127b8358e731ac97d5c8ee65"),
    "references/wellness.md": ("skills/muse-health/references/wellness.md",
        "5ab704de5c1571fda9e330aad1d9bbece8529e82ec9a9e39f0a859fbee8b1ea5"),
    "references/evidence.md": ("skills/muse-health/references/evidence.md",
        "d7afe10792b228fabf2e54332a3418c99669546de6989a9e10c7281addfe786f"),
    "SKILL.md": ("skills/muse-health/SKILL.md",
                 "c32e724e08e9183ec2904a47b7a41ad5fb050c6ca194c10472050f041dc0a76b"),
}
KNOWN_SCRIPTS = {
    "scripts/library.py": {"1e8d82354f9cbf634bc5e424ab62271ed0f3547c7ec6b429f8f694d50ad39002", "ab847f70e8157d4cfef7ecb7b44e1185973d347c94a637196044dce48d807e5f"},
    "scripts/clinical.py": {"73aa53dc59eb4348549eca8cbd482c9285c46d13198d5dba1d37833fc0f97a4e", "a04895550251481b1b1184cd76ae09fdced5ed81fb6aed063250063d78c0ecdf"},
    "scripts/muse_db.py": {"112f1f5deb51f681ae7136d536c0094d2139171cb8d49fb578e1de3501bac1bf", "b4c04111a40d1da805a84090964561bbc9e1cd1e7070a6f2541a3b16d698822f"},
}
PREVIOUS = {
    "61d94134a2218d71702ad121bcb34422e407c0c1993a94ccf051c73e6b4d156c",  # 12.0 text-only build
    "3e6ec0245d6075dc8297b52b7e2d96cbc09121cca675cf0dee8b9b6568c47716",  # 11.0
    "ff40a931280994a8d173269911061b30f0a3a003992e952b0151932441d60e71",  # 10.0
    "627eba991910dccf2c01957e63c272120f9c6c6e27800d54679ee44f61085bba",  # 9.0
    "f438964d7ea78bafcafb38ce4654f0ad47feba4f636323ee76e4d85d6e783810",  # 8.1
    "d5382a3534a31e760bc74a5e7a3525dc08f6e7658ace685ae2e64d966c465d09",  # 8.0
    "5ae16704083b563516603e52288697ca6bf8548f8e5eaced65d9aced2581a8e1",  # 7.0
    "914330348335672ca1c34d45fc539f9131562737c30af4804dc968143d65fc00",  # 6.0
    "5bba1f069c429db4f6f36aa5bd667dfd03d09ef5ecf1a91433af6d6118c2989e",  # 5.1
    "a3a10aa263cd157dece453be3880c8d396fe6fac8c815a2e3a33da3e37f81249",  # 5.0
    "725bd1e4f2dc2250eb8591ec7d43d0b5a798b013b9d87456d05f734ef59e89db",  # 4.3
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("unexpected redirect")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def download(ref, path):
    url = BASE + ref + "/" + path
    with urllib.request.build_opener(NoRedirect).open(url, timeout=25) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError("unexpected source")
        return response.read(MAX + 1)


def payload(local, ref):
    if not re.fullmatch(r"main|[a-f0-9]{40}", ref):
        raise ValueError("expected main or full lowercase commit")
    result = {}
    for key, (path, expected) in FILES.items():
        data = (ROOT / path).read_bytes() if local else download(ref, path)
        if len(data) > MAX or digest(data) != expected:
            raise ValueError("source checksum mismatch for " + key)
        result[key] = data
    return result


def inspect_path(path, directory):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return False
    if (stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 1024
            or (directory and not stat.S_ISDIR(st.st_mode))
            or (not directory and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > MAX))):
        raise ValueError("unexpected link, file or directory")
    return True


def check_root(target):
    if (not target.is_absolute() or target.name != "muse-health" or ".." in target.parts
            or target in (ROOT, ROOT / "skills" / "muse-health")):
        raise ValueError("use the absolute skill directory ending in muse-health, outside the checkout")
    for parent in reversed(target.parents):
        if not inspect_path(parent, True):
            raise ValueError("choose an existing parent directory")
    inspect_path(target, True)
    inspect_path(target / "scripts", True)
    inspect_path(target / "references", True)


def current(path):
    return path.read_bytes() if inspect_path(path, False) else None


def verify(target):
    check_root(target)
    for key, (_, expected) in FILES.items():
        data = current(target / key)
        if data is None or digest(data) != expected:
            raise ValueError("missing or modified file " + key)


def replace(path, data):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def install(target, *, local=False, ref="main", upgrade=False):
    check_root(target)
    old = {key: current(target / key) for key in FILES}
    changes = []
    for key, data in old.items():
        if data is not None:
            identity = digest(data)
            if identity == FILES[key][1]:
                continue
            known = PREVIOUS if key == "SKILL.md" else KNOWN_SCRIPTS.get(key, set())
            if not upgrade or identity not in known:
                raise ValueError("refusing to overwrite " + key + " (unknown file or missing --upgrade)")
        changes.append(key)
    if not changes:
        verify(target)
        return
    bundle = payload(local, ref)
    written = []
    try:
        for key in changes:
            check_root(target)
            path = target / key
            if current(path) != old[key]:
                raise ValueError("destination changed during install")
            target.mkdir(mode=0o700, exist_ok=True)
            path.parent.mkdir(mode=0o700, exist_ok=True)
            replace(path, bundle[key])
            written.append(key)
        verify(target)
    except BaseException:
        failed = []
        for key in reversed(written):
            try:
                check_root(target)
                path = target / key
                if current(path) != bundle[key]:
                    raise ValueError("destination changed")
                if old[key] is None:
                    path.unlink()
                else:
                    replace(path, old[key])
            except (ValueError, OSError):
                failed.append(key)
        if failed:
            raise ValueError("incomplete rollback, check " + ", ".join(failed))
        raise


def pack(path):
    bundle = payload(True, "main")
    with zipfile.ZipFile(path, mode="x") as archive:
        for key, data in bundle.items():
            info = zipfile.ZipInfo("muse-health/" + key)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_STORED)
    print("ZIP SHA-256", digest(path.read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--target", type=Path)
    dest.add_argument("--pack", type=Path, help="create a ZIP from a local source checkout")
    parser.add_argument("--upgrade", action="store_true", help="replace recognized earlier skill files only")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local", action="store_true", help="use an adjacent source checkout")
    mode.add_argument("--ref", help="use one exact GitHub commit")
    mode.add_argument("--verify", action="store_true", help="offline readback only")
    opts = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("Python 3.10+ required")
    if opts.pack:
        if opts.verify or opts.upgrade or opts.ref or opts.local:
            parser.error("use --pack alone")
        pack(opts.pack)
        return
    if opts.verify:
        verify(opts.target)
    else:
        install(opts.target, local=opts.local, ref=opts.ref or "main", upgrade=opts.upgrade)
    print("muse-health 12.0.0 | 13/13 files verified | runtime and network not tested")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, HTTPException) as error:
        print("Stopped:", str(error) if isinstance(error, ValueError) else type(error).__name__,
              file=sys.stderr)
        sys.exit(1)
