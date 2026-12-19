# SPDX-FileCopyrightText: Copyright (c) 2026 Muse Health contributors
# SPDX-FileCopyrightText: Copyright (c) 2025 K-Dense Inc. (MIT adapted boundary & inventory helpers)
# SPDX-License-Identifier: Apache-2.0 AND MIT
#
# Adapted safety boundaries, bounded collection, and preflight logic from:
# - K-Dense-AI/scientific-agent-skills (MIT License, commit 157fc7be3a4b6784821be0b58fa19d69b26990e0):
#   skills/pydicom/scripts/_common.py, dicom_inventory.py, transfer_syntax_inspector.py
# - NVIDIA-Medtech/medical-AI-skills (Apache-2.0 source code, commit 08c4e0d91143d4c9c1b7ee100283cc6865528d4e):
#   skills/dicom-metadata-extract/scripts/extract_metadata.py, dicom-series-preflight/scripts/preflight_series.py
#
# Modified to suppress raw paths, filenames, UIDs, patient identifiers, free-text descriptions, private tag values,
# and unvalidated coded-concept meanings from stdout/stderr; lazy-import pydicom/highdicom so core Muse Health stays pure stdlib.

"""Optional local-only DICOM header preflight and TID 1500 DICOM-SR measurement reader.

No network access, no disk writes, never modifies originals, never decodes pixel arrays.
Requires an explicitly authorized --root directory and isolated venv with pydicom==3.0.2 (+ highdicom for SR).
"""
import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import time

VERSION = "14.0.0"

DEFAULT_MAX_FILES = 500
DEFAULT_MAX_INPUT_BYTES = 128 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_DEPTH = 8
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_FILES_CAP = 50000
MAX_FILE_BYTES_CAP = 2 * 1024 * 1024 * 1024
MAX_TOTAL_BYTES_CAP = 10 * 1024 * 1024 * 1024
MAX_DEPTH_CAP = 32
MAX_TIMEOUT_CAP = 300.0
ARCHIVE_SUFFIXES = (".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar")
ALLOWED_CODING_SCHEMES = frozenset({"SCT", "SRT", "LN", "UCUM", "DCM", "RADLEX", "FMA", "NCIT", "SNM3"})
# Static canonical meanings ONLY — arbitrary free-text CodeMeaning strings are NEVER echoed!
VERIFIED_CONCEPT_MEANINGS = {
    ("SCT", "27925004"): "Nodule",
    ("SCT", "39607008"): "Lung",
    ("SCT", "81827009"): "Diameter",
    ("SCT", "103339001"): "Long axis",
    ("SCT", "103340004"): "Short axis",
    ("SCT", "118565006"): "Volume",
    ("SCT", "4147007"): "Mass",
    ("SCT", "52988006"): "Lesion",
    ("SCT", "77477000"): "Computed tomography",
    ("UCUM", "mm"): "mm",
    ("UCUM", "cm"): "cm",
    ("UCUM", "m"): "m",
    ("UCUM", "mL"): "mL",
    ("UCUM", "ml"): "mL",
    ("UCUM", "cm3"): "cubic centimeter",
    ("UCUM", "[hnsf'U]"): "Hounsfield unit",
    ("DCM", "121006"): "Person",
}
_CODE_VAL_RE = re.compile(r"^[A-Za-z0-9_.:\-\[\]/+%^]{1,32}$")

# Standard PS3.15-inspired PHI tag subset (names ONLY reported — values NEVER emitted!)
PHI_TAGS_STANDARD = (
    "PatientName", "PatientID", "PatientBirthDate", "PatientSex", "PatientAge",
    "PatientWeight", "PatientAddress", "PatientTelephoneNumbers",
    "InstitutionName", "InstitutionAddress", "InstitutionalDepartmentName",
    "ReferringPhysicianName", "PerformingPhysicianName", "OperatorsName",
    "OtherPatientIDs", "OtherPatientNames", "EthnicGroup", "Occupation",
    "PatientComments", "AccessionNumber",
)

FREE_TEXT_TAGS = ("StudyDescription", "SeriesDescription", "ImageComments")

DEID_DISCLAIMER = "not_verified_pixels_unchecked"
DEID_NOTE = (
    "仅检查部分标准 DICOM 文件头标识字段；未核查像素内烧录文字（Burned-In PHI）及私有标签内容。"
    "不可声称已脱敏或符合 PS3.15/HIPAA/GDPR，严禁直接外发或用于临床诊断。"
)


