"""Fetch and verify the single online Muse Health skill using Python 3.10+."""
import argparse
import hashlib
import os
import re
import stat
import sys
import tempfile
import urllib.request
from http.client import HTTPException
from pathlib import Path

BASE = "https://raw.githubusercontent.com/qiuqiu-cao/muse-health/"
ROOT = Path(__file__).resolve().parent
MAX = 2_500_000
FILES = {"SKILL.md": ("skills/muse-health/SKILL.md", "485c3d692754750db7459153d357ffd1ab2c5259ed01c63f777a351c20b7a0c8")}
PREVIOUS = {
    "2bcb9a8348c50fe83615d3ff2f3b7d146a0cabc4638e6593c6fdec563a20b00f",  # 16.0.0-rc5 online
    "a36e8ab3cca19533c7068428c966254059ade1d1f1a4302246207eeed7b699f5",  # 16.0.0-rc4 online
    "3c1464f239724e1bbd0ac99c1deab89d5666b0f1fb205dab2eb8949a0a7b5c37",  # 16.0.0-rc3 online
    "66cc1c77cc95c8eeef9c726d373a0c26b71bc3829b18716c20b23c2fad8e2852",  # 16.0.0-rc2 online
    "ca948da1c593f679cd1061385287c928089dbaa09c34b5bfac172bf4aff7f8fb",  # 16.0.0-rc1
    "939d131b1e7b4a1fb07b4ae8e053c47945434f182d2d1b0032d7e45ec1ef45f8",  # 15.0.0-rc9 online
    "7404a836e5ecb508fa6e66f80d2a3d28a2acaba6f1e563beded3ed1b10e4e1ad",  # RC8 online
    "24ffa9d7d3f8d5959de3b495e42f1bea836ee7742cb8d1236cca5b3f6426cb55",  # RC7 online
    "6faa3d232046b8ffb70ba35a0e3ce0c0b5e04af623d9f14fb530ed73e9e7d819",  # RC6 modular
    "f3431d209243e1c9114cd078e358a62f956774166728ccba0694ea1d1c5427ce",  # 15.0.0-rc6 text-only
    "c2b620f5f7c98b5aa442dfee118da36764f5479a987ea2ed3f3da8ce6e7a83b8",  # 15.0.0-rc5 modular
    "a129aa08267714c3bb3ce4147d24b4eabc076214dc28d99f03c207b709ffaf65",  # 15.0.0-rc5 text-only
    "a3af8f50cca239f3e949e771417458a8095c10476961c4df6534746646395c0d",  # 15.0.0-rc4 modular
    "9a9fb4f243db775aabc7cfbd473c16128d095d69902106a4dce274149de2b26b",  # 15.0.0-rc4 text-only
    "63a35d53719a3786ffb643b41c64c7e61308e096224984c58a99b20283c6a756",  # 15.0.0-rc3 modular
    "293bbcbf13f854bcf893ae06a4a56a4bdb88300f0b7ef3737acfba0fbf26e13c",  # 15.0.0-rc3 text-only
    "cbff021ff52d492dcccbc845fb52663fe812e216be0f3321497ac07eea85402a",  # 15.0.0-rc2 modular
    "246eb5748c6687c40a7c5663e97d315c137cfc424413e35249b80b581e88c914",  # 15.0.0-rc2 text-only
    "79c3eb662b8e9bf437c4bc68043e294b47afb9a8b2f5494b3e20780398287933",  # 15.0.0-rc1 modular
    "40b0080ab939de6a9d723579e1d379868306bcf9e778b6bff233486569afa149",  # 15.0.0-rc1 text-only
    "7e39eb057eab6df491d68aae98dab2bac402e55c706fd82788346c637702b3df",  # 14.0.0 modular (9af188a)
    "ab3464b8a3d4068f27c490338b274b94151e712ba349115b0a5570938af36c8d",  # 14.0.0 text-only
    "071beee86d7fa8166cc9020679b00b15dd2d9865662fa6062fec0decd16c57dc",  # 14.0.0-rc3 modular
    "ba7017083554040bc74034599c370e75d36f00e22cb891b064bd6e3909892440",  # 14.0.0-rc3 text-only build
    "c6db2d534d0ed16a96433f971aec26dd7d98a385cb8cd4907b0f120afdb11e98",  # 14.0.0 prior candidate modular SKILL.md (28a7465/1201c41)
    "58dc886aaf213b9fc4ab10cf944d5ec4bb6f8702b4353d6c1e120365c2c35a7a",  # 14.0.0 prior candidate text-only build (1201c41)
    "4d42e28d69e9a7d78d01a918d2b0df7eb00f0e3504330908ef6c2874171830bb",  # 14.0.0 prior candidate text-only build (28a7465)
    "6df684e7127053400dd70f24a58408a7b1607fa7b39b1414b3c5314bb63a1240",  # 13.0 text-only build (dd8c52b)
    "3a2253b18a825400183e9d1afbeb6bba83937a42ad12c37b8ee9448ba5b66ee8",  # 13.0 modular SKILL.md (dd8c52b)
    "49b52c993054d25ffc3782379e4b7668315955c2a4a37e130d041770ce709512",  # 13.0 modular SKILL.md (2da389a)
    "f04409046e9247888bd5c83d8fce9e583f76f740898bdd5d7cf6fd4117d1ff87",  # 13.0 text-only build (2da389a)
    "c32e724e08e9183ec2904a47b7a41ad5fb050c6ca194c10472050f041dc0a76b",  # 12.0 modular SKILL.md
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


def payload(ref):
    if not re.fullmatch(r"[a-f0-9]{40}", ref):
        raise ValueError("use an exact 40-character GitHub commit")
    path, expected = FILES["SKILL.md"]
    data = download(ref, path)
    if len(data) > MAX or digest(data) != expected:
        raise ValueError("source checksum mismatch")
    return {"SKILL.md": data}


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


def install(target, *, ref, upgrade=False):
    check_root(target)
    bundle = payload(ref)
    old = {key: current(target / key) for key in FILES}
    changes = []
    for key, data in old.items():
        if data is not None:
            identity = digest(data)
            if identity == FILES[key][1]:
                continue
            if not upgrade or identity not in PREVIOUS:
                raise ValueError("refusing to overwrite " + key + " (unknown file or missing --upgrade)")
        changes.append(key)
    if not changes:
        verify(target)
        return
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--ref", required=True, help="full GitHub commit, also required for readback")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--upgrade", action="store_true", help="replace a recognized earlier entry only")
    action.add_argument("--verify", action="store_true", help="check the remote and installed entry")
    opts = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("Python 3.10+ required")
    if opts.verify:
        check_root(opts.target)
        payload(opts.ref)
        verify(opts.target)
    else:
        install(opts.target, ref=opts.ref, upgrade=opts.upgrade)
    print("muse-health 16.0.0-rc2 | online SKILL.md verified | Muse runtime and clinical sources unverified")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, HTTPException) as error:
        print("Stopped:", str(error) if isinstance(error, ValueError) else type(error).__name__,
              file=sys.stderr)
        sys.exit(1)
