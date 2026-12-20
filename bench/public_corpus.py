"""Offline research only. Do not use for clinical decisions or as a Muse plugin."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
import urllib.request
from zipfile import ZipFile

import numpy as np

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "corpus_sources.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.write_bytes((json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode())


def verify(path, spec):
    with path.open("rb") as source:
        if (path.stat().st_size != spec["bytes"] or
                hashlib.file_digest(source, "sha256").hexdigest() != spec["sha256"]):
            raise ValueError(f"source mismatch: {path.name}")


def prepare(root, fetch):
    if root.is_relative_to(HERE.parent):
        raise ValueError("Use an external directory, outside the repository")
    raw = root / "sources"
    raw.mkdir(parents=True, exist_ok=True)
    for name, spec in read(MANIFEST).items():
        path = raw / name
        if not path.exists() and fetch:
            request = urllib.request.Request(spec["url"], headers={"User-Agent": "MuseHealth-bench/1"})
            with tempfile.NamedTemporaryFile(dir=raw, delete_on_close=False) as tmp:
                with urllib.request.urlopen(request, timeout=90) as response:
                    while block := response.read(1024 * 1024):
                        tmp.write(block)
                        if tmp.tell() > spec["bytes"]:
                            raise ValueError("unexpected download size")
                tmp.close()
                verify(Path(tmp.name), spec)
                path.hardlink_to(tmp.name)
        verify(path, spec)
    return raw


def patients(raw, split, first=False):
    if split not in ("train", "validate"):
        raise ValueError("test archive stays sealed")
    name = f"release_{split}_patients"
    with ZipFile(raw / (name + ".zip")) as archive, archive.open(name) as stream:
        rows = csv.reader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline=""))
        if next(rows)[3:] != ["PATHOLOGY", "EVIDENCES", "INITIAL_EVIDENCE"]:
            raise ValueError("unexpected CSV header")
        for _, _, _, label, evidence, initial in rows:
            if not label or not evidence.startswith("['") or not evidence.endswith("']"):
                raise ValueError("bad patient row")
            if first:
                if not initial.startswith("E_"):
                    raise ValueError("invalid initial evidence")
                yield label, [initial]
                continue
            features = sorted(set(evidence[2:-2].split("', '")))
            if any(not item.startswith("E_") or "'" in item or "\0" in item for item in features):
                raise ValueError("unexpected evidence")
            yield label, features


def signature(tokens):
    return hashlib.sha256("\0".join(tokens).encode()).digest()


def fit(rows):
    sizes, counts, seen = Counter(), defaultdict(Counter), set()
    for label, tokens in rows:
        sizes[label] += 1
        counts[label].update(tokens)
        seen.add(signature(tokens))
    labels = sorted(sizes)
    vocab = sorted(set().union(*counts.values()))
    n = np.array([sizes[label] for label in labels])
    present = np.array([[counts[label][t] for label in labels] for t in vocab])
    prob = (present + 1) / (n + 2)
    absent = np.log1p(-prob)
    model = dict(labels=np.array(labels), vocab=np.array(vocab), sizes=n,
                 offset=np.log((n + 1) / (n.sum() + len(n))) + absent.sum(axis=0),
                 weights=np.log(prob) - absent)
    return model, seen


def evaluate(rows, model, seen):
    labels, sizes = model["labels"], model["sizes"]
    columns = dict(zip(model["vocab"], range(len(model["vocab"]))))
    majority = labels[sizes.argmax()]
    all_rows, novel = [], []
    unique = set()
    overlap = oov = 0
    for label, tokens in rows:
        key = signature(tokens)
        ix = [columns[t] for t in tokens if t in columns]
        oov += len(ix) < len(tokens)
        scores = model["offset"] + model["weights"][ix].sum(axis=0)
        top = labels[np.argsort(-scores, kind="stable")[:5]]
        hits = (label == majority, top[0] == label, label in top)
        all_rows.append(hits)
        if key in seen:
            overlap += 1
        elif key not in unique:
            novel.append(hits)
        unique.add(key)

    def report(hits):
        return dict(rows=len(hits), majority=sum(int(x[0]) for x in hits),
                    top1=sum(int(x[1]) for x in hits), top5=sum(int(x[2]) for x in hits))

    return dict(validation=report(all_rows), first_unseen_vectors=report(novel),
                unique_validation_vectors=len(unique), matching_train_rows=overlap,
                rows_with_unseen_tokens=oov)


def ddx(raw, root, first=False):
    model, seen = fit(patients(raw, "train", first))
    np.savez(root / ("initial.npz" if first else "ddx.npz"), **model)
    with np.load(root / ("initial.npz" if first else "ddx.npz"), allow_pickle=False) as archive:
        result = evaluate(patients(raw, "validate", first), dict(archive), seen)
    return dict(train_rows=int(model["sizes"].sum()), train_vectors=len(seen),
                classes=len(model["labels"]), tokens=len(model["vocab"]),
                test_scored=False, **result)


def normalized(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in text if c.isalnum())


def stem(text):
    # Strip only explicit question numbers; keep measurements such as 0.5 g.
    text = unicodedata.normalize("NFKC", text)
    return normalized(re.sub(r"^\s*\d{1,5}[、.)](?!\d)\s*", "", text))


def partition(rows, doctors):
    reserved_ids = {i for i, _ in doctors if i is not None}
    held = {stem(q) for _, q in doctors}
    held.update(stem(q) for i, q, _, _ in rows if i in reserved_ids)
    groups = dict(train=[], validation=[], reserve_doctor=[], quarantine=[])
    for row in rows:
        key = stem(row[1])
        if not key:
            split = "quarantine"
        elif key in held:
            split = "reserve_doctor"
        elif int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10 == 0:
            split = "validation"
        else:
            split = "train"
        groups[split].append(row)
    return groups


def option_key(text):
    # Preserve decimal points, signs, case, spacing, and units in answer choices.
    return unicodedata.normalize("NFC", text).strip()


def grams(q, *, option=False):
    s = option_key(q) if option else stem(q)
    return {s[i:i+n] for n in (2, 3) for i in range(len(s)-n+1)}


def tcm_knn(train, validation):
    """Fit a text retrieval baseline. Choose one option or abstain; score all rows."""
    import scipy.sparse as sparse

    df = Counter()
    for _, q, _, _ in train:
        df.update(grams(q))
    vocab = sorted(g for g in df if df[g] >= 2)
    ix = {t: i for i, t in enumerate(vocab)}
    idf = np.array([np.log((1+len(train))/(1+df[t]))+1 for t in vocab])

    def matrix(rows):
        cols, starts = [], [0]
        for _, q, _, _ in rows:
            cols.extend(sorted(ix[t] for t in grams(q) if t in ix))
            starts.append(len(cols))
        x = sparse.csr_matrix((idf[cols], cols, starts), shape=(len(rows), len(ix)))
        norm = np.sqrt(x.multiply(x).sum(axis=1).A1)
        return x.multiply((1 / np.maximum(1., norm))[:, None]).tocsr()

    def options(opts):
        return {k: set(option_key(v)) | grams(v, option=True) for k, v in opts.items() if v}

    correct = [{option_key(opts[k]) for k in ans} for _, _, opts, ans in train]
    if any(v and k not in ans and option_key(v) in correct[i]
           for i, (_, _, opts, ans) in enumerate(train) for k, v in opts.items()):
        raise ValueError('ambiguous correct and incorrect options in training data')
    choices = [options(opts) for _, _, opts, _ in train]
    soft_hits = soft_abstained = 0
    most = Counter(row[3] for row in train).most_common(1)[0][0]
    index = matrix(train).T.tocsr()
    queries = matrix(validation)
    hits = abstained = baseline = multi = 0
    for start in range(0, len(validation), 128):
        sims = (queries[start:start+128] @ index).toarray()
        for sim, (_, _, opts, ans) in zip(sims, validation[start:start+128]):
            votes, soft = Counter(), Counter()
            query = options(opts)
            for i in np.argsort(-sim, kind="stable")[:20]:
                if sim[i] <= 0:
                    break
                for key, val in opts.items():
                    if val and option_key(val) in correct[i]:
                        votes[key] += sim[i]
                # Exploratory alternative: use partial overlap, penalize incorrect options.
                for key, terms in query.items():
                    for letter, other in choices[i].items():
                        common = len(terms & other)
                        if common:
                            weight = 1 if letter in train[i][3] else -1/(len(choices[i])-1)
                            soft[key] += weight * sim[i] * common / len(terms | other)
            best = soft.most_common(1)
            alternative = best[0][0] if best and best[0][1] > 0 else None
            soft_hits += alternative == ans
            soft_abstained += alternative is None
            guess = votes.most_common(1)[0][0] if votes else None
            hits += guess == ans
            abstained += guess is None
            baseline += most == ans
            multi += len(ans) > 1
    return dict(rows=len(validation), multi=multi, abstained=abstained,
                exact=hits, most_frequent_answer=baseline,
                exploratory_partial_exact=soft_hits, exploratory_abstained=soft_abstained)


def tcm(raw, root):
    import duckdb

    rows = duckdb.read_parquet(str(raw / "tcm_qa.parquet")).project(
        "id,question,choices,answer").order("id").fetchall()
    doctors = duckdb.read_parquet(str(raw / "tcm_doctor_annotated.parquet")).project(
        "qa_id,question").fetchall()
    ids = {r[0] for r in rows}
    if len(ids) != len(rows) or any(not a or not all(o.get(c) for c in a) for _, _, o, a in rows):
        raise ValueError("invalid QA ids or answers")
    groups = partition(rows, doctors)
    save(root / "tcm_ids.json", {k: [r[0] for r in v] for k, v in groups.items()})
    save(root / "tcm_questions.json", [
        dict(id=i, question=q, choices={k: v for k, v in opts.items() if v})
        for i, q, opts, _ in groups["validation"]])
    result = tcm_knn(groups["train"], groups["validation"])
    return dict(rows=len(rows), doctor_rows=len(doctors),
                doctor_unique_linked_ids=len(ids.intersection(i for i, _ in doctors)),
                doctor_rows_without_id=sum(i is None for i, _ in doctors),
                groups={k: dict(rows=len(v), stems=len({stem(r[1]) for r in v}))
                        for k, v in groups.items()}, validation_knn=result)


def inventory(raw):
    sdt = {}
    for split in ("Train", "Validation", "Test"):
        rows = read(raw / f"{split}_TCM_Data_v1.json")
        sdt[split] = dict(rows=len(rows), labeled=sum(
            bool(row["Answers of TCM Syndrome"] and row["Answers of TCM Pathogenesis"])
            for row in rows))
    return dict(tcmeval_sdt=sdt, reasoning_inputs=len(read(raw / "TCMCR-Reasoning.json")))



def hint(name, aliases):
    """Offline simulation only. Never resolve a brand or split combination products."""
    text = name.strip().casefold()
    if text in aliases:
        return aliases[text]
    match = re.fullmatch(r"([^()]+?)\s*\(([^()]+)\)", text)
    if not match or re.search(r"[/+,;&]", text):
        return None
    brand, ingredient = (part.strip() for part in match.groups())
    candidate = aliases.get(ingredient)
    if not brand or (brand in aliases and aliases[brand] != candidate):
        return None
    return candidate


def rx(raw):
    sys.path.insert(0, str(HERE.parent / "integrations"))
    import clinical

    def lookup(name):
        return clinical.ALIASES.get(name.strip().casefold())

    pairs = [(r["med_false"], r["interacton"]["name"])
             for g in read(raw / "rx-i.json") for r in g["interaction"]]
    contraindications = [r for g in read(raw / "rx-c.json") for r in g["Contradiction"]]

    def audit(resolve):
        left = right = both = flagged = unresolved = 0
        for candidate, current in pairs:
            a, b = resolve(candidate), resolve(current)
            left += bool(a)
            right += bool(b)
            both += bool(a and b)
            result = clinical.rx(dict(current=[[b or "x1"]], planned=[[a or "x2"]]))
            flagged += bool(result["flagged"])
            unresolved += bool(result["unindexed"])
        return dict(candidate_matched=left, counterpart_matched=right, both_matched=both,
                    pair_leads=flagged, unindexed_pairs=unresolved)

    return dict(version=clinical.VERSION, pairs=len(pairs), unique_raw_pairs=len(set(pairs)),
                current_exact=audit(lookup),
                experimental_hint=audit(lambda x: hint(x, clinical.ALIASES)),
                contraindication_rows=len(contraindications),
                contraindication_candidate_matched=sum(
                    bool(lookup(r["med_false"])) for r in contraindications))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true",
                        help="download missing sources only, after checking their licenses")
    args = parser.parse_args()
    root = args.root.resolve()
    raw = prepare(root, args.fetch)
    report = dict(manifest=hashlib.sha256(MANIFEST.read_text(encoding='utf-8').encode()).hexdigest(),
                  inventory=inventory(raw), rx=rx(raw), tcm=tcm(raw, root),
                  ddx_initial=ddx(raw, root, True), ddx_full=ddx(raw, root))
    save(root / "corpus_report.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