def _emit(obj):
    sys.stdout.buffer.write((json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))


def _probe_packages():
    pkgs = {}
    for name in ("pydicom", "highdicom", "numpy", "pillow", "pyjpegls"):
        try:
            ver = importlib.metadata.version(name)
            pkgs[name] = dict(available=True, version=ver)
        except importlib.metadata.PackageNotFoundError:
            pkgs[name] = dict(available=False, version=None)
    return pkgs


def _load_pydicom():
    import pydicom  # noqa: PLC0415
    return pydicom


def _load_highdicom():
    import highdicom  # noqa: PLC0415
    return highdicom


def _checked_input(raw_path, root_path):
    """Strict root containment rejecting symlinks, hardlinks, and archive files."""
    if not root_path or not raw_path:
        raise ValueError("missing_path")
    root = Path(root_path).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("root_not_dir")
    target = Path(raw_path)
    if target.is_symlink():
        raise ValueError("symlink_rejected")
    resolved = target.resolve(strict=True)
    if resolved != root and root not in resolved.parents:
        raise ValueError("path_outside_root")
    # Walk from root to resolved ensuring no symlink components inside root
    cur = root
    if resolved != root:
        for part in resolved.relative_to(root).parts:
            cur = cur / part
            st = cur.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 1024:
                raise ValueError("symlink_component_rejected")
    if resolved.is_file():
        if resolved.suffix.lower() in ARCHIVE_SUFFIXES:
            raise ValueError("archive_rejected")
        st = resolved.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError("irregular_or_hardlink_file")
    return resolved


class _SilentArgumentParser(argparse.ArgumentParser):
    """Never emit raw CLI flags, filenames, or values to stdout/stderr."""

    def error(self, message):
        raise ValueError("invalid_arguments")

    def exit(self, status=0, message=None):
        raise ValueError("invalid_arguments")

    def _print_message(self, message, file=None):
        return None


def _validate_limits(args):
    if not (1 <= int(args.max_files) <= MAX_FILES_CAP):
        raise ValueError("invalid_max_files")
    if not (1 <= int(args.max_file_bytes) <= MAX_FILE_BYTES_CAP):
        raise ValueError("invalid_max_file_bytes")
    if not (1 <= int(args.max_total_bytes) <= MAX_TOTAL_BYTES_CAP):
        raise ValueError("invalid_max_total_bytes")
    if not (0 <= int(args.max_depth) <= MAX_DEPTH_CAP):
        raise ValueError("invalid_max_depth")
    timeout = float(args.timeout)
    if not math.isfinite(timeout) or timeout <= 0.0 or timeout > MAX_TIMEOUT_CAP:
        raise ValueError("invalid_timeout")
    return timeout


def _scan_dataset_phi(ds, phi_tags, free_text_present, state, depth=0):
    """Recursively scan standard datasets AND nested SQ sequences (bounded depth/items) for PHI/free-text/private tags."""
    if depth > 6 or state["items"] >= 5000:
        state["truncated"] = True
        return
    try:
        elems = list(ds)
    except Exception:
        return
    for elem in elems:
        state["items"] += 1
        if state["items"] > 5000:
            state["truncated"] = True
            return
        if elem.tag.group % 2 == 1:
            state["private_tag_count"] += 1
            continue
        kw = getattr(elem, "keyword", "") or ""
        if kw in PHI_TAGS_STANDARD:
            val = getattr(elem, "value", None)
            if val is not None and str(val).strip() != "":
                phi_tags.add(kw)
        if kw in FREE_TEXT_TAGS:
            val = getattr(elem, "value", None)
            if val is not None and str(val).strip() != "":
                free_text_present.add(kw)
        if kw == "BurnedInAnnotation" and str(getattr(elem, "value", "") or "").upper() == "YES":
            state["burned_in_yes"] += 1
        if getattr(elem, "VR", None) == "SQ" and elem.value:
            for item in elem.value:
                _scan_dataset_phi(item, phi_tags, free_text_present, state, depth + 1)


