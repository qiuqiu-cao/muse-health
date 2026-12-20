"""Stateless long-term health profile, staleness, episode classifier & follow-up helper (Muse Health 15.5).

Pure Python 3.10+ standard library. Zero network access, ZERO disk writes.
All profile storage/import/delete tests operate exclusively on in-memory synthetic JSON objects.
Never touches real user health records, never claims persistence or reminder scheduling when unavailable.
"""
from datetime import date
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import re
import sys

VERSION = "15.0.0-rc6"
LIMIT_BYTES = 65536

VERIFICATION_TAGS = ("user_confirmed", "clinician_recorded", "pending_verification", "voided")
EPISODE_TYPES = (
    "new_episode",
    "recurrence",
    "persistent_unimproved",
    "recent_worsening",
    "suspected_adverse_effect",
    "routine_followup",
)
STALE_DAYS = {
    "allergies": 365,
    "chronic_meds": 90,
    "recent_actual_intake": 7,
    "past_conditions": 365,
    "key_results": 180,
    "goals": 90,
    "pending_items": 30,
}
DATE_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})$")


def _need(ok, msg="invalid profile_followup input"):
    if not ok:
        raise ValueError(msg)


def _unique(pairs):
    d = dict(pairs)
    _need(len(d) == len(pairs), "duplicate JSON keys")
    return d


def _reject_constant(tok):
    raise ValueError(f"non-finite JSON constant: {tok}")


def _parse_date(val):
    if val is None or val == "unknown":
        return None
    _need(type(val) is str)
    m = DATE_RE.fullmatch(val.strip())
    _need(m is not None, "invalid ISO date")
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _validate_current_visit(cv):
    if cv is None:
        return None
    _need(type(cv) is dict)
    req_cv = {"chief_complaint", "onset_relation", "course_change", "new_red_flags"}
    opt_cv = {"suspected_med_trigger", "efficacy_feedback", "function_impact", "adverse_reactions", "adherence_barriers"}
    _need(req_cv <= set(cv) and set(cv) <= (req_cv | opt_cv))
    _need(type(cv["chief_complaint"]) is str and bool(cv["chief_complaint"].strip()) and len(cv["chief_complaint"]) <= 200)
    _need(cv["onset_relation"] in ("brand_new", "same_as_past_after_resolved", "ongoing_from_prior", "routine_check"))
    _need(cv["course_change"] in ("improving", "unchanged", "worsening", "new_onset"))
    _need(type(cv["new_red_flags"]) is bool)
    med_trig = cv.get("suspected_med_trigger", False)
    _need(type(med_trig) is bool)
    for k in ("efficacy_feedback", "function_impact", "adverse_reactions", "adherence_barriers"):
        if k in cv and cv[k] is not None:
            _need(type(cv[k]) is str and len(cv[k]) <= 240, f"{k} must be short str")
    return cv


# Standalone scripts share this contract via bench/test_rc2.py.
def _unknown_text(value):
    token = value.strip().rstrip("。.,，!！;；:：?？").strip().casefold()
    return token in {
        "", "-", "—", "n/a", "na", "null", "unknown", "none provided", "not sure",
        "not known", "not asked", "unsure", "unspecified", "missing", "not provided",
        "未知", "未问", "未询问", "未提供", "未提及", "未说明", "未确认", "未核实",
        "未报告", "未标注", "未注明", "未填写", "待核实", "待确认", "待补充", "缺失",
        "不明", "不详", "不确定", "不清楚", "暂不清楚", "不知道", "忘了", "记不清", "不记得",
    } or bool(re.fullmatch(r"x[1-9][0-9]?", token))


