#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pre_screen.py — 通用确定性岗位资格预筛引擎（100% 由用户 profile.yaml 驱动，零个人硬编码）。

三轨设计：
  1. strict：体制内/强门槛单位，四项硬资格（专业/学历/届别/截止）严格判定，缺失或模糊进 unverified；
  2. inspect_never_drop：用户重点关注赛道，绝不输出 veto，一律输出 inspect 并带明晰初判标签；
  3. general：常规岗位筛选，执行四项检查 + category_veto（命中 veto_whitelist 自动豁免）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attach_extract
from common import TEMPLATES_DIR, configure_utf8_stdio, load_yaml, resolve_data_dir

PHONE_RE = re.compile(r"(?<!\d)(0\d{2,3}-?\d{7,8}|1[3-9]\d{9})(?!\d)")


def load_profile(profile_path: Optional[Path] = None, data_dir: Optional[Path] = None) -> Dict[str, Any]:
    if profile_path:
        p = Path(profile_path)
        if not p.is_file():
            raise FileNotFoundError(f"指定的 profile 文件不存在: {p}")
        return load_yaml(p)
    if data_dir:
        candidate = data_dir / "config" / "profile.yaml"
        if candidate.is_file():
            return load_yaml(candidate)
    return load_yaml(TEMPLATES_DIR / "profile.template.yaml")


def _as_str_list(val: Any) -> List[str]:
    if not isinstance(val, (list, tuple)):
        return []
    out: List[str] = []
    for item in val:
        if item is None:
            continue
        s = str(item).strip()
        if s:
            out.append(s)
    return out


def _contains_any(text: str, patterns: Any) -> Optional[str]:
    for p in _as_str_list(patterns):
        if p in text:
            return p
    return None


def _is_negated_before(text: str, token: str) -> bool:
    neg_rx = re.compile(r"(?:不含|不接收|不接受|不包括|并非|排除|非)[^\n。；;]{0,24}" + re.escape(token))
    for m in re.finditer(re.escape(token), text):
        prefix = text[max(0, m.start() - 28):m.start()]
        # 仅在当前分句内判定否定词（遇到句号/分号/逗号重算？含“不含A及B”跨顿号/及，仅句号/分号隔断）
        clause_start = max(prefix.rfind("。"), prefix.rfind("；"), prefix.rfind(";"), prefix.rfind("\n"))
        if clause_start != -1:
            prefix = prefix[clause_start + 1:]
        if re.search(r"(?:不含|不接收|不接受|不包括|排除)[^，,]{0,24}$", prefix) or re.search(r"(?:并非|非)\s*$", prefix):
            pass
        elif not re.search(re.escape(token) + r"\s*(?:除外|不收|不接受|不予考虑)", text[m.start():m.end() + 8]):
            return False
    # 所有出现位置都被否定了，或者至少检查是否存在负向匹配
    return bool(neg_rx.search(text) or re.search(re.escape(token) + r"\s*(?:除外|不收|不接受|不予考虑)", text))


def extract_contact_phone(text: str) -> str:
    if not text:
        return ""
    m = PHONE_RE.search(text)
    return m.group(1) if m else ""


_DISCIPLINE_FALSE_SUBSTR = {
    "法学": ("非法学",),
    "医学": ("兽医学", "生物医学工程", "非医学"),
    "理学": ("管理学", "护理学", "伦理学", "药理学", "地理学", "心理学"),
    "历史": ("历史建筑保护工程",),
}


def _name_matches_safely(name: str, text: str) -> bool:
    if name not in text:
        return False
    scrubbed = text
    for fp in _DISCIPLINE_FALSE_SUBSTR.get(name, ()):
        if fp in scrubbed:
            scrubbed = scrubbed.replace(fp, "")
    if name not in scrubbed:
        return False
    # 只要有任意一处出现未被否定，即视为正向命中（修复「法学、非法学」）
    for m in re.finditer(re.escape(name), scrubbed):
        prefix = scrubbed[max(0, m.start() - 28):m.start()]
        clause_start = max(prefix.rfind("。"), prefix.rfind("；"), prefix.rfind(";"), prefix.rfind("\n"), prefix.rfind("（"), prefix.rfind("("))
        if clause_start != -1:
            prefix = prefix[clause_start + 1:]
        neg_before = bool(
            re.search(r"(?:不含|不接收|不接受|不包括|排除)[^，,。；;]{0,24}$", prefix)
            or re.search(r"(?:并非|非)\s*$", prefix)
        )
        neg_after = bool(re.match(r"\s*(?:除外|不收|不接受|不予考虑)", scrubbed[m.end():m.end() + 8]))
        if not neg_before and not neg_after:
            return True
    return False


