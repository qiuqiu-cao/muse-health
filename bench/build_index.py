"""Rebuild the licensed Orphadata projection and hashed CN formulary page finder offline."""
import argparse
from collections import defaultdict
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import unicodedata
from xml.etree import ElementTree as ET

RAW = {
    "orpha.xml": "4f44e8a61201399911aa1ba44a293c0ccaa5ce11272c47d40862255cb72f6b32",
    "nh25.pdf": "82b249771d25f42b372093ab6be76192754ceb67a0b7309f5da0d5e284842dc3",
    "nh26.pdf": "cb0ae8d4f437481643a8955518a85a3a045b0ad34561788d05bb88110bb94e88",
}
ORPHA = "https://www.orphadata.com/data/xml/en_product4.xml"
PDF = "https://www.nhsa.gov.cn/module/download/downfile.jsp?classid=0&filename="
DOCS = {
    "2025": ("a32f9f2f3fc046afaf08471f87456ce3.pdf", 202, "2026-01-01",
             "https://www.nhsa.gov.cn/art/2025/12/7/art_53_18971.html"),
    "2026": ("95cee7b0c6544c0390fd4263456b5afd.pdf", 186, "2027-01-01",
             "https://www.nhsa.gov.cn/art/2026/11/14/art_104_23384.html"),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(folder, name):
    path = folder/name
    if path.is_symlink() or sha(path.read_bytes()) != RAW[name]:
        raise ValueError("missing or unexpected bytes for "+name)
    return path


def phenotypes(folder):
    root = ET.parse(checked(folder, "orpha.xml")).getroot()
    if root.findtext("Availability/Licence/ShortIdentifier") != "CC-BY-4.0":
        raise ValueError("licence changed")
    terms, records, frequencies = {}, {}, []
    count = 0
    for row in root.findall("./HPODisorderSetStatusList/HPODisorderSetStatus/Disorder"):
        code, name = row.findtext("OrphaCode"), row.findtext("Name")
        if not code.isdigit() or code in records or not name:
            raise ValueError("unexpected ORPHA record")
        associations = []
        for entry in row.findall("HPODisorderAssociationList/HPODisorderAssociation"):
            hp, term = entry.findtext("HPO/HPOId"), entry.findtext("HPO/HPOTerm")
            freq = entry.findtext("HPOFrequency/Name")
            if not re.fullmatch(r"HP:[0-9]{7}", hp) or not term or terms.setdefault(hp, term) != term:
                raise ValueError("unexpected HPO record")
            if freq not in frequencies:
                frequencies.append(freq)
            associations.append([hp, frequencies.index(freq)])
            count += 1
        records[code] = [name, row.findtext("DisorderType/Name"), associations]
    if (len(records), len(terms), count) != (4357, 8758, 116664):
        raise ValueError(f"changed annotation counts {len(records)} {len(terms)} {count}")
    return dict(credit="Orphanet © 2026, Orphadata product 4. Selected fields, frequency labels preserved. "
                       "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ · "
                       "Human Phenotype Ontology Consortium, terms as supplied 2026-06-23. "
                       "https://hpo.jax.org/ · doi:10.1093/nar/gkad1005",
                source=ORPHA, date=root.get("date"), sha256=RAW["orpha.xml"],
                terms=terms, records=records, frequencies=frequencies, associations=count)


def directory(folder, year):
    filename, pages, starts, link = DOCS[year]
    name = "nh"+year[2:]+".pdf"
    text = subprocess.check_output(["pdftotext", "-enc", "UTF-8", "-layout",
                                    str(checked(folder, name)), "-"]).decode("utf-8")
    blocks = text.split("\f")
    if len(blocks) != pages+1 or blocks[-1].strip() or not all(p.strip() for p in blocks[:-1]):
        raise ValueError("PDF pagination changed")
    index = defaultdict(set)
    for number, body in enumerate(blocks[:-1], 1):
        clean = "".join(unicodedata.normalize("NFKC", body).casefold().split())
        for seq in re.findall(r"[a-z0-9\u3400-\u9fff]{2,}", clean):
            for n in (2, 3):
                for i in range(len(seq)-n+1):
                    index[sha(seq[i:i+n].encode())[:16]].add(number)
    return dict(start=starts, notice=link, source=PDF+filename, sha256=RAW[name], pages=pages,
                grams={k: sorted(s) for k, s in index.items()})


def build(folder):
    obj = dict(rare=phenotypes(folder), cn={year: directory(folder, year) for year in DOCS})
    data = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0, compresslevel=9) as fh:
        fh.write(data)
    return out.getvalue()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("raw", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    content = build(args.raw)
    with args.output.open("xb") as stream:
        stream.write(content)
    print(len(content), sha(content))