def _checked_concept(concept):
    """Validate coding scheme/value and emit ONLY static canonical meanings (never arbitrary free text)."""
    if concept is None:
        return None, None, True
    scheme = str(getattr(concept, "scheme_designator", "") or "").strip().upper()
    code_val = str(getattr(concept, "value", "") or "").strip()
    if scheme not in ALLOWED_CODING_SCHEMES or not _CODE_VAL_RE.fullmatch(code_val):
        return None, None, False
    canon_meaning = VERIFIED_CONCEPT_MEANINGS.get((scheme, code_val))
    return code_val, canon_meaning, True


def _collect_files(source, max_files, max_file_bytes, max_total_bytes, max_depth, deadline):
    if time.monotonic() > deadline:
        return [], True, "timeout_reached"
    if max_files <= 0:
        return [], True, "max_files_reached"
    if source.is_file():
        st = source.lstat()
        if st.st_size > max_file_bytes or st.st_size > max_total_bytes:
            return [], True, "size_limit_exceeded"
        return [source], False, None

    files = []
    total_bytes = 0
    truncated = False
    trunc_reason = None
    stack = [(source, 0)]
    while stack:
        if time.monotonic() > deadline:
            return files, True, "timeout_reached"
        directory, depth = stack.pop()
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name.casefold())
        except OSError:
            return files, True, "directory_scan_error"
        for entry in entries:
            if time.monotonic() > deadline:
                return files, True, "timeout_reached"
            try:
                is_junc = entry.is_junction() if hasattr(entry, "is_junction") else False
                entry_st = entry.stat(follow_symlinks=False)
                is_reparse = bool(getattr(entry_st, "st_file_attributes", 0) & 1024)
                if entry.is_symlink() or is_junc or stat.S_ISLNK(entry_st.st_mode) or is_reparse:
                    raise ValueError("symlink_or_reparse_rejected")
                if entry.is_dir(follow_symlinks=False):
                    if depth >= max_depth:
                        truncated = True
                        trunc_reason = "max_depth_reached"
                        continue
                    stack.append((Path(entry.path), depth + 1))
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                p = Path(entry.path)
                if p.suffix.lower() in ARCHIVE_SUFFIXES:
                    truncated = True
                    trunc_reason = "archive_skipped"
                    continue
                # On Windows, DirEntry.stat().st_nlink is 0; call Path.lstat() for accurate hardlink count.
                st = p.lstat()
                if st.st_nlink != 1:
                    raise ValueError("hardlink_rejected")
                if st.st_size > max_file_bytes:
                    truncated = True
                    trunc_reason = "file_size_limit_exceeded"
                    continue
                if total_bytes + st.st_size > max_total_bytes:
                    return files, True, "total_bytes_limit_exceeded"
                if len(files) >= max_files:
                    return files, True, "max_files_reached"
                total_bytes += st.st_size
                files.append(p)
            except ValueError:
                raise
            except OSError:
                truncated = True
                trunc_reason = "entry_stat_error"
    return files, truncated, trunc_reason


def _anon_token(salt, value, prefix):
    digest = hashlib.sha256(salt + b"\0" + value.encode("utf-8", errors="replace")).hexdigest()[:10]
    return f"{prefix}_{digest}"


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(v):
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _iop_orthonormal(iop):
    row = (iop[0], iop[1], iop[2])
    col = (iop[3], iop[4], iop[5])
    return (
        abs(_norm(row) - 1.0) <= 0.02
        and abs(_norm(col) - 1.0) <= 0.02
        and abs(_dot(row, col)) <= 0.02
    )


def _axcodes_from_iop(iop):
    """Pure-Python equivalent of nibabel.aff2axcodes(lps_to_ras @ affine_lps). No nibabel needed."""
    if not _iop_orthonormal(iop):
        return None
    row = (iop[0], iop[1], iop[2])
    col = (iop[3], iop[4], iop[5])
    slc = _cross(row, col)
    # LPS -> RAS negates X and Y, keeps Z. Positive RAS axes are R(+x), A(+y), S(+z); negative are L, P, I.
    labels = (("L", "R"), ("P", "A"), ("I", "S"))
    codes = []
    for vec in (row, col, slc):
        ras = (-vec[0], -vec[1], vec[2])
        axis = max(range(3), key=lambda k: abs(ras[k]))
        if abs(ras[axis]) < 0.985:
            return None
        codes.append(labels[axis][1 if ras[axis] > 0 else 0])
    return codes


