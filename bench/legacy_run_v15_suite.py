"""Unified offline/cache/live verification runner & machine-readable acceptance report (Muse Health 15.0 #5).

Strictly separates:
  - offline_automated_suites
  - installed_directory_replays
  - cached_benchmark_suites (optional --cache / --registry)
  - live_network_probes (optional --live; NEVER run when --offline-only)
  - real_muse_verification (always honest '未验证' until human executes tests/muse.md)
  - professional_clinician_review (always honest '未验证' until licensed clinicians sign tests/clinical_review_pack/)
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from io import BytesIO
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install as installer

ROOT = Path(__file__).resolve().parents[1]
RAN_RE = re.compile(r"Ran\s+(\d+)\s+tests?")
SKIP_RE = re.compile(r"skipped=(\d+)")
FAIL_RE = re.compile(r"failures=(\d+)")
ERR_RE = re.compile(r"errors=(\d+)")


def _git_head():
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else "unknown"


def _git_branch():
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else "unknown"


def _sanitize_text(text: str, *, temp_target: str | None = None) -> str:
    if not text:
        return ""
    s = text
    if temp_target:
        s = s.replace(temp_target, "<TEMP_TARGET>")
    s = s.replace(str(ROOT), ".")
    s = s.replace(sys.executable, "python3")
    s = re.sub(r"[A-Za-z]:\\[^\s\"'<>]+", "<HOST_PATH>", s)
    return s


def _run_cmd(name, cmd, *, env=None, timeout=120, temp_target=None):
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return dict(name=name, status="fail", returncode=None, reason=type(exc).__name__)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    ran = int(m.group(1)) if (m := RAN_RE.search(combined)) else None
    skipped = int(m.group(1)) if (m := SKIP_RE.search(combined)) else 0
    failed = int(m.group(1)) if (m := FAIL_RE.search(combined)) else 0
    errors = int(m.group(1)) if (m := ERR_RE.search(combined)) else 0
    passed = None
    if ran is not None:
        passed = max(0, ran - skipped - failed - errors)
    # Try parsing JSON summary outputs (stress/replay/verify scripts)
    json_summary = None
    stripped_out = (proc.stdout or "").strip()
    if stripped_out.startswith("{") and stripped_out.endswith("}"):
        try:
            json_summary = json.loads(stripped_out)
        except ValueError:
            json_summary = None
    if json_summary is None:
        for line in reversed(stripped_out.splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    json_summary = json.loads(line)
                    break
                except ValueError:
                    pass
    if ran is None and isinstance(json_summary, dict):
        for k in ("total_scenarios", "scenarios", "total", "checked", "cases"):
            if isinstance(json_summary.get(k), int):
                ran = json_summary[k]
                passed = json_summary.get("passed") if isinstance(json_summary.get("passed"), int) else (
                    len(json_summary["passed"]) if isinstance(json_summary.get("passed"), list) else (ran if proc.returncode == 0 else 0)
                )
                break
    disp_cmd = [_sanitize_text(tok, temp_target=temp_target) for tok in cmd]
    return dict(
        name=name,
        command=" ".join(disp_cmd),
        returncode=proc.returncode,
        status="pass" if proc.returncode == 0 else "fail",
        run_count=ran,
        passed_count=passed,
        failed_count=failed + errors + (1 if proc.returncode != 0 and failed + errors == 0 else 0),
        skipped_count=skipped,
        json_summary=json_summary,
        stderr_tail=_sanitize_text((proc.stderr or "").strip()[-400:], temp_target=temp_target) if proc.returncode != 0 else "",
    )


def _install_candidate(path, target):
    # Verify the exact bytes reported. Ignore ZIP filesystem attributes and
    # never execute or extract unchecked archive paths.
    if path.stat().st_size > (installer.MAX + 4096) * len(installer.FILES):
        raise ValueError("candidate exceeds size limit")
    blob = path.read_bytes()
    expected = {"muse-health/" + key: (key, digest)
                for key, (_, digest) in installer.FILES.items()}
    with zipfile.ZipFile(BytesIO(blob)) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("missing, duplicate or unexpected archive entry")
        files = {}
        for name, (key, digest) in expected.items():
            if archive.getinfo(name).file_size > installer.MAX:
                raise ValueError("oversized entry")
            data = archive.read(name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("candidate entry checksum mismatch")
            files[key] = data
    target.mkdir()
    for key, data in files.items():
        dest = target / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    installer.verify(target)
    return hashlib.sha256(blob).hexdigest()


def _requested_checks_passed(groups):
    return all(row["status"] in ("pass", "not_run") for group in groups for row in group)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-only", action="store_true", help="skip all live network checks")
    parser.add_argument("--cache", type=Path, help="optional verified public benchmark cache directory")
    parser.add_argument("--registry", type=Path, help="optional verified HK/public registry snapshot")
    parser.add_argument("--live", action="store_true", help="run read-only public-ID live network probes")
    parser.add_argument("--candidate-zip", type=Path, help="verify exact candidate ZIP and run installed tests from it")
    parser.add_argument("--out", type=Path, help="write JSON acceptance report to path")
    args = parser.parse_args()

    if args.registry and not args.cache:
        parser.error("--registry requires --cache")
    if args.cache and not args.cache.is_dir():
        parser.error("--cache must name a directory")
    if args.registry and not args.registry.is_dir():
        parser.error("--registry must name an HK registry snapshot directory")
    if args.live and args.offline_only:
        parser.error("--live conflicts with --offline-only")
    py = sys.executable
    base_env = dict(os.environ)

    # 1. Offline automated suites
    offline_specs = [
        ("test_imaging", [py, "-I", "-B", "-X", "utf8", "bench/test_imaging.py"]),
        ("imaging_stress_68", [py, "-I", "-B", "-X", "utf8", "bench/imaging_stress_60.py"]),
        ("test_reconcile", [py, "-I", "-B", "-X", "utf8", "bench/test_reconcile.py"]),
        ("test_review", [py, "-I", "-B", "-X", "utf8", "bench/test_review.py"]),
        ("test_clinical", [py, "-I", "-B", "-X", "utf8", "bench/test_clinical.py"]),
        ("test_database", [py, "-I", "-B", "-X", "utf8", "bench/test_database.py"]),
        ("test_library", [py, "-I", "-B", "-X", "utf8", "bench/test_library.py"]),
        ("test_tcm", [py, "-I", "-B", "-X", "utf8", "bench/test_tcm.py"]),
        ("test_care", [py, "-B", "-X", "utf8", "bench/test_care.py"]),
        ("test_evidence_ledger", [py, "-I", "-B", "-X", "utf8", "bench/test_evidence_ledger.py"]),
        ("test_triage_dx", [py, "-I", "-B", "-X", "utf8", "bench/test_triage_dx.py"]),
        ("test_pharmacy_v15", [py, "-I", "-B", "-X", "utf8", "bench/test_pharmacy_v15.py"]),
        ("test_tcm_v15", [py, "-I", "-B", "-X", "utf8", "bench/test_tcm_v15.py"]),
        ("test_lab_panel", [py, "-I", "-B", "-X", "utf8", "bench/test_lab_panel.py"]),
        ("test_profile_followup", [py, "-I", "-B", "-X", "utf8", "bench/test_profile_followup.py"]),
        ("test_rc4", [py, "-I", "-B", "-X", "utf8", "bench/test_rc4.py"]),
        ("test_rc5", [py, "-I", "-B", "-X", "utf8", "bench/test_rc5.py"]),
        ("test_rc6", [py, "-I", "-B", "-X", "utf8", "bench/test_rc6.py"]),
        ("replay_blind", [py, "-I", "-B", "-X", "utf8", "bench/replay_blind.py"]),
        ("test_rc3", [py, "-I", "-B", "-X", "utf8", "bench/test_rc3.py"]),
        ("test_rc2", [py, "-I", "-B", "-X", "utf8", "bench/test_rc2.py"]),
        ("test_cross_module_v15", [py, "-I", "-B", "-X", "utf8", "bench/test_cross_module_v15.py"]),
        ("verify_products_offline", [py, "-I", "-B", "-X", "utf8", "bench/verify_products_v13.py", "--offline-only"]),
        ("inventory_and_maturity", [py, "-I", "-B", "-X", "utf8", "bench/inventory_and_maturity.py"]),
    ]
    offline_results = [_run_cmd(name, cmd, env=base_env) for name, cmd in offline_specs]

    # 2. Installed-directory verification & replays (in fresh isolated temp directory)
    zip_sha = None
    replay_results = []
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp).resolve() / "muse-health"
        replay_specs = [
            ("install_local", [py, "-I", "-B", "-X", "utf8", "install.py", "--local", "--target", str(target)]),
            ("install_verify", [py, "-I", "-B", "-X", "utf8", "install.py", "--target", str(target), "--verify"]),
            ("imaging_replay_installed", [py, "-I", "-B", "-X", "utf8", "bench/imaging_replay.py", str(target)]),
            ("reconcile_replay_installed", [py, "-I", "-B", "-X", "utf8", "bench/reconcile_replay.py", str(target)]),
            ("tcm_replay_installed", [py, "-I", "-B", "-X", "utf8", "bench/tcm_replay.py", str(target)]),
        ]
        if args.candidate_zip:
            replay_specs = replay_specs[1:]
            try:
                zip_sha = _install_candidate(args.candidate_zip, target)
                replay_results.append(dict(name="verify_candidate_zip", status="pass", returncode=0))
            except (OSError, ValueError, EOFError, RuntimeError, zipfile.BadZipFile) as exc:
                replay_results.append(dict(name="verify_candidate_zip", status="fail", returncode=1,
                                           reason=type(exc).__name__))
                replay_results.extend(dict(name=name, status="not_run", reason="candidate rejected")
                                      for name, _ in replay_specs)
                replay_specs = []
        for name, cmd in replay_specs:
            replay_results.append(_run_cmd(name, cmd, env=base_env, temp_target=str(target)))

    # 3. Cached benchmark suites (strictly separated; marked not_run if --cache absent)
    cached_results = []
    if args.cache and args.cache.is_dir():
        cache_s = str(args.cache)
        cached_specs = [
            ("test_run_cache", [py, "-B", "-X", "utf8", "bench/test_run.py", "--cache", cache_s]),
            ("test_panel_cache", [py, "-B", "-X", "utf8", "bench/test_panel.py", "--cache", cache_s]),
            ("test_compare_cache", [py, "-B", "-X", "utf8", "bench/test_compare.py", "--cache", cache_s]),
        ]
        if args.registry and args.registry.is_dir():
            cached_specs.append(("test_followup_cache", [
                py, "-B", "-X", "utf8", "bench/test_followup.py", "--cache", cache_s, "--registry", str(args.registry)
            ]))
        else:
            cached_results.append(dict(name="test_followup_cache", status="not_run", reason="no --registry snapshot supplied"))
        for name, cmd in cached_specs:
            cached_results.append(_run_cmd(name, cmd, env=base_env))
    else:
        cached_results.append(dict(name="cached_benchmarks", status="not_run", reason="no --cache directory supplied"))

    # 4. Live public-ID network probes (strictly separated; skipped in --offline-only)
    live_results = []
    if args.live and not args.offline_only:
        live_specs = [
            ("muse_db_probe_live", [py, "-I", "-B", "-X", "utf8", "integrations/muse_db.py", "probe"]),
            ("verify_products_live", [py, "-I", "-B", "-X", "utf8", "bench/verify_products_v13.py", "--live"]),
            ("verify_labels_live", [py, "-I", "-B", "-X", "utf8", "bench/verify_labels.py", "--live"]),
        ]
        for name, cmd in live_specs:
            live_results.append(_run_cmd(name, cmd, env=base_env, timeout=180))
    else:
        live_results.append(dict(name="live_network_probes", status="not_run",
                                 reason="offline-only mode or --live not requested"))

    all_requested_ok = _requested_checks_passed((offline_results, replay_results, cached_results, live_results))

    all_offline_ok = all(r["status"] == "pass" for r in offline_results + replay_results)
    report = dict(
        schema="muse-health-v15-acceptance-report",
        generated_at_utc=datetime.now(timezone.utc).isoformat(),
        branch=_git_branch(),
        commit=_git_head(),
        candidate_zip=str(args.candidate_zip.name) if args.candidate_zip else None,
        candidate_zip_sha256=zip_sha,
        environment=dict(
            python=platform.python_version(),
            os=platform.system(),
            dicom_python_configured=bool(os.environ.get("MUSE_DICOM_PYTHON")),
        ),
        offline_all_passed=all_offline_ok,
        all_requested_passed=all_requested_ok,
        offline_automated_suites=offline_results,
        installed_directory_replays=replay_results,
        cached_benchmark_suites=cached_results,
        live_network_probes=live_results,
        real_muse_verification=dict(
            status="未验证",
            note="须由用户在真实 Meta Muse 中按 tests/muse.md 执行并填写实机记录表，本工具绝不代填。",
        ),
        professional_clinician_review=dict(
            status="未验证",
            signed_count=0,
            note="tests/clinical_review_pack/ 全部盲审表与裁决表保持空白，待持证全科/药师/中医师/放射科医师独立审阅。",
        ),
    )

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0 if all_requested_ok else 1


if __name__ == "__main__":
    sys.exit(main())