def _validate_item(it: dict, section: str, subject: str):
    _need(type(it) is dict)
    req = {"id", "label", "source", "recorded_date", "verification_tag", "validity"}
    opt = {"reaction_type", "detail", "supersedes", "clinician_reviewed", "subject"}
    _need(req <= set(it) and set(it) <= (req | opt))
    _need(type(it["id"]) is str and bool(it["id"].strip()))
    _need(type(it["label"]) is str and bool(it["label"].strip()) and len(it["label"]) <= 200)
    _need(type(it["source"]) is str and bool(it["source"].strip()))
    rd = _parse_date(it["recorded_date"])
    vtag = it["verification_tag"]
    val_st = it["validity"]
    _need(vtag in VERIFICATION_TAGS and val_st in ("current", "stale", "superseded", "voided"))
    if vtag != "voided" and _unknown_text(it["label"]):
        vtag = "pending_verification"
    if section == "allergies":
        rt = it.get("reaction_type")
        _need(rt is None or (type(rt) is str and len(rt) <= 120))
    det = it.get("detail")
    _need(det is None or (type(det) is str and len(det) <= 240))
    crev = it.get("clinician_reviewed")
    _need(crev is None or type(crev) is bool)
    sup = it.get("supersedes")
    _need(sup is None or (type(sup) is str and bool(sup.strip())))
    it_subj = it.get("subject", subject)
    _need(type(it_subj) is str and bool(it_subj.strip()))
    return dict(
        id=it["id"].strip(),
        section=section,
        subject=it_subj.strip(),
        label=it["label"].strip(),
        source=it["source"].strip(),
        recorded_date=it["recorded_date"],
        recorded_dt=rd,
        verification_tag=vtag,
        validity=val_st,
        reaction_type=it.get("reaction_type"),
        detail=it.get("detail"),
        supersedes=sup.strip() if sup else None,
        clinician_reviewed=crev,
    )


@lru_cache(maxsize=1)
def _triage_screen():
    # Run only the hash-pinned installed sibling. Do not use sys.path or a .pyc.
    path = Path(__file__).resolve().with_name("triage_dx.py")
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024:
            return None
        source = path.read_bytes()
        if hashlib.sha256(source).hexdigest() != "37a0ad2a7b5071e39cb36345a375c016b6782c5ed620a41f71738c827df49724":
            return None
    except OSError:
        return None
    namespace = {"__name__": "_profile_triage", "__file__": str(path)}
    exec(compile(source, str(path), "exec"), namespace)
    return namespace["visit_signals"]


def _visit_risk(cv):
    if not cv:
        return set()
    screen = _triage_screen()
    return screen(cv) if screen else {"clarify"}


def evaluate_profile(data: dict) -> dict:
    try:
        result = _evaluate_profile(data)
        if result["state"] == "urgent_action":
            result.update(action="立即联系当地急救或急诊，不等复诊、记录或用药核查。",
                          followup_plan=None, portable_summary_card=dict(redacted=True))
        return result
    except (ValueError, TypeError, KeyError):
        cv = data.get("current_visit") if type(data) is dict else None
        if type(cv) is not dict or (cv.get("new_red_flags") is not True and "urgent" not in _visit_risk(cv)):
            raise
        return dict(state="urgent_action", invalid_input=True, memory_status="unavailable",
                    today_priority_prompt="当次有危险信号，请立即求助或急诊评估，不等档案补齐。",
                    portable_summary_card=None)