def _is_axial_lps(normal):
    n = _norm(normal)
    if n < 1e-6:
        return False
    nz = abs(normal[2] / n)
    return nz >= 0.985


def _run_preflight(args):
    timeout = _validate_limits(args)
    pydicom = _load_pydicom()
    deadline = time.monotonic() + timeout
    source = _checked_input(args.input, args.root)
    files, truncated, trunc_reason = _collect_files(
        source, int(args.max_files), int(args.max_file_bytes),
        int(args.max_total_bytes), int(args.max_depth), deadline,
    )
    salt = os.urandom(16)
    readable_meta = []
    corrupt_count = 0
    study_tokens = set()
    series_tokens = set()
    sop_seen = set()
    dup_sop_count = 0
    modalities = set()
    iops = set()
    spacings = set()
    shapes = set()
    phi_tags = set()
    free_text_present = set()
    private_tag_count = 0
    phi_scan_truncated = False
    compressed_count = 0
    multi_frame_count = 0
    localizer_count = 0
    burned_in_yes = 0
    missing_iop = 0
    missing_ipp = 0
    missing_spacing = 0
    file_meta_invalid = 0
    valid_slice_proj = []

    for p in files:
        if time.monotonic() > deadline:
            truncated = True
            trunc_reason = "timeout_reached"
            break
        try:
            ds = pydicom.dcmread(str(p), stop_before_pixels=True)
        except Exception:
            corrupt_count += 1
            continue

        try:
            pydicom.dataset.validate_file_meta(ds.file_meta, enforce_standard=True)
        except Exception:
            file_meta_invalid += 1

        suid = str(getattr(ds, "StudyInstanceUID", "") or "")
        sr_uid = str(getattr(ds, "SeriesInstanceUID", "") or "")
        sop_uid = str(getattr(ds, "SOPInstanceUID", "") or "")
        if suid:
            study_tokens.add(_anon_token(salt, suid, "study"))
        if sr_uid:
            series_tokens.add(_anon_token(salt, sr_uid, "series"))
        if sop_uid:
            st_tok = _anon_token(salt, sop_uid, "sop")
            if st_tok in sop_seen:
                dup_sop_count += 1
            else:
                sop_seen.add(st_tok)

        mod = str(getattr(ds, "Modality", "") or "").strip()
        if mod:
            modalities.add(mod[:16])

        is_localizer = False
        img_type = getattr(ds, "ImageType", None)
        if img_type is not None:
            joined = " ".join(str(x).upper() for x in (img_type if isinstance(img_type, (list, tuple)) else [img_type]))
            if "LOCALIZER" in joined or "SCOUT" in joined:
                localizer_count += 1
                is_localizer = True

        scan_state = dict(items=0, private_tag_count=0, burned_in_yes=0, truncated=False)
        _scan_dataset_phi(ds, phi_tags, free_text_present, scan_state)
        private_tag_count += scan_state["private_tag_count"]
        burned_in_yes += scan_state["burned_in_yes"]
        if scan_state["truncated"]:
            phi_scan_truncated = True

        ts_uid = None
        if hasattr(ds, "file_meta") and ds.file_meta is not None and hasattr(ds.file_meta, "TransferSyntaxUID"):
            ts_uid = ds.file_meta.TransferSyntaxUID
            try:
                if bool(ts_uid.is_compressed):
                    compressed_count += 1
            except Exception:
                compressed_count += 1

        n_frames = 1
        try:
            n_frames = int(getattr(ds, "NumberOfFrames", 1) or 1)
            if n_frames > 1:
                multi_frame_count += 1
        except (TypeError, ValueError):
            multi_frame_count += 1

        rows = getattr(ds, "Rows", None)
        cols = getattr(ds, "Columns", None)
        if rows and cols:
            try:
                shapes.add((int(rows), int(cols)))
            except (TypeError, ValueError):
                pass

        iop = None
        if hasattr(ds, "ImageOrientationPatient"):
            try:
                raw_iop = [float(v) for v in ds.ImageOrientationPatient]
                if len(raw_iop) == 6 and all(math.isfinite(x) for x in raw_iop):
                    iop = tuple(round(x, 4) for x in raw_iop)
                    iops.add(iop)
                else:
                    missing_iop += 1
            except (TypeError, ValueError):
                missing_iop += 1
        else:
            missing_iop += 1

        ipp = None
        if hasattr(ds, "ImagePositionPatient"):
            try:
                raw_ipp = [float(v) for v in ds.ImagePositionPatient]
                if len(raw_ipp) == 3 and all(math.isfinite(x) for x in raw_ipp):
                    ipp = tuple(raw_ipp)
                else:
                    missing_ipp += 1
            except (TypeError, ValueError):
                missing_ipp += 1
        else:
            missing_ipp += 1

        if hasattr(ds, "PixelSpacing"):
            try:
                raw_sp = [round(float(v), 6) for v in ds.PixelSpacing]
                if len(raw_sp) == 2 and all(math.isfinite(x) and x > 0 for x in raw_sp):
                    spacings.add(tuple(raw_sp))
                else:
                    missing_spacing += 1
            except (TypeError, ValueError):
                missing_spacing += 1
        else:
            missing_spacing += 1

        if iop is not None and ipp is not None and n_frames == 1 and not is_localizer:
            normal = _cross(iop[:3], iop[3:])
            valid_slice_proj.append((_dot(ipp, normal), normal))
        readable_meta.append(1)

    findings = []
    def add(level, code, msg):
        findings.append(dict(level=level, code=code, message=msg))

    if truncated:
        add("warn", "scan_truncated", f"扫描触及资源边界（{trunc_reason}），仅完成部分文件头检查。")
    if not files:
        add("fail", "no_dicom_files", "未发现可读 DICOM 文件。")
    if corrupt_count:
        add("fail", "corrupt_instances", f"有 {corrupt_count} 个文件无法解析为合法 DICOM 文件头。")
    if file_meta_invalid:
        add("warn", "file_meta_invalid", f"有 {file_meta_invalid} 个文件元信息不完整。")
    if len(study_tokens) > 1:
        add("fail", "multiple_studies", f"检出 {len(study_tokens)} 次不同检查，已阻止自动合并。")
    if len(series_tokens) > 1:
        add("fail", "multiple_series", f"检出 {len(series_tokens)} 个不同序列，已阻止自动合并。")
    if dup_sop_count:
        add("fail", "duplicate_sop_instance", f"检出 {dup_sop_count} 个重复 SOP 实例。")
    if len(iops) > 1:
        add("fail", "inconsistent_orientation", "切片方向向量不一致，禁止拼成三维体。")
    axcodes = None
    orientation_invalid = False
    if len(iops) == 1:
        only_iop = next(iter(iops))
        if not _iop_orthonormal(only_iop):
            orientation_invalid = True
            add("fail", "invalid_orientation_vectors", "切片方向向量不满足正交单位向量约束（如共线或缩放），已阻断几何分析。")
        else:
            only_norm = _cross(only_iop[:3], only_iop[3:])
            axcodes = _axcodes_from_iop(only_iop)
            if axcodes is not None and "CT" in modalities and axcodes != ["L", "P", "S"]:
                add("fail", "unexpected_lps_orientation",
                    f"CT 切片方向编码异常（{''.join(axcodes)} != LPS），存在左右翻转或反向坐标风险，已阻断。")
            elif axcodes is not None and "MR" in modalities and _is_axial_lps(only_norm) and axcodes != ["L", "P", "S"]:
                add("fail", "unexpected_lps_orientation",
                    f"MR 轴位切片方向编码异常（{''.join(axcodes)} != LPS），存在左右或前后翻转风险，已阻断。")
            elif not _is_axial_lps(only_norm) or axcodes is None:
                add("warn", "non_axial_or_oblique_orientation", "非标准轴位方向或存在倾斜旋转，请人工复核几何坐标。")
    if len(spacings) > 1:
        add("warn", "inconsistent_spacing", "像素间距不一致。")
    if len(shapes) > 1:
        add("warn", "inconsistent_shape", "图像行列尺寸不一致。")
    if localizer_count:
        add("warn", "localizer_or_scout_present", f"含 {localizer_count} 张定位像，不得混入断层三维序列。")
    if multi_frame_count:
        add("warn", "multi_frame_unsupported", f"含 {multi_frame_count} 个多帧对象，当前仅作文件头检查不自动拆帧。")
    if compressed_count:
        add("warn", "compressed_transfer_syntax", f"含 {compressed_count} 个压缩传输语法对象，当前未解码像素。")
    if phi_tags:
        add("warn", "phi_tags_present", "文件头（含嵌套序列）存在标准身份标识字段（仅报字段名，值已隐藏）。")
    if free_text_present:
        add("warn", "free_text_header_present", "文件头存在自由文本描述字段（可能含身份信息，已隐藏内容）。")
    if private_tag_count:
        add("warn", "private_tags_present", f"检出 {private_tag_count} 个私有标签项（含嵌套序列），未解析其内容。")
    if phi_scan_truncated:
        add("warn", "phi_scan_truncated", "嵌套序列项数超过扫描上限，仅完成部分身份标签检查。")
    if burned_in_yes:
        add("warn", "burned_in_annotation_flagged", "文件头标记像素内可能存在烧录文字。")
    if missing_iop and readable_meta:
        add("warn", "missing_orientation_tags", f"有 {missing_iop} 个对象缺少方向向量。")
    if missing_ipp and readable_meta:
        add("warn", "missing_position_tags", f"有 {missing_ipp} 个对象缺少空间位置坐标。")
    if missing_spacing and readable_meta:
        add("warn", "missing_pixel_spacing", f"有 {missing_spacing} 个对象缺少合法像素间距。")

    spatial_sort_verified = False
    irregular_spacing = False
    duplicate_positions = 0
    orientation_fail = orientation_invalid or any(f["code"] == "unexpected_lps_orientation" for f in findings)
    if (len(study_tokens) <= 1 and len(series_tokens) <= 1 and len(iops) == 1
            and not orientation_fail and len(valid_slice_proj) >= 2):
        projs = sorted(x[0] for x in valid_slice_proj)
        diffs = [projs[i + 1] - projs[i] for i in range(len(projs) - 1)]
        duplicate_positions = sum(1 for d in diffs if abs(d) < 1e-4)
        if duplicate_positions:
            add("fail", "duplicate_slice_position", f"检出 {duplicate_positions} 处空间位置重叠切片。")
        else:
            min_d, max_d = min(diffs), max(diffs)
            if min_d > 0 and (max_d - min_d) / min_d > 0.05:
                irregular_spacing = True
                add("warn", "irregular_slice_spacing", "切片间距不均匀，禁止直接视作等距三维体。")
            elif axcodes is not None and multi_frame_count == 0 and localizer_count == 0 and len(valid_slice_proj) == len(readable_meta):
                spatial_sort_verified = True

    if any(f["level"] == "fail" for f in findings):
        verdict = "fail"
    elif any(f["level"] == "warn" for f in findings):
        verdict = "partial" if truncated else "warn"
    else:
        verdict = "pass"

    return dict(
        version=VERSION,
        mode="preflight",
        verdict=verdict,
        network_accessed=False,
        pixel_data_loaded=False,
        spatial_sort_verified=spatial_sort_verified,
        irregular_spacing=irregular_spacing,
        inventory=dict(
            n_files_seen=len(files),
            n_readable=len(readable_meta),
            n_corrupt=corrupt_count,
            n_studies=len(study_tokens),
            n_series=len(series_tokens),
            duplicate_sop_count=dup_sop_count,
            duplicate_position_count=duplicate_positions,
            modalities=sorted(modalities),
            n_distinct_iop=len(iops),
            axcodes=axcodes,
            n_distinct_pixel_spacing=len(spacings),
            n_distinct_shapes=len(shapes),
            missing_iop_count=missing_iop,
            missing_ipp_count=missing_ipp,
            missing_spacing_count=missing_spacing,
            compressed_count=compressed_count,
            multi_frame_count=multi_frame_count,
            localizer_count=localizer_count,
            truncated=truncated,
        ),
        phi=dict(
            phi_tags_present=sorted(phi_tags),
            free_text_header_tags_present=sorted(free_text_present),
            private_tag_count=private_tag_count,
            burned_in_yes_count=burned_in_yes,
        ),
        deidentification_claim=DEID_DISCLAIMER,
        deidentification_note=DEID_NOTE,
        findings=findings,
        disclaimer="仅供工程预检，不代表片子正常、图像完整可诊断或已彻底脱敏。",
    )


