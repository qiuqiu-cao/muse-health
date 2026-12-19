"""Multi-jurisdiction real public drug product verification for Muse Health v13.0.0.

Verifies:
1. 23 real US DailyMed SPLs (27 distinct NDCs across 10 dosage forms, 2 routes, Day/Night kit,
   liquid denominators, OTC combinations, and Rx drugs) with pinned version & SHA-256 bytes,
   plus stale-version rejection.
2. 5 real US DailyMed ACTIM/ACTIR fail-closed controls (proving moiety/reference basis is never guessed).
3. 13 real Hong Kong Drug Office registered products (including cross-product duplicate paracetamol).
4. 10 Mainland China NHSA 2025/2026 formulary PDF physical-page index checks + live Yantai
   historical hospital notice check, plus explicit audit of the CN full-insert API gap (NMPA
   does not expose an open CAPTCHA-free machine API; physical box + local current insert is
   verified via review.py product with local_label and refuses other_market substitution).

Usage:
  python -I -B -X utf8 bench/verify_products_v13.py --live
  python -I -B -X utf8 bench/verify_products_v13.py --offline-only
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))
import library as lib  # noqa: E402
import muse_db as db  # noqa: E402
import review as rv  # noqa: E402

US_ACTIB_CHECKS = [
    ("103d109d-f520-409c-8da2-eb6b0fbec891", "16",
     "e04bb147cf015bfcdfaa3f47b5fc80b59a8b679d8f04e5133cd2a30afab9f648",
     {"50580-937": ("TABLET, FILM COATED", "ORAL", None, {"ACETAMINOPHEN": ("500", "mg", "1", "1")})}),
    ("3c1cbe58-f5a2-c96e-e063-6294a90a74e6", "2",
     "88e32726100f4a5e6a93bf147e55c480f4a2c93110e018a0034c614106018604",
     {"84126-363": ("CAPSULE, LIQUID FILLED", "ORAL", "84126-365",
                    {"GUAIFENESIN": ("200", "mg", "1", "1"),
                     "PSEUDOEPHEDRINE HYDROCHLORIDE": ("30", "mg", "1", "1"),
                     "DEXTROMETHORPHAN HYDROBROMIDE": ("10", "mg", "1", "1"),
                     "ACETAMINOPHEN": ("325", "mg", "1", "1")}),
      "84126-364": ("CAPSULE, LIQUID FILLED", "ORAL", "84126-365",
                    {"ACETAMINOPHEN": ("500", "mg", "1", "1"),
                     "DEXTROMETHORPHAN HYDROBROMIDE": ("15", "mg", "1", "1"),
                     "DOXYLAMINE SUCCINATE": ("6.25", "mg", "1", "1"),
                     "PSEUDOEPHEDRINE HYDROCHLORIDE": ("30", "mg", "1", "1")})}),
    ("d8aa3b1a-5f63-49db-998c-35cd11bd733f", "12",
     "4221352f1d1e7192563946dc64c98573abeb187505b3acc3d342d2e2af7c4396",
     {"50580-612": ("SUSPENSION", "ORAL", None, {"ACETAMINOPHEN": ("160", "mg", "5", "mL")})}),
    ("652b0c65-a3f2-4454-9cf2-51a3389282cc", "14",
     "3cd74cc2af868767e33ef3be2ea7f23a2af40ba8b19dcd9495a85335335e9d19",
     {"25000-219": ("TABLET", "ORAL", None, {"CETIRIZINE HYDROCHLORIDE": ("5", "mg", "1", "1")}),
      "25000-220": ("TABLET", "ORAL", None, {"CETIRIZINE HYDROCHLORIDE": ("10", "mg", "1", "1")}),
      "25000-160": ("TABLET", "ORAL", None, {"CETIRIZINE HYDROCHLORIDE": ("10", "mg", "1", "1")})}),
    ("1c1374e1-890f-48ab-8f93-e84da9d5bf84", "4",
     "4f20a1c71db6741676d3ad974ea25a203773c734855e8fe40d72172940714743",
     {"50332-0152": ("TABLET", "ORAL", None, {"IBUPROFEN": ("200", "mg", "1", "1")})}),
    ("013ef192-5184-b720-e063-6394a90a98c4", "6",
     "3d94f8ebc5b4251c15e8e2152c94c559bea5843bd995b845ef4fcb0111a1644f",
     {"51316-768": ("TABLET", "ORAL", None, {"FEXOFENADINE HYDROCHLORIDE": ("180", "mg", "1", "1")})}),
    ("19afd658-8c67-af44-e063-6394a90abada", "3",
     "dbd2023f3dad7ddd95e232098de1c2f0e9a1f9fa9622f0708319c0a7ef2b408f",
     {"11523-0101": ("SOLUTION", "ORAL", None, {"LORATADINE": ("1", "mg", "1", "mL")})}),
    ("5333562e-9d8e-2618-e063-6394a90a8673", "2",
     "f02adeb6fe216e7e87f3c81d0fbea112fb4006589e237622802191c90b73e8d5",
     {"73581-510": ("SPRAY, METERED", "NASAL", None, {"FLUTICASONE PROPIONATE": ("50", "ug", "1", "1")})}),
    ("5ba1c159-5e1d-68ab-e063-6294a90a9139", "2",
     "0275f8f3afbb4a7592019320cc1ab63f34bc1267a1270ecf0b81030aad1a7dc2",
     {"68071-5323": ("TABLET, FILM COATED", "ORAL", None, {"METFORMIN HYDROCHLORIDE": ("500", "mg", "1", "1")})}),
    ("6d6ee6f8-9650-ff4f-e053-2991aa0acf19", "21",
     "1d0f5b081648e3daa0f5952983b0eb8f27936e5e3a0b98f8d1f43247de02e72f",
     {"70010-491": ("TABLET, EXTENDED RELEASE", "ORAL", None, {"METFORMIN HYDROCHLORIDE": ("500", "mg", "1", "1")}),
      "70010-492": ("TABLET, EXTENDED RELEASE", "ORAL", None, {"METFORMIN HYDROCHLORIDE": ("750", "mg", "1", "1")})}),
    ("3f1c3083-91d1-488c-ad07-b198fda21da6", "18",
     "a3d340e4828a7e5e2e98f07bf870daf0c74da2150fa735aed9657846ecc5c716",
     {"70518-0261": ("TABLET", "ORAL", None, {"WARFARIN SODIUM": ("6", "mg", "1", "1")})}),
    ("7be1f4c1-bb2f-4ded-ae9a-515d2a22f93e", "3",
     "a690a4d63cd1c71cbe4de785d0eddd70b657f53f427f0c5aa35c17ac8c6053b9",
     {"70518-4462": ("TABLET, FILM COATED", "ORAL", None, {"APIXABAN": ("5", "mg", "1", "1")})}),
    ("3ea6a90b-8cb1-46b0-9ff7-be7090245e53", "10",
     "c8bdd1ad47b680410739baa8f71a59f29827f41db82062ad67be5d107cf4f28e",
     {"11523-0102": ("TABLET, EXTENDED RELEASE", "ORAL", None,
                     {"LORATADINE": ("10", "mg", "1", "1"),
                      "PSEUDOEPHEDRINE SULFATE": ("240", "mg", "1", "1")})}),
    ("40ad8261-d01d-436b-83b4-1b7c987573db", "11",
     "3966f194bb76a89721318373cd99bb55eb458a64ba2529f68d549d7ad93e4231",
     {"11523-7158": ("CAPSULE, GELATIN COATED", "ORAL", None,
                     {"DEXTROMETHORPHAN HYDROBROMIDE": ("10", "mg", "1", "1"),
                      "GUAIFENESIN": ("200", "mg", "1", "1")})}),
    ("d956f1b8-91f8-424b-bb6c-704c445b6f4c", "4",
     "6fe5dc69dd4b6e32802e44a4948fcdf54ac3389d83b2d4616fc69dab6e782a0d",
     {"55319-918": ("SOLUTION", "ORAL", None, {"DIPHENHYDRAMINE HYDROCHLORIDE": ("12.5", "mg", "5", "mL")})}),
    ("599ea6c8-03ad-536e-e053-2991aa0a83a3", "9",
     "d86731e4edd425ca8ea37f64e339e8cdee6df51257910599117bf4eee5b4fed8",
     {"0280-6090": ("TABLET", "ORAL", None,
                    {"PSEUDOEPHEDRINE HYDROCHLORIDE": ("120", "mg", "1", "1"),
                     "NAPROXEN SODIUM": ("220", "mg", "1", "1")})}),
    ("59442de1-7cf0-35f6-e063-6294a90a57d7", "2",
     "25636a7eb3a3efefe668dd30635e183d685054bb95f612bef0fc0926f8bc86fa",
     {"73352-231": ("CAPSULE", "ORAL", None, {"GABAPENTIN": ("200", "mg", "1", "1")})}),
    ("1a1f41c4-5430-4cff-873e-6547dadc8779", "14",
     "f89872ee4cf2128b3315ce9ed2836b02520becae425a5359e9b01845c6e9aba4",
     {"49035-543": ("TABLET, FILM COATED", "ORAL", None,
                    {"ACETAMINOPHEN": ("325", "mg", "1", "1"),
                     "DIPHENHYDRAMINE HYDROCHLORIDE": ("25", "mg", "1", "1"),
                     "PHENYLEPHRINE HYDROCHLORIDE": ("5", "mg", "1", "1")})}),
    ("44da0d8c-4a12-4122-99da-781e2809e1a8", "5",
     "e8f7812d0cc01412cee2c1b365de9e8158578c652f161583fbc3434b1f460b6b",
     {"50332-0141": ("TABLET, FILM COATED", "ORAL", None,
                     {"GUAIFENESIN": ("100", "mg", "1", "1"),
                      "PHENYLEPHRINE HYDROCHLORIDE": ("5", "mg", "1", "1"),
                      "ACETAMINOPHEN": ("325", "mg", "1", "1"),
                      "DEXTROMETHORPHAN HYDROBROMIDE": ("10", "mg", "1", "1")})}),
    ("3b84746f-05ab-4f88-b9ae-efb8c5dfc233", "11",
     "3608582da20503231f998b6ea9ebe1045c7ddce1e9cb0eb27cf93226788ce4a3",
     {"68196-901": ("TABLET, DELAYED RELEASE", "ORAL", None, {"ASPIRIN": ("81", "mg", "1", "1")})}),
    ("5592d0f0-03fd-c914-e063-6294a90a2826", "2",
     "40b924caba054a85687915dbce863aaf450261ea8dbfa33284314c64faa308c8",
     {"82725-4047": ("TABLET", "ORAL", None, {"FAMOTIDINE": ("20", "mg", "1", "1")})}),
    ("ae7cf41e-b618-d6bb-e053-2a95a90a6692", "6",
     "ab848f7dc57299780047612489bc367413833824a98195e370568b38aefaa6b7",
     {"11523-0038": ("TABLET", "ORAL", None,
                     {"DEXTROMETHORPHAN HYDROBROMIDE": ("10", "mg", "1", "1"),
                      "ACETAMINOPHEN": ("325", "mg", "1", "1"),
                      "CHLORPHENIRAMINE MALEATE": ("2", "mg", "1", "1")})}),
    ("afd2d1ba-e7af-4e4e-8b7e-a9f72612fc97", "20",
     "e9e5ff3be2dfd6e43e36a9e6095f4601655940418f1e28d183df72ddec12d3ef",
     {"83245-053": ("SUSPENSION", "ORAL", None, {"LOSARTAN POTASSIUM": ("10", "mg", "1", "mL")})}),
]

# Real live SPLs using ACTIM (active moiety) or ACTIR (reference substance) -> MUST fail closed!
US_FAIL_CLOSED_CONTROLS = [
    ("44b22f6f-5731-4dfe-af33-4e4e54fc3af5", "2", "ACTIM"),
    ("c9e89324-0834-4434-8168-b4f2fa1e0a08", "2", "ACTIM"),
    ("b0bbab86-6789-4ffb-8f84-ee91b69fdb34", "9", "ACTIM"),
    ("66404ced-5ef4-4a31-9276-8c6f86add61c", "4", "ACTIM"),
    ("7a7ade79-0165-4e31-b84e-667416c00c7e", "15", "ACTIR"),
]

HK_REAL_CHECKS = [
    ("HK-46805", "HK-69192", ["paracetamol"]),
    ("HK-61573", "HK-51571", []),
    ("HK-67140", "HK-58683", []),
    ("HK-65267", "HK-56639", []),
    ("HK-61443", "HK-68180", []),
    ("HK-64389", "HK-60671", []),
    ("HK-56233", None, None),
]

CN_NHSA_NAMES = [
    "对乙酰氨基酚", "布洛芬", "西替利嗪", "氯雷他定", "奥美拉唑",
    "二甲双胍", "华法林", "阿哌沙班", "阿托伐他汀", "感冒灵",
]


def verify_us_spl(raw, sid, ver, expected_sha, expected_prods):
    actual_sha = hashlib.sha256(raw).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(f"SPL bytes changed for {sid} v{ver}: {actual_sha}")
    with patch.object(db, "raw", return_value=raw):
        res, rc = db.execute(["product", sid, ver])
        stale, rc_stale = db.execute(["product", sid, "999999"])
    if rc != 0 or rc_stale == 0 or "record" in stale:
        raise ValueError(f"version binding failed for {sid}")
    actual = {}
    for row in res["record"]["products"]:
        ings = {
            a["name"]: (a["numerator"]["value"], a["numerator"]["unit"],
                        a["denominator"]["value"], a["denominator"]["unit"])
            for a in row["active"]
        }
        actual[row["ndc"]] = (row["form"], row["route"], (row["kit"] or {}).get("ndc"), ings)
    if actual != expected_prods:
        raise ValueError(f"product mismatch for {sid}: got {actual}")
    return len(actual), sum(len(v[3]) for v in actual.values())


def verify_cn_offline():
    cn_data = lib.load()["cn"]
    nhsa_hits = {}
    for name in CN_NHSA_NAMES:
        ed = lib.formulary(dict(name=name, as_of="2026-12-19"), cn_data)["editions"]
        if ed["2025"]["total_pages"] < 1 or ed["2026"]["total_pages"] < 1:
            raise ValueError(f"NHSA missing expected pages for {name}")
        nhsa_hits[name] = dict(p2025=ed["2025"]["first_10_pages"], p2026=ed["2026"]["first_10_pages"])
    # Structural CN box vs other_market substitution MUST fail closed
    cn_box = dict(market="CN", code="国药准字H00000001", title="示例复方感冒灵", holder="示例药厂",
                  form="颗粒", route="口服", release="普通",
                  ingredients=[["对乙酰氨基酚", "200", "mg", "1", "袋"], ["马来酸氯苯那敏", "4", "mg", "1", "袋"]])
    sub = rv.process("product", dict(safety="clear", source="other_market", complete=True,
                                     observed=cn_box, reference=cn_box))
    if sub["state"] != "unverified":
        raise ValueError("other_market substitution failed to block")
    ok = rv.process("product", dict(safety="clear", source="local_label", complete=True,
                                    observed=cn_box, reference=cn_box))
    if ok["state"] != "fields_agree":
        raise ValueError("local_label CN verification failed")
    return dict(
        nhsa_verified=len(nhsa_hits),
        cn_local_label_contract="ok",
        cn_other_market_blocked="ok",
        cn_full_insert_api_gap="NMPA 不提供免验证码开放机器接口；完整中文说明书须由用户拍清本盒并核当地现行官方说明书，严禁用美国/香港标签替代。",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--live", action="store_true")
    group.add_argument("--offline-only", action="store_true")
    args = parser.parse_args()

    summary = dict(cn_offline=verify_cn_offline())
    if args.offline_only:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    us_ndcs = 0
    us_entries = 0
    for sid, ver, sha, expected in US_ACTIB_CHECKS:
        raw = db.raw(db.sc.endpoint("spl", sid), db.sc.MAX)
        n_ndc, n_ing = verify_us_spl(raw, sid, ver, sha, expected)
        us_ndcs += n_ndc
        us_entries += n_ing

    fail_closed_ok = 0
    for sid, ver, basis in US_FAIL_CLOSED_CONTROLS:
        res, rc = db.execute(["product", sid, ver])
        if rc == 0 or res.get("status") != "unverified":
            raise ValueError(f"Expected fail-closed for {basis} SPL {sid}, got {res}")
        fail_closed_ok += 1

    # Single fetch of live HK DrugList.xml, then verify all 13 unique HK codes offline against that snapshot
    hk_raw = db.raw(db.hk.URL, db.hk.LIMIT)
    hk_day, hk_prods = db.hk.load(hk_raw)
    hk_checked = set()
    for a, b, expected_common in HK_REAL_CHECKS:
        codes = [a] if b is None else [a, b]
        res = db.hk.lookup(hk_prods, codes)
        if len(res["records"]) != len(codes):
            raise ValueError(f"HK lookup mismatch for {codes}")
        if expected_common is not None and res["matching_text_only"] != expected_common:
            raise ValueError(f"HK common mismatch for {codes}: {res['matching_text_only']}")
        hk_checked.update(codes)

    cn_hist, cn_rc = db.execute(["cn-history", "H42020607"])
    if cn_rc != 0 or cn_hist["record"]["total"] < 1:
        raise ValueError(f"cn-history failed: {cn_hist}")

    summary.update(
        us_dailymed=dict(
            spls_verified=len(US_ACTIB_CHECKS),
            ndcs_verified=us_ndcs,
            active_ingredient_entries=us_entries,
            actim_actir_fail_closed=fail_closed_ok,
        ),
        hk_drug_office=dict(
            last_update=hk_day,
            total_registry_size=len(hk_prods),
            products_verified=len(hk_checked),
            codes=sorted(hk_checked),
        ),
        cn_historical_live=dict(
            code="H42020607",
            matches=cn_hist["record"]["total"],
            scope=cn_hist["record"]["scope"],
        ),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