def match_major(major_text: str, profile: Dict[str, Any]) -> Tuple[str, str]:
    """基于用户 profile.yaml 动态执行词边界与否定保护专业匹配。返回 (hit|ambiguous|miss|missing, detail)。"""
    s = (major_text or "").strip()
    if not s:
        return "missing", "未提取到专业要求"

    major_cfg = profile.get("major") if isinstance(profile.get("major"), dict) else {}
    exact_names = _as_str_list(major_cfg.get("exact_names"))
    codes = _as_str_list(major_cfg.get("codes"))
    broad_cats = _as_str_list(major_cfg.get("broad_categories"))
    amb_terms = _as_str_list(major_cfg.get("ambiguous_terms"))
    ineligible_list = _as_str_list(major_cfg.get("ineligible_examples"))

    # 1. 不限专业通用放行（含否定/排除检查）
    for universal in ("不限专业", "专业不限"):
        if universal in s and not _is_negated_before(s, universal):
            if any(k in s for k in ("不含", "除外", "不包括")):
                return "ambiguous", f"含「{universal}」但附带排除条件，建议人工复核"
            return "hit", f"命中「{universal}」"
    if re.fullmatch(r"不限[。.,，、\s]*", s):
        return "hit", "专业栏为「不限」"

    # 2. 明确排除例优先拦阻（若无任何非排除正向命中）
    ineligible_hit = _contains_any(s, ineligible_list)

    # 3. 精确专业名称（含跨学科防误中与否定守卫）
    explicitly_excluded_exact: List[str] = []
    for name in exact_names:
        if _name_matches_safely(name, s):
            return "hit", f"命中精确专业「{name}」"
        if name in s and _is_negated_before(s, name):
            explicitly_excluded_exact.append(name)

    # 4. 学科/专业代码（严格字母数字及典型前缀边界，防 0812 命中 0812A/2026-0812/GW0812）
    for code in codes:
        c = code.translate(str.maketrans("０１２３４５６７８９", "0123456789")).upper()
        norm_s = s.translate(str.maketrans("０１２３４５６７８９", "0123456789")).upper()
        rx = re.compile(rf"(?<![A-Za-z0-9-]){re.escape(c)}(?![A-Za-z0-9])")
        if rx.search(norm_s) and not _is_negated_before(norm_s, c):
            return "hit", f"命中专业代码「{c}」"

    # 若原文明确排除考生精确专业（如「经济学门类（不含金融学）」），不得被大类放行
    if explicitly_excluded_exact:
        return "miss", f"明确排除「{explicitly_excluded_exact[0]}」（原文：{s[:45]}）"

    # 5. 上位专业大类/门类
    for cat in broad_cats:
        if _name_matches_safely(cat, s):
            return "hit", f"命中大类「{cat}」"

    if ineligible_hit:
        return "miss", f"要求「{s[:40]}」（命中典型不符项「{ineligible_hit}」）"

    # 6. 歧义词或“等相关”提示致电核实
    for amb in amb_terms:
        if amb in s:
            return "ambiguous", f"命中宽泛词「{amb}」，建议核实目录或致电确认"
    if "等相关" in s or "类同专业" in s:
        return "ambiguous", "包含「等相关/类同专业」表述，建议核对或致电确认"

    has_rules = bool(exact_names or codes or broad_cats)
    if not has_rules:
        return "ambiguous", "尚未配置专业规则，暂标待核实"

    return "miss", f"未命中已配置的任何专业/代码/大类（原文：{s[:45]}）"