def _run_sr_measurements(args):
    timeout = _validate_limits(args)
    deadline = time.monotonic() + timeout
    pydicom = _load_pydicom()
    hd = _load_highdicom()
    source = _checked_input(args.input, args.root)
    if not source.is_file():
        raise ValueError("sr_input_must_be_file")
    if source.stat().st_size > int(args.max_file_bytes):
        raise ValueError("size_limit_exceeded")
    if time.monotonic() > deadline:
        raise ValueError("timeout_reached")
    ds = pydicom.dcmread(str(source), stop_before_pixels=True)
    phi_tags = set()
    free_text_present = set()
    scan_state = dict(items=0, private_tag_count=0, burned_in_yes=0, truncated=False)
    _scan_dataset_phi(ds, phi_tags, free_text_present, scan_state)

    sr_phi_summary = dict(
        phi_tags_present=sorted(phi_tags),
        free_text_header_tags_present=sorted(free_text_present),
        private_tag_count=scan_state["private_tag_count"],
        burned_in_yes_count=scan_state["burned_in_yes"],
        phi_scan_truncated=scan_state["truncated"],
    )

    sr_sop_classes = {
        "1.2.840.10008.5.1.4.1.1.88.11",  # Basic Text SR
        "1.2.840.10008.5.1.4.1.1.88.22",  # Enhanced SR
        "1.2.840.10008.5.1.4.1.1.88.33",  # Comprehensive SR
        "1.2.840.10008.5.1.4.1.1.88.34",  # Comprehensive 3D SR
    }
    sop_cls = str(getattr(ds, "SOPClassUID", "") or "")
    if sop_cls not in sr_sop_classes:
        return dict(
            version=VERSION, mode="sr_measurements", status="unsupported_template",
            reason="not_supported_sr_sop_class", network_accessed=False,
            measurements=[], phi=sr_phi_summary, deidentification_claim=DEID_DISCLAIMER,
        )

    # Check TID 1500 template identifier
    tpl_id = None
    tpl_seq = getattr(ds, "ContentTemplateSequence", None)
    if tpl_seq and len(tpl_seq) > 0:
        tpl_id = str(getattr(tpl_seq[0], "TemplateIdentifier", "") or "")
    if tpl_id != "1500":
        return dict(
            version=VERSION, mode="sr_measurements", status="unsupported_template",
            reason="only_tid_1500_supported", network_accessed=False,
            measurements=[], phi=sr_phi_summary, deidentification_claim=DEID_DISCLAIMER,
        )

    sr_obj = None
    for cls_name in ("Comprehensive3DSR", "ComprehensiveSR", "EnhancedSR"):
        cls = getattr(hd.sr, cls_name, None)
        if cls is None:
            continue
        try:
            sr_obj = cls.from_dataset(ds)
            break
        except Exception:
            continue
    if sr_obj is None or not hasattr(sr_obj, "content"):
        return dict(
            version=VERSION, mode="sr_measurements", status="unsupported_template",
            reason="template_parse_failed", network_accessed=False,
            measurements=[], phi=sr_phi_summary, deidentification_claim=DEID_DISCLAIMER,
        )

    content = sr_obj.content
    if not isinstance(content, hd.sr.MeasurementReport):
        return dict(
            version=VERSION, mode="sr_measurements", status="unsupported_template",
            reason="not_measurement_report", network_accessed=False,
            measurements=[], phi=sr_phi_summary, deidentification_claim=DEID_DISCLAIMER,
        )

    groups = []
    for getter in (
        "get_image_measurement_groups",
        "get_planar_roi_measurement_groups",
        "get_volumetric_roi_measurement_groups",
    ):
        fn = getattr(content, getter, None)
        if fn is None:
            continue
        try:
            groups.extend(fn())
        except Exception:
            continue

    extracted = []
    unvalidated_concept_count = 0
    timed_out = False
    salt = os.urandom(16)
    for g_idx, grp in enumerate(groups, 1):
        if time.monotonic() > deadline:
            timed_out = True
            break
        g_token = f"group_{g_idx}"
        finding_type = None
        finding_site = None
        try:
            _, ft_m, ft_ok = _checked_concept(grp.finding_type)
            finding_type = ft_m
            if not ft_ok:
                unvalidated_concept_count += 1
        except Exception:
            pass
        try:
            fs_list = grp.finding_sites
            if fs_list:
                _, fs_m, fs_ok = _checked_concept(fs_list[0])
                finding_site = fs_m
                if not fs_ok:
                    unvalidated_concept_count += 1
        except Exception:
            pass
        track_tok = None
        try:
            tid_obj = grp.tracking_identifier
            if tid_obj is not None and tid_obj.uid:
                track_tok = _anon_token(salt, str(tid_obj.uid), "track")
        except Exception:
            pass
        try:
            meas_items = grp.get_measurements()
        except Exception:
            meas_items = []
        for mi in meas_items:
            if time.monotonic() > deadline:
                timed_out = True
                break
            try:
                q_code, q_name, q_ok = _checked_concept(mi.name)
                u_code, u_meaning, u_ok = _checked_concept(mi.unit)
                if not q_ok or not u_ok:
                    unvalidated_concept_count += 1
                val = str(mi.value) if mi.value is not None else None
                if val is not None and not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,9})?(?:[eE][+-]?[0-9]{1,4})?", val):
                    val = None
                extracted.append(dict(
                    group_id=g_token,
                    tracking_token=track_tok,
                    finding_type=finding_type,
                    finding_site=finding_site,
                    quantity_name=q_name,
                    quantity_code=q_code,
                    value=val,
                    unit_code=u_code,
                    unit_meaning=u_meaning,
                ))
            except Exception:
                continue

    return dict(
        version=VERSION,
        mode="sr_measurements",
        status="partial" if timed_out else ("ok" if extracted else "empty_measurements"),
        template_id="1500",
        network_accessed=False,
        pixel_data_loaded=False,
        measurements=extracted,
        unvalidated_concept_count=unvalidated_concept_count,
        phi=sr_phi_summary,
        deidentification_claim=DEID_DISCLAIMER,
        deidentification_note=DEID_NOTE,
        disclaimer="仅提取受支持 TID 1500 中通过编码体系白名单校验的结构化测量值与单位，不生成病灶或诊断结论。",
    )


