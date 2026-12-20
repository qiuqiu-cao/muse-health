"""Install or verify the twenty Muse Health files using only Python 3.10+."""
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
                           "fc6702572cea369ffcbdf5b6e87dc2678bbbd1d6df7d715984776ce37dcaac17"),
    "scripts/clinical.py": ("integrations/clinical.py",
                            "fd86088febf3526da2fa678078bbde91627090d06a43e9669578d5f2a0b53836"),
    "scripts/library.py": ("integrations/library.py",
                           "3cdbdbcc039a706e30ddc2c14cb691e6bdfc6fc8b7fd2372f7966b74a1df8883"),
    "scripts/tcm.py": ("integrations/tcm.py",
                       "0d7a106126a466f57138b9cd901eebd563bc0cdf3c8ba790a457d0c2da17e7bd"),
    "scripts/catalog.json.gz": ("integrations/catalog.json.gz",
                                "a1746231fc64b0d95e8e3fb238cc1fa9673ae85ac15ec2e82ed1091be9a4337b"),
    "scripts/imaging.py": ("integrations/imaging.py",
                           "2182693e8119c40f142a7eb43d038bca5087ed075cca6cbe5fae2ee2cf51d787"),
    "scripts/dicom_local.py": ("integrations/dicom_local.py",
                               "acfe4c69dc131b9086123d69f2faefdc0a07f6ce83b1c5b5351432a0ec813f36"),
    "scripts/evidence_ledger.py": ("integrations/evidence_ledger.py",
                                   "ff9a4c148b1519caf915582f5a2e13953e9bc23486bd1c994fad5a38045b987b"),
    "scripts/triage_dx.py": ("integrations/triage_dx.py",
                             "37a0ad2a7b5071e39cb36345a375c016b6782c5ed620a41f71738c827df49724"),
    "scripts/lab_panel.py": ("integrations/lab_panel.py",
                             "dd99e5ca3f02d1969a8bfb6f97fccf7f6d2f0bbe861effb7b5a78fa5714d0a62"),
    "scripts/profile_followup.py": ("integrations/profile_followup.py",
                                    "c6f0981b2e81e38f0584749b126691f78a85e12ffff87dacf4ff36020905060b"),
    "scripts/review.py": ("integrations/review.py",
                          "ec18d212c7839c76705eacbffe05452c7b15781c45fbd8ad929fb8a247ecf94f"),
    "references/diagnosis.md": ("skills/muse-health/references/diagnosis.md",
                                "4bf090eafca3f6e690f82f1f2b29a6ce6aaf72cee1ceb6c87af9cc5d3cc54a14"),
    "references/imaging.md": ("skills/muse-health/references/imaging.md",
                              "f7d73d61f5899ccf45ecd1aa851d713ce4dcbb5dd64f10de4ae62b4de2de394a"),
    "references/medicines.md": ("skills/muse-health/references/medicines.md",
                                "fe3f02dc40adf194ef39cb5a2a5d6cdb39253a7c0641e61207b4819c829a2b8f"),
    "references/wellness.md": ("skills/muse-health/references/wellness.md",
                               "74d624da0e863b6057329e355db4b28a26e9b3f11114cedc73d9e5b0faf46275"),
    "references/evidence.md": ("skills/muse-health/references/evidence.md",
                               "e7879ed50f60ff4a0259a5f46efedf418855cba4bb20c120aac6158b08e69930"),
    "SKILL.md": ("skills/muse-health/SKILL.md",
                 "6faa3d232046b8ffb70ba35a0e3ce0c0b5e04af623d9f14fb530ed73e9e7d819"),
}
KNOWN_SCRIPTS = {
    "scripts/profile_followup.py": {"c87f956483fc3823f7a7bcd1b593ab22c26aa69005866ce78a3c7754ba9b256c", "7218e320a1df2cda5e50729ec04ae1359ef4e1543953a2a2806ce9684511b952", "e3d84588e9e639eefce785a02feca4616a22e9cb53ad0e7db3e3dd19bb9bbedd", "7c5b8c3f17bd5c8f434a46c71eb32acdbbe6091e3fcc1d81e1ce04665a704354"},
    "scripts/lab_panel.py": {"d3f1fdf5971e0a603e5ff8b4607cfc4779851733b972528f2fc4708529f44089", "3920771b3a2f043d2a303de40102d5addd7777339ec7100c960e2c21eada9763", "d3342c7b61a1d9faaac51fdc10296c543a4be28b369482966665150ab2b3007d"},
    "scripts/triage_dx.py": {"bc8ea02e2ea1d23c27ff535272fd33068c614e915382f4220a438b573d10e6ad", "743c95141b71f50c82c4e2ef56dba4158f776d7846f409697ac145abd54c13c3", "a82e28cdf3c02f77f2b77cbfa3afc12276ba27cc1768e6850b2df6104f3b56f6", "cf9ed93032ad120aef0aff6abd09644dc201580e71379882fa93accd29413dac", "0416784a42be39057eca2066e795bc8e79297aaaa1b95d3ba77f55bba9681db9"},
    "scripts/evidence_ledger.py": {"1f5c1c25e731290645f1972cc090be1834f0b13b189c914be30829f025c5725e", "7f72d58c98c28b22950ff458b89ad489c29275929f5947e2dd356c54f28e687f", "1d9996bb56be1c7218ef3e7fcef04062965b2849a29edae9ed120d9fad660454"},
    "scripts/library.py": {"1e8d82354f9cbf634bc5e424ab62271ed0f3547c7ec6b429f8f694d50ad39002", "ab847f70e8157d4cfef7ecb7b44e1185973d347c94a637196044dce48d807e5f"},
    "scripts/clinical.py": {"1b622858619aea5c9db61ee14712b984d4e7efc54bc5f21c71e87e6b01d726e1", "ce155ada1286fa2d2da65f54a572845b7219c3330364064a091de52b349ab7db", "a0ec918863ba0a3bb67cbe2a4f4fe48d0d2234a2ffb66bd3f4c88a31518f5217", "c0a79ad9c5d8d9b2ed34f2feec1914f3a9ccd9c3cefce3dd7bc2bf9ff3ebddd5", "0f5bbf4eb02a8debb7be3189d930e92dcce9fc71b7b0ea3eb5548cc015dceaa2", "73aa53dc59eb4348549eca8cbd482c9285c46d13198d5dba1d37833fc0f97a4e", "a04895550251481b1b1184cd76ae09fdced5ed81fb6aed063250063d78c0ecdf", "249e1cd73e9ad17cfec981cc89c734b79c9551b9905b4439c977dbb7862abfcb", "01a8ea975434d769d0f280b372914f5c9f062b50e0d54234060eeb0d13adb6d0"},
    "scripts/muse_db.py": {"112f1f5deb51f681ae7136d536c0094d2139171cb8d49fb578e1de3501bac1bf", "b4c04111a40d1da805a84090964561bbc9e1cd1e7070a6f2541a3b16d698822f", "9757e26fceb865c5f381482385ee551a2635cf5b8ea29c3c9730dcc2bb6defd7"},
    "scripts/tcm.py": {"01d97192e89c051929772b15b043d26524945a76d625dfa9f62dfb188fc29302", "03cf4f9a02095a663f0403aed9d98a95e93552967bbb8834db4a8eede2a175f7", "673bd8d1e80d3d70c739b4695a008b06d4a60d5b843de3e3d1309bb5c34e9dc9", "dc6c051a56f9128da04c7c97199a077f9187916aa88207cc239ef95b83b8c60d", "753bb9eca489419f678ad2a32e6460c8f889fc3b58ab877791a6b006eaffe6c9", "fb31f64ffd665a3a3b6167e910dd1e0095a9679955cf2cf60a93868d7612a7df", "bc53d0e89fbc0d7c40c7050fc8f40004b37fc257583ab2eaf9670d7a0b7905de"},
    "scripts/review.py": {"ba0bcb45b1ca5fefe1263c2e2a3493bf6a8923e346ee84cc8f3f4b106edf893b", "97b74a1ff31c6212ce16ec0be2abb8b643767cb14d3d111e8864310094c8b20e", "6dbe4db30f75f326ee7ed9f055cd1ec05a9d77e2ffb7c62672bc569c708ffec3", "761519d56d9c14a2f2dd7ab1b699d2b71503bdba0f3f3ef1b595aa95c7331789", "ce0ee10c675884c5f9b6e7a677e5e41dd478a2306c7a517558e9281ca136b8d6", "0c3c85a1667866bc83e2be1b465dce39c9e2674b0826f9ede01cc05ff5e702d6", "da58d0b703f6649070af95d80b3bf7cfc4111c4e866d7898034af74d0cb7c98f", "6efee0f50a59019914979393182be0ad102a8744f1f67c72472c26735d179503", "d314651d89b9dde635fd0e4f6599a80203f2f41a5807a799c704ca57fcf835da", "7458e8660375bf1806a296d86467e851b84ab132d77afc7dcfda5940a5be2779", "d9fd551463b73d4f1a994e931f9de08e563881e78cf67533badbbf2f134c03f7", "c67c251e3656dd84ea8e42559b71dbb3eea3162344be8263b430e493e77a8fd0"},
    "scripts/imaging.py": {"0cc4c53b87f6549448f3e69d1b7d471d7d2533f97c27451d292052b78dace4c8", "2cace626917afb18c288ba848e705a118cdb29eaa0b2395fe2f74bf2a0f6f447", "6361362d1ff2eb4ebca6329ebc525e2be72d85a416dc2b78e119044661c41e39", "fcef3a8df837f431709e581fd4d69a689bf8044bd9fb4f49a1feb064c5928434", "7eb344237f74e94d7c83615755e08caeb454a91bd6d70509368a01dd12470fc3", "668402d4b68754fa6bcd0275834e6f7c731289de0981f6d2dd560dbde0ba1ac3", "0de8c0566befd811ecd64abdeb6bafa9e127bfb9fc8eff3be5f9a39a2d0f86aa"},
    "scripts/dicom_local.py": {"c5fd74169fc81a1fbe273f8dc3cade363804dfb33d5200f494343f36c4160bfd", "acfe4c69dc131b9086123d69f2faefdc0a07f6ce83b1c5b5351432a0ec813f36"},
    "references/diagnosis.md": {"a005021ac3e7a366515631c3be1353def344c224b88b8d935643107db7cacaab", "dbde6eb2523b890b8fa3e6b0872e135b0cfc1a7ddb83ec93397696aa496b52e6", "bd36ce47719f1624442638e31c4f935c6d6f2dca9cee37c75ac08a17b919f404", "f680569748fd9f6db4c409d8d5da8417bb2ea939eef368611b755a45dfb1a2b4", "94e057fb3285108077b9b62af8b2bc22ff0f9067f4304ac03555be6d763b83cb", "2159ca31bcd79a02bc4528cbf5fcabeaefecfeda0d1e3a016b69b37856cfa41b"},
    "references/imaging.md": {"cfaa31e9088da366485b9960d213ba2501dee1be1370eca72a70da06b49faf0b", "aae3ce24422bfdff30d0024bc69542080ae69881fbb8b72724a5f8d43716ef99", "7fb090c760f8fc5d12ddf8abcd54bfc437a9640f6042afb3729185fa7af1e5f2", "f94f194668409b77b0794f6d78b127d70f3427250e12217f1f90f08fc61c7b30"},
    "references/medicines.md": {"33db58815403c9a6aac932af4a571a66762da8eb8d4c98717331473811685c4d", "aebb600f8fca9177f4ef33921cd82275b0d9a654eecf81dcb6bc7192f1e10997", "33d5cb916fb31f364bc12409cc8502349fd8530f2b4fc72125a972c2425235be", "f6ba95484ae27fe811ff24aa3dbe01d8f15d81b9127b8358e731ac97d5c8ee65", "edaa86c01d8351882e36733a85e0e817e18f8200f7c0d4515b9280a7d6fc1d3e"},
    "references/wellness.md": {"a36a858ed178d4d798106e1c7b84375a387ca0bc0e79fe29a2f682ac3903198b", "a2312cd9e92f207a706e187e12ab6ed3776a17dff1cc479450ccd6309fb52652", "619e88cb1299b519ef63c4f9d6ca70722df03b751ac96eab0adf6cd6d10ffffa", "5ab704de5c1571fda9e330aad1d9bbece8529e82ec9a9e39f0a859fbee8b1ea5", "ab3b1ae739281753e53ccddb2b9605dc646d298c431f3873f3b80154c712294e"},
    "references/evidence.md": {"7178fcc0ba0a3d5be9059442087fd47ce7ea2b564abaa82969b746fd003952bb", "d752a676061fd795a320b6de8c8989583662ce71d4be0f4563d1cf6960e3264f", "ed3fb8201ce235c247ada4197367845e74534a89cc97b39227342cb48d9c8065", "d7afe10792b228fabf2e54332a3418c99669546de6989a9e10c7281addfe786f", "385f72e94daf09f9b0083a1ae8eb6c862e7a9139c8d9001e4cfaf58be58d9679", "c2a4a8cb63d469b305247f10fa780f763eb7414d67eda5b5fec638437d42698f", "4e681eace577c5d07c5215717f00b7c5351d24350c8a90a7885726ba1a1d29f9", "87f84a41cd90a3f8fcf13f590d3c0b7f5c91c8933c93ce3c2fad7b22994bc519", "aec3a80e8236702de3d18af20c06313340fd7f0306215e6e5c60aaea76c4f51e"},
}
PREVIOUS = {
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
    print("muse-health 15.0.0-rc6 | 20/20 files verified | runtime and network not tested")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, HTTPException) as error:
        print("Stopped:", str(error) if isinstance(error, ValueError) else type(error).__name__,
              file=sys.stderr)
        sys.exit(1)