def _parse_deadline(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    raw = str(s).strip()
    found: List[Tuple[int, date]] = []
    for m in re.finditer(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", raw):
        try:
            found.append((m.start(), date(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
        except ValueError:
            continue
    for m in re.finditer(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)", raw):
        try:
            found.append((m.start(), date(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
        except ValueError:
            continue
    if not found:
        return None
    # 混合格式区间（如 2026年12月20日至20261231）按文本顺序取最后一个合法日期作为截止日
    found.sort(key=lambda item: item[0])
    return found[-1][1]


_EDU_RANK_ITEMS = (
    ("博士", 4),
    ("硕士", 3),
    ("研究生", 3),
    ("本科", 2),
    ("学士", 2),
    ("大专", 1),
    ("专科", 1),
)


def _cand_edu_rank(edu_level: str) -> int:
    # 必须先匹配「博士」，避免「博士研究生」误落入「研究生」(3)
    for k, v in _EDU_RANK_ITEMS:
        if k in (edu_level or ""):
            return v
    return 0


def check_education(job: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, str]:
    text = str(job.get("education_requirement") or job.get("educationRequirement") or "").strip()
    if not text:
        return {"status": "missing", "detail": "未提取到学历要求"}
    edu_cfg = profile.get("education") if isinstance(profile.get("education"), dict) else {}
    cand = profile.get("candidate") if isinstance(profile.get("candidate"), dict) else {}
    cand_rank = _cand_edu_rank(str(cand.get("education_level") or ""))

    # 剥离“优先/不限博士”括号附加语，防止误杀合格岗位
    stripped_text = re.sub(r"[（(][^（）()]{0,20}(?:优先|不限)[^（）()]{0,10}[）)]", "", text)
    stripped_text = re.sub(r"不限博士(?:学位|学历)?", "", stripped_text)
    if not re.search(r"仅限|限博士|博士及以上|博士研究生及以上", stripped_text):
        stripped_text = re.sub(r"(?:有?博士学位者?|博士研究生及以上|博士)优先", "", stripped_text)
    # 识别「硕士研究生或博士研究生」「硕士或博士」均允许硕士报考
    allows_master = bool(re.search(r"(?:硕士|本科|研究生)(?:研究生|学历|学位)?\s*(?:及以上|或博士|、博士|/|及博士)", text))

    fail_hit = _contains_any(stripped_text, edu_cfg.get("fail_patterns"))
    if fail_hit:
        # 若候选人本身是博士，或原文同时接受硕士/本科，则博士排除词不生效
        if (cand_rank >= 4 or allows_master) and "博士" in fail_hit:
            return {"status": "pass", "detail": f"满足「{text[:30]}」"}
        return {"status": "fail", "detail": f"命中排除学历「{fail_hit}」"}

    # 基于候选人学历层级判断是否满足“仅限博士 / 限博士”等
    if cand_rank and cand_rank < 4 and re.search(r"(?:仅限|限)博士|博士研究生", stripped_text):
        if not allows_master:
            return {"status": "fail", "detail": f"要求博士学历，高于候选人当前学历（{cand.get('education_level')}）"}
    if cand_rank and cand_rank >= 3 and re.search(r"仅限本科|本科以下|仅限大专", stripped_text):
        return {"status": "fail", "detail": f"限定较低学历「{stripped_text[:20]}」，与候选人学历不符"}
    if cand_rank and cand_rank < 3 and re.search(r"硕士及以上|研究生及以上|仅限硕士", stripped_text):
        return {"status": "fail", "detail": f"要求硕士及以上，高于候选人当前学历（{cand.get('education_level')}）"}

    if "学历不限" in text or "不限博士" in text or re.fullmatch(r"不限[。.,，、\s]*", text):
        return {"status": "pass", "detail": f"学历不限或兼容（{text[:25]}）"}
    pass_hit = _contains_any(text, edu_cfg.get("pass_patterns"))
    if pass_hit:
        return {"status": "pass", "detail": f"命中学历「{pass_hit}」"}
    return {"status": "ambiguous", "detail": f"学历表述「{text[:30]}」需人工确认"}


def check_cohort(job: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, str]:
    raw_field = str(job.get("cohort_requirement") or job.get("classRequirement") or "").strip()
    text = raw_field
    if not text:
        body = str(job.get("text") or "").strip()
        # 优先匹配「招聘对象/届别」，仅在含届别关键词时使用「面向」，防止被「面向全国招聘」提前截断
        m_ctx = re.search(r"(?:招聘对象|届别要求|届别)[：:\s]*([^\n。；;]{2,40})", body)
        if m_ctx:
            text = m_ctx.group(1).strip()
        else:
            for m_face in re.finditer(r"面向[：:\s]*([^\n。；;]{2,40})", body):
                seg = m_face.group(1).strip()
                if re.search(r"20\d{2}\s*届|应届|往届|毕业|在职|择业期|不限", seg):
                    text = seg
                    break
        if not text:
            m_yr = re.search(r"(20\d{2}\s*届[^\n，,。；;]{0,12}|(?:仅限)?(?:应届|往届|社会在职|择业期)[^\n，,。；;]{0,12})", body)
            text = m_yr.group(1).strip() if m_yr else ""
    if not text:
        return {"status": "missing", "detail": "未提取到届别/身份要求"}

    if any(k in text for k in ("届别不限", "应往届均可", "不限届别")) or re.fullmatch(r"不限[。.,，、\s]*", text):
        return {"status": "pass", "detail": f"届别不限（原文：{text[:25]}）"}

    cohort_cfg = profile.get("cohort") if isinstance(profile.get("cohort"), dict) else {}
    fail_patterns = _as_str_list(cohort_cfg.get("fail_patterns"))
    pass_patterns = _as_str_list(cohort_cfg.get("pass_patterns"))

    # 先查否定与排除句式，避免 fail 被宽泛 pass 词（如 '2027'/'应届'）覆盖
    for fp in fail_patterns:
        if fp in text:
            return {"status": "fail", "detail": f"命中排除身份「{fp}」"}
    if re.search(r"不含应届|不接收[^\n，,。]{0,8}应届|仅限往届|社会在职人员（不含应届）", text):
        return {"status": "fail", "detail": f"排除应届毕业生（原文：{text[:30]}）"}
    for pp in pass_patterns:
        if pp in text and _is_negated_before(text, pp):
            return {"status": "fail", "detail": f"明确排除「{pp}」（原文：{text[:30]}）"}
    cand_yr = str(((profile.get("candidate") or {}).get("graduation_year")) or "")
    explicit_yrs = re.findall(r"(20\d{2})\s*届", text)
    if explicit_yrs and cand_yr and cand_yr not in explicit_yrs:
        return {"status": "fail", "detail": f"限定其他届别（{','.join(explicit_yrs)}届，候选人为{cand_yr}届）"}
    if re.search(r"仅限\s*20\d{2}\s*届", text) and cand_yr and cand_yr not in text:
        return {"status": "fail", "detail": f"限定其他届别（原文：{text[:30]}）"}

    pass_hit = _contains_any(text, pass_patterns)
    if pass_hit:
        return {"status": "pass", "detail": f"命中届别/身份「{pass_hit}」"}
    return {"status": "missing", "detail": "未明确写明届别要求"}


def check_deadline(job: Dict[str, Any], today: Optional[date] = None) -> Dict[str, str]:
    today = today or date.today()
    raw = str(job.get("deadline") or "").strip()
    if not raw:
        return {"status": "missing", "detail": "未提取到截止日期"}
    dl = _parse_deadline(raw)
    if dl is None:
        return {"status": "ambiguous", "detail": f"截止时间格式待核实「{raw[:25]}」"}
    if dl < today:
        return {"status": "fail", "detail": f"已过期（{dl.isoformat()} < {today.isoformat()}）"}
    return {"status": "pass", "detail": f"有效期内（截止 {dl.isoformat()}）"}


def check_category(job: Dict[str, Any], profile: Dict[str, Any]) -> Tuple[Dict[str, str], bool]:
    unit = str(job.get("unit") or "")
    title = str(job.get("title") or "")
    body = str(job.get("text") or "")[:500]
    whitelist = _as_str_list(profile.get("veto_whitelist"))
    # 白名单仅匹配单位名称，防止劳务中介借用名企名豁免外包否决
    whitelisted = any(w in unit for w in whitelist)
    if whitelisted:
        return {"status": "pass", "detail": "命中例外白名单，豁免类别否决"}, True

    combined = f"{unit} {title} {body}"
    veto_cfg = profile.get("category_veto") if isinstance(profile.get("category_veto"), dict) else {}
    for cat_name, keywords in veto_cfg.items():
        for kw in _as_str_list(keywords):
            if _name_matches_safely(kw, combined):
                return {"status": "fail", "detail": f"命中一票否决类别({cat_name}):「{kw}」"}, False
    return {"status": "pass", "detail": "无一票否决类别"}, False


def decide_track(job: Dict[str, Any], profile: Dict[str, Any]) -> str:
    explicit = str(job.get("track") or "").strip()
    if explicit in ("strict", "inspect_never_drop", "general"):
        return explicit

    inspect_cfg = profile.get("inspect_never_drop") if isinstance(profile.get("inspect_never_drop"), dict) else {}
    if inspect_cfg.get("enabled"):
        priority_tier = str(job.get("priority_tier") or "")
        source_tiers = _as_str_list(inspect_cfg.get("source_tiers"))
        if priority_tier and priority_tier in source_tiers:
            return "inspect_never_drop"
        # 仅匹配单位名与岗位标题，避免聚合源名称误把整源送进亲检轨
        combined = f"{job.get('unit') or ''} {job.get('title') or ''}"
        for kw in _as_str_list(inspect_cfg.get("unit_keywords")):
            if kw in combined:
                return "inspect_never_drop"

    unit_type = str(job.get("unit_type") or job.get("unitType") or "").lower()
    if any(k in unit_type for k in ("公务", "选调", "事业", "国企", "央企", "机关", "strict")):
        return "strict"
    return "general"


def screen(job: Dict[str, Any], profile: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
    profile = profile if isinstance(profile, dict) else {}
    track = decide_track(job, profile)
    major_text = str(job.get("major_requirement") or job.get("majorRequirement") or "")
    m_status, m_detail = match_major(major_text, profile)
    edu_res = check_education(job, profile)
    cohort_res = check_cohort(job, profile)
    dl_res = check_deadline(job, today=today)
    cat_res, whitelisted = check_category(job, profile)
    phone = str(job.get("contact_phone") or extract_contact_phone(str(job.get("text") or "")))

    checks = {
        "major": {"status": m_status, "detail": m_detail},
        "degree": edu_res,
        "class_year": cohort_res,
        "deadline": dl_res,
        "category": cat_res,
    }
    reasons = [
        f"专业:{m_detail}",
        f"学历:{edu_res['detail']}",
        f"届别:{cohort_res['detail']}",
        f"截止:{dl_res['detail']}",
        f"类别:{cat_res['detail']}",
    ]

    # 重点赛道绝不静默淘汰
    if track == "inspect_never_drop":
        if dl_res["status"] == "fail":
            inspect_tag = "ℹ️ 截止日期已过（仍保留档案供查）"
        elif cat_res["status"] == "fail":
            inspect_tag = "ℹ️ 命中排除类别（仍送亲检）"
        elif m_status == "hit" and edu_res["status"] not in ("fail",) and cohort_res["status"] not in ("fail",):
            inspect_tag = "✅ 初判可报"
        elif m_status == "missing":
            inspect_tag = "🔍 专业要求缺失（仍送亲检）"
        elif m_status == "ambiguous":
            inspect_tag = "🔍 宽口径/含等相关，建议自检"
        else:
            blockers = []
            if m_status == "miss":
                blockers.append("专业不符")
            if edu_res["status"] == "fail":
                blockers.append("学历不符")
            if cohort_res["status"] == "fail":
                blockers.append("届别不符")
            reason_short = "/".join(blockers) or m_detail.split("（")[0][:16]
            inspect_tag = f"ℹ️ AI初判不符（{reason_short}，仍送亲检）"
        return {
            "result": "inspect",
            "verdict": "重点亲检",
            "inspect_tag": inspect_tag,
            "track": track,
            "whitelisted": whitelisted,
            "checks": checks,
            "reasons": reasons,
            "major_excerpt": major_text[:200],
            "contact_phone": phone,
        }

    # 严格或常规轨：先判明显否决
    hard_fails = [
        m_status == "miss",
        edu_res["status"] == "fail",
        cohort_res["status"] == "fail",
        dl_res["status"] == "fail",
        cat_res["status"] == "fail",
    ]
    if any(hard_fails):
        return {
            "result": "veto",
            "verdict": "不符合",
            "inspect_tag": "",
            "track": track,
            "whitelisted": whitelisted,
            "checks": checks,
            "reasons": reasons,
            "major_excerpt": major_text[:200],
            "contact_phone": phone,
        }

    # 待核实项（专业模糊/缺失，或学历/届别/截止在严格轨或空规则下待核实）
    if m_status == "ambiguous":
        return {
            "result": "unverified",
            "verdict": "可能符合",
            "inspect_tag": "",
            "track": track,
            "whitelisted": whitelisted,
            "checks": checks,
            "reasons": reasons,
            "major_excerpt": major_text[:200],
            "contact_phone": phone,
        }

    has_edu_or_cohort_rules = bool(profile.get("education") or profile.get("cohort"))
    need_verify = [
        m_status == "missing",
        edu_res["status"] == "ambiguous",
        not has_edu_or_cohort_rules,
    ]
    if track == "strict":
        need_verify.extend([
            edu_res["status"] in ("missing", "ambiguous"),
            cohort_res["status"] in ("missing", "ambiguous"),
            dl_res["status"] in ("missing", "ambiguous"),
        ])
    elif edu_res["status"] == "missing":
        need_verify.append(True)
    if any(need_verify):
        return {
            "result": "unverified",
            "verdict": "待核实",
            "inspect_tag": "",
            "track": track,
            "whitelisted": whitelisted,
            "checks": checks,
            "reasons": reasons,
            "major_excerpt": major_text[:200],
            "contact_phone": phone,
        }

    return {
        "result": "pass",
        "verdict": "明确符合",
        "inspect_tag": "",
        "track": track,
        "whitelisted": whitelisted,
        "checks": checks,
        "reasons": reasons,
        "major_excerpt": major_text[:200],
        "contact_phone": phone,
    }


def _extract_jobs_from_rows(rows: List[List[str]], default_unit: str, source_url: str) -> List[Dict[str, Any]]:
    if len(rows) < 2:
        return []
    # 在前 12 行中定位真正表头行（兼容含封面/说明行的表格，如第 6 行表头）
    header_idx = -1
    for ri, r in enumerate(rows[:12]):
        joined = " ".join(str(c) for c in r)
        if sum(1 for kw in ("岗位", "职位", "专业", "学历", "单位", "人数") if kw in joined) >= 2:
            header_idx = ri
            break
    if header_idx == -1:
        return []

    header = [str(c).strip() for c in rows[header_idx]]

    def find_col(*keywords: str) -> Optional[int]:
        for kw in keywords:
            for idx, col in enumerate(header):
                if kw == col:
                    return idx
        for kw in keywords:
            for idx, col in enumerate(header):
                if kw in col and not (kw == "专业" and "是否" in col):
                    return idx
        return None

    idx_unit = find_col("单位名称", "招聘单位", "单位", "公司", "部门", "机构")
    idx_title = find_col("岗位名称", "职位名称", "招聘岗位", "岗位", "职位")
    idx_major = find_col("专业要求", "专业条件", "专业")
    idx_edu = find_col("学历要求", "学历学位", "学历", "学位")
    idx_cohort = find_col("招聘对象", "届别", "对象", "备注")
    idx_dl = find_col("截止日期", "截止时间", "截止", "报名时间")
    idx_loc = find_col("工作地点", "工作地", "地点", "城市")
    idx_cnt = find_col("招聘人数", "拟招人数", "人数", "拟招")

    jobs: List[Dict[str, Any]] = []
    for row in rows[header_idx + 1 :]:
        if not any(str(c).strip() for c in row):
            continue

        def cell(idx: Optional[int]) -> str:
            if idx is None or idx >= len(row):
                return ""
            return str(row[idx]).strip()

        title = cell(idx_title)
        major = cell(idx_major)
        if not title and not major:
            continue
        jobs.append({
            "unit": cell(idx_unit) or default_unit,
            "title": title or "附件岗位",
            "major_requirement": major,
            "education_requirement": cell(idx_edu),
            "cohort_requirement": cell(idx_cohort),
            "deadline": cell(idx_dl),
            "location": cell(idx_loc),
            "headcount": cell(idx_cnt),
            "source_url": source_url,
        })
    return jobs


def jobs_from_extract(data: Dict[str, Any], default_unit: str = "附件提取单位", source_url: str = "") -> List[Dict[str, Any]]:
    """逐 Sheet / 逐表独立识别表头并映射为待预筛岗位列表（全列保留原文）。"""
    jobs: List[Dict[str, Any]] = []
    for sh in data.get("sheets") or []:
        jobs.extend(_extract_jobs_from_rows(sh.get("rows") or [], default_unit, source_url))
    for tbl in data.get("tables") or []:
        jobs.extend(_extract_jobs_from_rows(tbl.get("rows") or [], default_unit, source_url))
    return jobs


def self_test() -> int:
    # 使用虚拟测试画像（法学 0301），与任何真实个人无关
    fake_profile = {
        "major": {
            "exact_names": ["法学"],
            "codes": ["0301", "030101"],
            "broad_categories": ["法学门类", "法学类"],
            "ambiguous_terms": ["人文社科类"],
        },
        "education": {"pass_patterns": ["硕士", "本科及以上"], "fail_patterns": ["仅限博士"]},
        "cohort": {"pass_patterns": ["2027", "应届"], "fail_patterns": ["仅限往届"]},
        "category_veto": {"sales": ["销售代表"], "intern": ["实习生"]},
        "veto_whitelist": ["测试政策性机构"],
        "inspect_never_drop": {"enabled": True, "unit_keywords": ["研究院"], "source_tiers": ["top1"]},
    }
    today = date(2026, 11, 27)
    checks: List[Tuple[str, bool, str]] = []

    r1 = screen({
        "unit": "某国有企业", "title": "法务专员", "unit_type": "国企",
        "major_requirement": "030101 法学", "education_requirement": "硕士研究生",
        "cohort_requirement": "2027届应届生", "deadline": "2026-12-20",
    }, fake_profile, today=today)
    checks.append(("精确代码命中应 pass", r1["result"] == "pass", r1["verdict"]))

    r2 = screen({
        "unit": "某事业单位", "title": "财务岗", "unit_type": "事业单位",
        "major_requirement": "081201 计算机科学与技术", "education_requirement": "硕士",
        "cohort_requirement": "2027届", "deadline": "2026-12-20",
    }, fake_profile, today=today)
    checks.append(("代码词边界防误命中应 veto", r2["result"] == "veto", r2["reasons"][0]))

    r3 = screen({
        "unit": "未来科技创新研究院", "title": "算法岗",
        "major_requirement": "计算机科学与技术", "education_requirement": "硕士",
        "cohort_requirement": "2027届", "deadline": "2026-12-20",
    }, fake_profile, today=today)
    checks.append(("重点赛道绝不静默淘汰", r3["result"] == "inspect" and "初判不符" in r3["inspect_tag"], r3["inspect_tag"]))

    r4 = screen({
        "unit": "某公司", "title": "销售代表",
        "major_requirement": "不限专业", "education_requirement": "本科及以上",
        "cohort_requirement": "2027届", "deadline": "2026-12-20",
    }, fake_profile, today=today)
    checks.append(("类别一票否决应 veto", r4["result"] == "veto", r4["reasons"][4]))

    failed = 0
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}")
        failed += 0 if ok else 1
    print(f"pre_screen self-test: {len(checks) - failed}/{len(checks)} 通过")
    return 1 if failed else 0


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 确定性岗位资格预筛")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--profile", type=Path, default=None)
    parser.add_argument("--input", type=Path, default=None, help="单个岗位 JSON 文件")
    parser.add_argument("--attach", type=Path, default=None, help="直接拆解附件并批量预筛")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    data_dir = resolve_data_dir(args.data_dir) if args.data_dir else None
    profile = load_profile(args.profile, data_dir)

    if args.attach:
        extracted = attach_extract.extract(args.attach)
        jobs = jobs_from_extract(extracted)
        results = [{**j, "screen": screen(j, profile)} for j in jobs]
        print(json.dumps({"count": len(results), "items": results}, ensure_ascii=False, indent=2))
        return 0

    if args.input:
        job = json.loads(args.input.read_text(encoding="utf-8"))
        print(json.dumps(screen(job, profile), ensure_ascii=False, indent=2))
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
