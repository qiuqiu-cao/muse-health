"""Verify 4 public US SPLs using original frozen bytes or live fixed identifiers."""
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"integrations"))
import muse_db as db

A = "ACETAMINOPHEN"
D = "DEXTROMETHORPHAN HYDROBROMIDE"
P = "PSEUDOEPHEDRINE HYDROCHLORIDE"
C = "CETIRIZINE HYDROCHLORIDE"
CAP = "CAPSULE, LIQUID FILLED"
CHECKS = [
    ("103d109d-f520-409c-8da2-eb6b0fbec891", "16",
     "e04bb147cf015bfcdfaa3f47b5fc80b59a8b679d8f04e5133cd2a30afab9f648",
     {"50580-937": ("TABLET, FILM COATED", None, {A:"500"})}),
    ("3c1cbe58-f5a2-c96e-e063-6294a90a74e6", "2",
     "88e32726100f4a5e6a93bf147e55c480f4a2c93110e018a0034c614106018604",
     {"84126-363": (CAP, "84126-365", {"GUAIFENESIN":"200", P:"30", D:"10", A:"325"}),
      "84126-364": (CAP, "84126-365", {A:"500", D:"15", "DOXYLAMINE SUCCINATE":"6.25", P:"30"})}),
    ("d8aa3b1a-5f63-49db-998c-35cd11bd733f", "12",
     "4221352f1d1e7192563946dc64c98573abeb187505b3acc3d342d2e2af7c4396",
     {"50580-612": ("SUSPENSION", None, {A:"160"})}),
    ("652b0c65-a3f2-4454-9cf2-51a3389282cc", "14",
     "3cd74cc2af868767e33ef3be2ea7f23a2af40ba8b19dcd9495a85335335e9d19",
     {"25000-219": ("TABLET", None, {C:"5"}), "25000-220": ("TABLET", None, {C:"10"}),
      "25000-160": ("TABLET", None, {C:"10"})}),
]


def verify(raw, sid, version, digest, expected):
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("source bytes changed, review separately")
    with patch.object(db, "raw", return_value=raw):
        response, status = db.execute(["product", sid, version])
        stale, failed = db.execute(["product", sid, "1"])
    if status or not failed or "record" in stale:
        raise ValueError("version binding")
    actual = {}
    entries = 0
    for row in response["record"]["products"]:
        ndc = row["ndc"]
        den = dict(value="5",unit="mL") if ndc == "50580-612" else dict(value="1",unit="1")
        names = {}
        for a in row["active"]:
            if (a["denominator"] != den or a["numerator"]["unit"] != "mg" or a["basis"] != "ACTIB"
                    or row["route"] != "ORAL" or a["name"] in names):
                raise ValueError("basis mismatch")
            names[a["name"]] = a["numerator"]["value"]
            entries += 1
        if ndc in actual:
            raise ValueError("duplicate")
        actual[ndc] = (row["form"], (row["kit"] or {}).get("ndc"), names)
    if actual != expected:
        raise ValueError("product mismatch")
    return len(actual), entries


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("pass --live or a directory containing <setid>.xml")
    for s, v, sha, rows in CHECKS:
        data = (db.raw(db.sc.endpoint("spl",s),db.sc.MAX) if sys.argv[1] == "--live"
                else (Path(sys.argv[1])/(s+".xml")).read_bytes())
        print(s, v, *verify(data, s, v, sha, rows))
