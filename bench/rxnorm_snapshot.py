"""Maintenance only: fixed public RxNorm queries. Never read any user product or case."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import threading
import time
import urllib.request

BRANDS = """Advil Aleve Tylenol Motrin Benadryl Claritin Zyrtec Allegra Xyzal
Mucinex Sudafed Flonase Afrin Nexium Prilosec Protonix Pepcid Coumadin Eliquis
Xarelto Pradaxa Plavix Brilinta Lipitor Zocor Crestor Norvasc Cozaar Zestril
Glucophage Jardiance Farxiga Synthroid Cipro Biaxin Zithromax Bactrim
Tamiflu Diflucan Ultram Ambien Xanax Zoloft Prozac Lexapro Celexa
Neurontin Tegretol Dilantin Lasix Aldactone Wellbutrin Effexor Cymbalta
Lyrica Topamax Humira Enbrel Norco Percocet Vicodin Excedrin Augmentin
DayQuil NyQuil Robitussin Coricidin Panadol Voltaren Imodium Januvia
Vytorin Entresto Glucotrol Asacol Fosamax Flomax Singulair Valtrex
Depakote Klonopin Ativan Valium Flexeril Indocin Mobic Celebrex
Clarinex Rhinocort Pulmicort Vibramycin Doryx Astelin Astepro Delsym
Ventolin ProAir Proventil Nasonex Asmanex Unisom Savaysa Rifadin Cardizem
Cartia Tiazac Levaquin Aciphex Prevacid Paxil Corgard Trexall Otrexup
Rasuvo Neoral Sandimmune Gengraf Restasis Gocovri Symmetrel Lopressor
Toprol Zebeta Nitrostat NitroMist Viagra Revatio Zyloprim Aloprim Colcrys
Mitigare Lanoxin Imuran Azasan Orapred Prelone Mucomyst Acetadote
Sinequan Ritalin Adderall Wellcovorin Septra Microzide Ecotrin Bayer
Bufferin Midol Anacin Midrin Corlanor Pristiq Pravachol Fosrenol
Alavert Zyrtec-D Allegra-D Claritin-D Advil-PM Tylenol-PM""".split()
BASE = "https://rxnav.nlm.nih.gov/REST/"
lock = threading.Lock()


def retrieve(cache, path):
    url = BASE + path
    local = cache / (hashlib.sha256(url.encode()).hexdigest() + ".json")
    if local.exists():
        data = json.loads(local.read_bytes())
        if data["url"] != url or hashlib.sha256(data["body"].encode()).hexdigest() != data["sha256"]:
            raise ValueError("cache mismatch")
        return json.loads(data["body"])
    with lock:
        time.sleep(.14)
    with urllib.request.urlopen(url, timeout=15) as response:
        body = response.read(2000000)
    value = json.loads(body)
    record = dict(url=url, retrieved=datetime.now(timezone.utc).isoformat(),
                  sha256=hashlib.sha256(body).hexdigest(), body=body.decode())
    with local.open("x", encoding="utf8") as output:
        json.dump(record, output)
    return value


def query(cache, brand):
    ids = retrieve(cache, f"rxcui.json?name={brand}&search=0")["idGroup"].get("rxnormId", [])
    if len(ids) != 1 or not ids[0].isdigit():
        return None
    key = ids[0]
    prop = retrieve(cache, f"rxcui/{key}/properties.json").get("properties") or {}
    if (prop.get("tty") != "BN" or prop["name"].casefold() != brand.casefold()
            or prop.get("suppress") != "N" or prop.get("rxcui") != key):
        return None
    groups = retrieve(cache, f"rxcui/{key}/related.json?tty=IN")["relatedGroup"]["conceptGroup"]
    found = sorted({(x["name"].casefold(), x["rxcui"]) for g in groups
                    for x in g.get("conceptProperties", []) if x["tty"] == "IN" and x["suppress"] == "N"})
    if not found:
        return None
    return [key, found]


def build(cache):
    cache = cache.resolve()
    if cache.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("use an external cache")
    cache.mkdir(parents=True, exist_ok=True)

    def run(brand):
        try:
            return brand.casefold(), query(cache, brand)
        except (OSError, KeyError, ValueError, TypeError) as error:
            return brand.casefold(), type(error).__name__

    with ThreadPoolExecutor(max_workers=5) as pool:
        rows = dict(pool.map(run, sorted(set(BRANDS))))
    print(json.dumps(rows, sort_keys=True))
    if any(isinstance(v, str) for v in rows.values()):
        raise SystemExit("incomplete source checks, do not update snapshot")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    build(parser.parse_args().cache)