def build_parser():
    p = _SilentArgumentParser(add_help=False, description="Optional local-only DICOM preflight and TID 1500 SR reader.")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=_SilentArgumentParser)
    sub.add_parser("capability", add_help=False)

    for name in ("preflight", "inventory", "sr_measurements"):
        sp = sub.add_parser(name, add_help=False)
        sp.add_argument("--root", required=True)
        sp.add_argument("--input", required=True)
        sp.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)
        sp.add_argument("--max-file-bytes", type=int, default=DEFAULT_MAX_INPUT_BYTES)
        sp.add_argument("--max-total-bytes", type=int, default=DEFAULT_MAX_TOTAL_BYTES)
        sp.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH)
        sp.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
        if args.cmd != "capability":
            _validate_limits(args)
    except (SystemExit, ValueError, TypeError):
        _emit(dict(status="unverified", code="invalid_arguments",
                   message="local DICOM arguments rejected; details suppressed to protect privacy"))
        return 2
    try:
        if args.cmd == "capability":
            pkgs = _probe_packages()
            _emit(dict(
                version=VERSION,
                mode="capability",
                network_accessed=False,
                packages=pkgs,
                fallback="use_text_report_with_imaging_py",
            ))
            return 0
        pkgs = _probe_packages()
        if not pkgs["pydicom"]["available"]:
            _emit(dict(
                version=VERSION,
                status="unavailable",
                reason="optional_dependency_missing",
                missing=["pydicom"],
                fallback="use_text_report_with_imaging_py",
                network_accessed=False,
            ))
            return 3
        if args.cmd == "sr_measurements" and not pkgs["highdicom"]["available"]:
            _emit(dict(
                version=VERSION,
                status="unavailable",
                reason="optional_dependency_missing",
                missing=["highdicom"],
                fallback="use_text_report_with_imaging_py",
                network_accessed=False,
            ))
            return 3
        if args.cmd in ("preflight", "inventory"):
            _emit(_run_preflight(args))
            return 0
        if args.cmd == "sr_measurements":
            _emit(_run_sr_measurements(args))
            return 0
        return 2
    except Exception:
        # Strict D06 privacy guard: NEVER emit exception text, raw filenames, paths, or UIDs!
        _emit(dict(
            version=VERSION,
            status="unverified",
            code="dicom_read_error",
            message="local DICOM input could not be processed; details suppressed to protect privacy",
            network_accessed=False,
        ))
        return 2


if __name__ == "__main__":
    sys.exit(main())