def _evaluate_profile(data: dict) -> dict:
    """Validate minimal profile, detect staleness & supersedes revocation, classify episode, build follow-up & portable card."""
    _need(type(data) is dict)
    req = {"subject", "as_of_date"}
    opt = {
        "profile_available", "persistence_available", "scheduling_available", "save_requested",
        "save_succeeded", "suppress_chat_echo", "user_refers_prior_history",
        "allergies", "chronic_meds", "recent_actual_intake", "past_conditions",
        "key_results", "goals", "pending_items", "current_visit",
    }
    _need(req <= set(data) and set(data) <= (req | opt))
    subject = data["subject"]
    _need(type(subject) is str and bool(subject.strip()))
    as_of = _parse_date(data["as_of_date"])
    _need(as_of is not None, "as_of_date must be valid ISO date")

    profile_avail = data.get("profile_available", True)
    persist_avail = data.get("persistence_available", False)
    sched_avail = data.get("scheduling_available", False)
    save_req = data.get("save_requested", False)
    save_ok = data.get("save_succeeded", False)
    suppress_echo = data.get("suppress_chat_echo", False)
    refers_prior = data.get("user_refers_prior_history", False)
    _need(all(type(b) is bool for b in (profile_avail, persist_avail, sched_avail, save_req, save_ok, suppress_echo, refers_prior)))

    pub_subject = "redacted" if suppress_echo else subject
    pub_as_of = "redacted" if suppress_echo else data["as_of_date"]

    # Honesty guard: save_succeeded CANNOT be True if persistence_available is False
    honesty_notices = []
    if save_req and (not persist_avail or not save_ok):
        honesty_notices.append(
            "本地保存未成功或当前环境无持久化权限，未写入健康档案；已生成可由您自行复制保存的最短结构化摘要。"
        )
    if not sched_avail:
        honesty_notices.append("当前环境不具备自动定时提醒/调度能力，不会声称已为您设置复诊或服药提醒。")

    # Validate current_visit FIRST so today's red flag ALWAYS overrides missing prior history (P0-3)
    cv = _validate_current_visit(data.get("current_visit"))
    signals = _visit_risk(cv)
    urgent_flag = bool(cv is not None and (cv["new_red_flags"] or "urgent" in signals))

    # Missing memory / no history handling ("上次那个又犯了")
    if not profile_avail:
        return dict(
            state="urgent_action" if urgent_flag else "hold",
            subject=pub_subject,
            as_of_date=pub_as_of,
            memory_status="unavailable",
            today_priority_prompt=(
                "当次就诊出现新发危险信号，请立即按急症指引求助或急诊评估，不等调取既往病史。"
                if urgent_flag else
                "当前对话无法调取您以往的病史记录，我不会假装知道上次的具体情况。请先告诉我今天最不舒服的症状是什么、何时开始的、有没有胸闷气促/高热/剧痛等警示信号，以及目前在用什么药。"
            ),
            episode_assessment=dict(
                episode_type="urgent_today_no_history" if urgent_flag else "unknown_no_history",
                today_first=True,
                rationale="当天急症与当次症状永远优先于历史档案；缺少既往历史档案时绝不假装知情。",
            ),
            active_items={},
            stale_items=[],
            revoked_items=[],
            conflicts=[],
            unreviewed_results=[],
            portable_summary_card=None,
            persistence_status=dict(
                persistence_available=persist_avail,
                save_requested=save_req,
                saved=False,
                scheduling_available=sched_avail,
                reminder_scheduled=False,
            ),
            honesty_notices=honesty_notices,
        )

    sections = ("allergies", "chronic_meds", "recent_actual_intake", "past_conditions", "key_results", "goals", "pending_items")
    all_items = {}
    section_lists = {}
    for sec in sections:
        raw_list = data.get(sec, [])
        _need(type(raw_list) is list and len(raw_list) <= 40)
        parsed = []
        for it in raw_list:
            p = _validate_item(it, sec, subject)
            _need(p["id"] not in all_items, f"duplicate profile item id: {p['id']}")
            all_items[p["id"]] = p
            parsed.append(p)
        section_lists[sec] = parsed

    # Validate supersedes DAG (reject missing, self, cross-subject, cross-section, cycle)
    superseded_by = {}
    for iid, it in all_items.items():
        tgt = it["supersedes"]
        if tgt is None:
            continue
        _need(tgt in all_items and tgt != iid, "invalid supersedes target")
        _need(all_items[tgt]["subject"] == it["subject"], "cross-subject supersedes blocked")
        _need(all_items[tgt]["section"] == it["section"], "cross-section supersedes blocked")
        superseded_by.setdefault(tgt, []).append(iid)
    for iid, it in all_items.items():
        seen = {iid}
        cur = it["supersedes"]
        while cur is not None:
            _need(cur not in seen, "supersedes cycle")
            seen.add(cur)
            cur = all_items[cur]["supersedes"]

    active_items = {sec: [] for sec in sections}
    stale_items = []
    revoked_items = []
    conflicts = []
    unreviewed_results = []

    for sec in sections:
        max_age = STALE_DAYS[sec]
        for it in section_lists[sec]:
            iid = it["id"]
            pub_iid = "redacted" if suppress_echo else iid
            if it["subject"] != subject:
                revoked_items.append(dict(id=iid, section=sec, reason="subject_mismatch"))
                conflicts.append(dict(code="profile_subject_mismatch", items=[pub_iid], detail="档案条目归属他人，已隔离不套用于本人。"))
                continue
            if iid in superseded_by:
                revoked_items.append(dict(id=iid, section=sec, reason="superseded", superseded_by=sorted(superseded_by[iid])))
                if it["validity"] == "current" and it["verification_tag"] != "voided":
                    conflicts.append(dict(
                        code="profile_superseded_dual_active",
                        items=["redacted"] if suppress_echo else ([iid] + sorted(superseded_by[iid])),
                        detail="旧档案记录已被新记录更正，依赖旧记录的建议须同步撤销并重算。",
                    ))
                continue
            if it["validity"] in ("voided", "superseded") or it["verification_tag"] == "voided":
                revoked_items.append(dict(id=iid, section=sec, reason="voided"))
                continue

            age_days = (as_of - it["recorded_dt"]).days if it["recorded_dt"] is not None else None
            if age_days is not None and age_days < 0:
                conflicts.append(dict(
                    code="profile_future_date",
                    items=[pub_iid],
                    detail="档案条目记录日期晚于当前日期，请先核实准确日期，不自动采信。",
                ))
            pending = it["verification_tag"] == "pending_verification"
            if pending:
                conflicts.append(dict(code="profile_pending_verification", items=[pub_iid],
                                      detail="档案条目仍待核实，请先确认，不能作为既定事实使用。"))
            is_stale = (
                it["validity"] == "stale"
                or age_days is None
                or age_days > max_age
            )
            pub_label = "redacted" if suppress_echo else it["label"]
            pub_rdate = "redacted" if suppress_echo else it["recorded_date"]
            pub_react = ("redacted" if (suppress_echo and it["reaction_type"] is not None) else it["reaction_type"])
            pub_age = None if suppress_echo else age_days
            entry = dict(
                id=pub_iid,
                label=pub_label,
                recorded_date=pub_rdate,
                age_days=pub_age,
                verification_tag=it["verification_tag"],
                validity=("pending_verification" if pending or (age_days is not None and age_days < 0)
                          else "stale" if is_stale else "current"),
                reaction_type=pub_react,
            )
            active_items[sec].append(entry)
            if is_stale:
                if suppress_echo:
                    stale_prompt = "存在需重新确认的历史健康记录（已按隐私设置隐藏内容），请先核实当前是否仍有效，不自动默认沿用。"
                elif age_days is None:
                    stale_prompt = f"历史记录「{it['label']}」缺少记录日期，请先确认当前是否仍有效，不自动默认沿用。"
                else:
                    stale_prompt = f"历史记录「{it['label']}」距今已 {age_days} 天，请先确认当前是否仍有效，不自动默认沿用。"
                stale_items.append(dict(
                    id=pub_iid, section=sec, label=pub_label, recorded_date=pub_rdate,
                    age_days=pub_age, prompt=stale_prompt,
                ))
            if sec == "key_results" and it["clinician_reviewed"] is False:
                unreviewed_results.append(dict(
                    id=pub_iid, label=pub_label, recorded_date=pub_rdate,
                    note="该重要检查结果尚未由医生/专业人员复核，请安排门诊或复诊确认。",
                ))

    # Episode classification & today-first follow-up assessment
    episode_assessment = None
    followup_plan = None
    if cv is not None:
        med_trig = cv.get("suspected_med_trigger", False)
        if med_trig:
            ep_type = "suspected_adverse_effect"
            ep_zh = "疑似药物/干预相关不良反应"
        elif cv["course_change"] == "worsening":
            ep_type = "recent_worsening"
            ep_zh = "近期恶化"
        elif cv["onset_relation"] == "ongoing_from_prior" and cv["course_change"] == "unchanged":
            ep_type = "persistent_unimproved"
            ep_zh = "持续未缓解"
        elif cv["onset_relation"] == "same_as_past_after_resolved":
            ep_type = "recurrence"
            ep_zh = "缓解后复发"
        elif cv["onset_relation"] == "routine_check":
            ep_type = "routine_followup"
            ep_zh = "常规复诊随访"
        else:
            ep_type = "new_episode"
            ep_zh = "新病程"

        episode_assessment = dict(
            episode_type=ep_type,
            episode_label_zh=ep_zh,
            today_first=True,
            rethink_required=ep_type in ("persistent_unimproved", "recent_worsening", "suspected_adverse_effect", "recurrence"),
            rationale="当天症状与紧迫性优先于既往档案；持续未缓解、恶化或疑似不良反应须重新评估病因与用药，不机械沿用旧结论。",
        )
        followup_plan = dict(
            track_efficacy="redacted" if suppress_echo else cv.get("efficacy_feedback", "待记录：核心症状较前改善/持平/加重"),
            track_function="redacted" if suppress_echo else cv.get("function_impact", "待记录：对睡眠、白天专注力、工作与日常活动的影响"),
            track_adverse_reactions="redacted" if suppress_echo else cv.get("adverse_reactions", "待记录：有无皮疹、胃痛、头晕、心悸或嗜睡等不良反应"),
            track_adherence_barriers="redacted" if suppress_echo else cv.get("adherence_barriers", "待记录：实际漏服/未执行原因（加班、忘服、副作用等）"),
            early_return_triggers=[
                "症状明显加重、波及呼吸/胸痛/神经系统或出现高热",
                "疑似药物皮疹、面部口唇肿胀、呼吸困难或黑便黄疸",
                "按预期窗口期持续未改善或反复发作",
            ],
            unreviewed_results_count=len(unreviewed_results),
            reminder_scheduled=False,
            reminder_note="未自动设置提醒（当前无调度权限），建议您自行在手机日历设置复诊备忘。",
        )

    # Build portable minimal summary card when persistence is unavailable (respect suppress_chat_echo!)
    portable_card = None
    if not persist_avail or (save_req and not save_ok):
        if suppress_echo:
            portable_card = dict(
                redacted=True,
                note="已按隐私设置隐藏个人健康详情回显；如需离线保留，请您在本地加密备忘录自行记录。",
            )
        else:
            portable_card = dict(
                redacted=False,
                format="muse-health-minimal-summary-v15",
                subject=subject,
                as_of_date=data["as_of_date"],
                allergies=[
                    f"{x['label']}（{x['reaction_type'] or '反应待补'}；{x['verification_tag']}）"
                    for x in active_items["allergies"] if x["validity"] == "current"
                ],
                chronic_meds=[f"{x['label']}（{x['recorded_date']}）" for x in active_items["chronic_meds"] if x["validity"] == "current"],
                past_conditions=[x["label"] for x in active_items["past_conditions"] if x["validity"] == "current"],
                unreviewed_results=[x["label"] for x in unreviewed_results],
                pending_items=[x["label"] for x in active_items["pending_items"] if x["validity"] == "current"],
                needs_confirmation=[dict(section=section, label=row["label"], reason=row["validity"])
                                    for section, rows in active_items.items()
                                    for row in rows if row["validity"] != "current"],
                usage_note="本摘要仅在当前回复中生成，未写入磁盘或外部服务；下次新对话可直接粘贴并先确认是否有变更。",
            )

    if urgent_flag:
        state = "urgent_action"
    elif "clarify" in signals or (cv and (cv["course_change"] == "worsening" or cv.get("suspected_med_trigger"))):
        state = "hold"
        conflicts.append(dict(code="recheck_current_visit", items=["current_visit"],
                              detail="核实当前症状、加重或可疑药物反应，严重危险立即求助，不沿用旧结论。"))
    elif conflicts or stale_items or (refers_prior and not any(active_items.values())):
        state = "hold"
    else:
        state = "discuss_only"

    revoked_out = (
        [dict(id="redacted", section=r["section"], reason=r["reason"]) for r in revoked_items]
        if suppress_echo else revoked_items
    )

    return dict(
        state=state,
        subject=pub_subject,
        as_of_date=pub_as_of,
        memory_status="available_in_session",
        active_items=active_items,
        stale_items=stale_items,
        revoked_items=revoked_out,
        conflicts=conflicts,
        unreviewed_results=unreviewed_results,
        episode_assessment=episode_assessment,
        followup_plan=followup_plan,
        portable_summary_card=portable_card,
        persistence_status=dict(
            persistence_available=persist_avail,
            save_requested=save_req,
            saved=bool(persist_avail and save_req and save_ok),
            scheduling_available=sched_avail,
            reminder_scheduled=False,
        ),
        honesty_notices=honesty_notices,
        limit="默认不落盘保存患者内容；历史档案不自动覆盖当天症状，过期条目须先重新确认。",
    )


def _bridge_ids(data: dict) -> tuple[list[str], list[str], list[str]]:
    """Internal helper for review.py claim bridge without exposing raw IDs in evaluate_profile() output."""
    if type(data) is not dict or data.get("profile_available", True) is False:
        return [], [], []
    subject = data.get("subject")
    as_of = _parse_date(data.get("as_of_date")) if type(data.get("as_of_date")) is str else None
    if type(subject) is not str or not subject.strip() or as_of is None:
        return [], [], []
    sections = ("allergies", "chronic_meds", "recent_actual_intake", "past_conditions", "key_results", "goals", "pending_items")
    all_items = {}
    superseded_by = {}
    try:
        for sec in sections:
            raw_list = data.get(sec, [])
            if type(raw_list) is not list:
                return [], [], []
            for raw_it in raw_list:
                it = _validate_item(raw_it, sec, subject)
                all_items[it["id"]] = it
                if it["supersedes"] is not None:
                    superseded_by.setdefault(it["supersedes"], []).append(it["id"])
    except (ValueError, TypeError, KeyError):
        return [], [], []
    active_fresh, revoked, stale_or_future = [], [], []
    for iid, it in all_items.items():
        if it["subject"] != subject or iid in superseded_by or it["validity"] in ("voided", "superseded") or it["verification_tag"] in ("voided", "pending_verification"):
            revoked.append(iid)
            continue
        age_days = (as_of - it["recorded_dt"]).days if it["recorded_dt"] is not None else None
        if age_days is None or age_days < 0 or it["validity"] == "stale" or age_days > STALE_DAYS[it["section"]]:
            stale_or_future.append(iid)
        else:
            active_fresh.append(iid)
    return active_fresh, revoked, stale_or_future


def catalog() -> dict:
    return dict(
        verification_tags=list(VERIFICATION_TAGS),
        episode_types=list(EPISODE_TYPES),
        stale_thresholds_days=dict(STALE_DAYS),
        disk_writes=False,
        network_access=False,
    )


def main(argv):
    try:
        _need(len(argv) == 1)
        mode = argv[0]
        if mode == "catalog":
            out = catalog()
        else:
            _need(mode == "evaluate")
            raw = sys.stdin.buffer.read(LIMIT_BYTES + 1)
            _need(len(raw) <= LIMIT_BYTES)
            data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_reject_constant)
            out = evaluate_profile(data)
        print(json.dumps(dict(version=VERSION, mode=mode, record=out), ensure_ascii=False))
        return 0
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        print('{"status":"unverified","reason":"invalid_profile_input"}')
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
