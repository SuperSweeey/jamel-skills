#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
init_workspace.py — 初始化 Job Radar 独立用户数据目录、配置、初始信息源包与 SQLite 数据中枢。

支持两种方式：
  1. --from-json <answers.json>（推荐：Agent 对话收集完用户偏好后一键落盘）
  2. --defaults（快速生成默认模板用于试跑或演示）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
import privacy_guard
from common import (
    ASSETS_DIR,
    STARTER_PACKS_DIR,
    TEMPLATES_DIR,
    configure_utf8_stdio,
    connect_db,
    load_yaml,
    make_key,
    now_iso,
    resolve_data_dir,
    save_yaml,
    sync_sources_yaml_to_db,
)


_NATIVE_SPACE_HOSTS = {
    "dots", "muse", "manus", "openclaw", "claude-cowork",
    "qwenpaw", "coze", "lingguang", "dots-xhs", "xiaodou", "xiaoyuan",
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_starter_pack(pack_name: str) -> List[Dict[str, Any]]:
    if pack_name == "blank":
        p = STARTER_PACKS_DIR / "pack_blank.yaml"
    else:
        p = STARTER_PACKS_DIR / "pack_aggregators.yaml"
    if not p.is_file():
        return []
    data = load_yaml(p)
    return list(data.get("sources") or [])


def _write_launchers(data_dir: Path) -> Dict[str, str]:
    import shlex
    hub_web_py = (ASSETS_DIR.parent / "scripts" / "hub_web.py").resolve()
    bat_script_esc = str(hub_web_py).replace("%", "%%")
    bat_path = data_dir / "打开岗位中枢.bat"
    bat_text = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "title Job Radar - 岗位数据中枢\r\n"
        f'set "SCRIPT={bat_script_esc}"\r\n'
        'set "DATA_DIR=%~dp0"\r\n'
        'if "%DATA_DIR:~-1%"=="\\" set "DATA_DIR=%DATA_DIR:~0,-1%"\r\n'
        "echo 正在启动 Job Radar 本地全交互可视化空间 (http://127.0.0.1:8765/) ...\r\n"
        "echo 提示：关闭本窗口将停止实时同步服务。\r\n"
        'python "%SCRIPT%" --data-dir "%DATA_DIR%" --port 8765 --open\r\n'
        "if errorlevel 1 (\r\n"
        "  echo 若端口已被占用，正在直接打开浏览器...\r\n"
        '  start "" "http://127.0.0.1:8765/"\r\n'
        ")\r\n"
        "pause\r\n"
    )
    with bat_path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(bat_text)

    cmd_path = data_dir / "open-job-radar.command"
    sh_script = shlex.quote(str(hub_web_py))
    cmd_text = (
        "#!/usr/bin/env bash\n"
        'DATA_DIR="$(cd "$(dirname "$0")" && pwd)"\n'
        f"SCRIPT={sh_script}\n"
        'echo "正在启动 Job Radar 本地全交互可视化空间 (http://127.0.0.1:8765/) ..."\n'
        'python3 "$SCRIPT" --data-dir "$DATA_DIR" --port 8765 --open || python "$SCRIPT" --data-dir "$DATA_DIR" --port 8765 --open\n'
    )
    with cmd_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(cmd_text)
    try:
        cmd_path.chmod(0o755)
    except Exception:
        pass
    return {"windows_launcher": str(bat_path), "unix_launcher": str(cmd_path)}


def _adjust_defaults_for_candidate(profile: Dict[str, Any], answers: Dict[str, Any]) -> None:
    cand = profile.get("candidate") or {}
    edu_lvl = str(cand.get("education_level") or "")
    grad_yr = cand.get("graduation_year")
    edu_ov = answers.get("education") if isinstance(answers.get("education"), dict) else {}
    coh_ov = answers.get("cohort") if isinstance(answers.get("cohort"), dict) else {}

    edu_cfg = profile.setdefault("education", {})
    if "博士" in edu_lvl and "fail_patterns" not in edu_ov:
        edu_cfg["fail_patterns"] = []
        pass_p = list(edu_cfg.get("pass_patterns") or [])
        for tok in ("博士研究生", "博士及以上", "博士学位", "博士"):
            if tok not in pass_p:
                pass_p.append(tok)
        edu_cfg["pass_patterns"] = pass_p

    if grad_yr and "pass_patterns" not in coh_ov:
        yr_s = str(grad_yr).strip()
        if yr_s.isdigit() and len(yr_s) == 4:
            coh_cfg = profile.setdefault("cohort", {})
            coh_cfg["pass_patterns"] = [yr_s, "应届", "择业期"]


def _validate_answers(answers: Any) -> str:
    if not isinstance(answers, dict):
        raise ValueError("answers 配置必须是 JSON 对象")
    pack = str(answers.get("starter_pack") or "aggregators").lower().strip()
    if pack not in ("aggregators", "blank"):
        raise ValueError(f"非法 starter_pack: {pack!r}（仅支持 'aggregators' 或 'blank'）")
    for list_key in ("veto_whitelist", "applied_units", "recommended_tracks", "selected_recommended_keys", "disabled_pack_sources", "custom_sources"):
        if list_key in answers and answers[list_key] is not None and not isinstance(answers[list_key], list):
            raise ValueError(f"字段 {list_key} 必须是数组 (list)")
    for au in answers.get("applied_units") or []:
        if isinstance(au, dict) and "aliases" in au and au["aliases"] is not None and not isinstance(au["aliases"], list):
            raise ValueError("applied_units[].aliases 必须是数组 (list)")
    import re
    sched = answers.get("schedule")
    if isinstance(sched, dict):
        mode = str(sched.get("mode") or "daily")
        if mode not in ("daily", "every_n_days", "weekdays", "manual"):
            raise ValueError(f"非法 schedule.mode: {mode!r}")
        if "times" in sched and sched["times"] is not None:
            if not isinstance(sched["times"], list):
                raise ValueError("schedule.times 必须是数组")
            for tm in sched["times"]:
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(tm).strip()):
                    raise ValueError(f"非法 schedule.times 时间格式: {tm!r}（需 HH:MM，范围 00:00-23:59）")
    import urllib.parse
    for cs in answers.get("custom_sources") or []:
        if not isinstance(cs, dict):
            raise ValueError("custom_sources[] 元素必须是对象")
        nm = str(cs.get("name") or "").strip()
        u = str(cs.get("entry_url") or "").strip()
        q = str(cs.get("search_query") or "").strip()
        if not nm:
            raise ValueError("custom_sources[].name 不能为空")
        if not u and not q:
            raise ValueError(f"信息源「{nm}」必须提供 entry_url 或 search_query")
        if u:
            sc = (urllib.parse.urlparse(u).scheme or "").lower()
            if sc not in ("http", "https"):
                raise ValueError(f"信息源「{nm}」URL 协议非法: {sc or '空'}（仅支持 http/https）")
        tier = str(cs.get("priority_tier") or "top1")
        if tier not in ("top1", "top2", "top3"):
            raise ValueError(f"信息源「{nm}」priority_tier 非法: {tier!r}")
        from common import load_schema_registry
        reg_enums = load_schema_registry().get("enums") or {}
        if cs.get("platform") is not None and str(cs.get("platform")) not in (reg_enums.get("sources.platform") or []):
            raise ValueError(f"信息源「{nm}」platform 枚举非法: {cs.get('platform')!r}")
        if cs.get("source_type") is not None and str(cs.get("source_type")) not in (reg_enums.get("sources.source_type") or []):
            raise ValueError(f"信息源「{nm}」source_type 枚举非法: {cs.get('source_type')!r}")
    return pack


def init_workspace(data_dir: Path, answers: Dict[str, Any], *, force: bool = False) -> Dict[str, Any]:
    import urllib.parse
    pack_choice = _validate_answers(answers)

    if (data_dir / "config" / "profile.yaml").is_file() and not force:
        raise FileExistsError(
            f"工作区 {data_dir} 已初始化（存在 config/profile.yaml）。为保护已有信息源与已投记录，请传 --force 覆盖或直接使用 hub_cli.py 管理。"
        )

    # 1. 构建并先对全部配置执行 L3 隐私防呆校验（在创建任何目录或落盘之前！）
    profile = load_yaml(TEMPLATES_DIR / "profile.template.yaml")
    for key in ("candidate", "major", "education", "cohort", "preferences", "category_veto", "inspect_never_drop"):
        if key in answers and isinstance(answers[key], dict):
            profile[key] = _deep_merge(profile.get(key) or {}, answers[key])
    _adjust_defaults_for_candidate(profile, answers)
    if "veto_whitelist" in answers and isinstance(answers["veto_whitelist"], list):
        profile["veto_whitelist"] = list(answers["veto_whitelist"])
    if "applied_units" in answers and isinstance(answers["applied_units"], list):
        merged_au: Dict[str, Dict[str, Any]] = {}
        for au in answers["applied_units"]:
            if not isinstance(au, dict) or not au.get("name"):
                continue
            nm = str(au["name"]).strip()
            if not nm:
                continue
            aliases = [str(a).strip() for a in (au.get("aliases") or []) if str(a).strip()]
            note = str(au.get("note") or "").strip()
            if nm not in merged_au:
                merged_au[nm] = {"name": nm, "aliases": list(dict.fromkeys(aliases)), "note": note}
            else:
                merged_au[nm]["aliases"] = list(dict.fromkeys(merged_au[nm]["aliases"] + aliases))
                if note and note not in merged_au[nm]["note"]:
                    merged_au[nm]["note"] = f"{merged_au[nm]['note']}；{note}".strip("；")
        profile["applied_units"] = list(merged_au.values())

    weapons = load_yaml(TEMPLATES_DIR / "weapons.template.yaml")
    if isinstance(answers.get("weapons"), dict):
        weapons["tiers"] = _deep_merge(weapons.get("tiers") or {}, answers["weapons"])

    schedule = load_yaml(TEMPLATES_DIR / "schedule.template.yaml")
    if isinstance(answers.get("schedule"), dict):
        schedule = _deep_merge(schedule, answers["schedule"])
    if isinstance(answers.get("visual_space"), dict):
        schedule["visual_space"] = _deep_merge(schedule.get("visual_space") or {}, answers["visual_space"])
    vs_cfg = schedule.get("visual_space") if isinstance(schedule.get("visual_space"), dict) else {}
    host_agent = str(answers.get("host_agent") or vs_cfg.get("host_agent") or "auto").strip().lower() or "auto"
    vs_cfg["host_agent"] = host_agent
    if host_agent in _NATIVE_SPACE_HOSTS:
        if str(vs_cfg.get("mode") or "auto").strip().lower() == "auto":
            vs_cfg["mode"] = "agent_space"
        if str(schedule.get("runner_type") or "manual").strip().lower() == "manual":
            schedule["runner_type"] = "agent_native"
    schedule["visual_space"] = vs_cfg

    resume_profile = load_yaml(TEMPLATES_DIR / "resume-profile.template.yaml")
    if isinstance(answers.get("resume_profile"), dict):
        resume_profile = _deep_merge(resume_profile, answers["resume_profile"])

    hits = privacy_guard.scan_structure_for_l3(
        {
            "profile": profile,
            "weapons": weapons,
            "schedule": schedule,
            "resume_profile": resume_profile,
            "custom_sources": answers.get("custom_sources") or [],
        }
    )
    if hits:
        raise ValueError(f"检测到 L3 极密隐私信息（如身份证/手机号/邮箱/密钥），已拒绝写入配置：{hits}")

    for sub in ("config", "data", "data/attachments", "co-manage", "apply-kit", "apply-kit/drafts", "reports", "reports/shifts", "reports/queues"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)

    gitignore_path = data_dir / ".gitignore"
    if not gitignore_path.is_file():
        gitignore_path.write_text(
            "private-local/\n"
            "data/\n"
            "co-manage/\n"
            "reports/\n"
            "config/profile.yaml\n"
            "apply-kit/\n"
            "apply-kit/resume_profile.yaml\n"
            "apply-kit/drafts/\n"
            "USER_SYNC.md\n"
            ".env\n"
            "*.db\n"
            "*.enc\n"
            "*.age\n"
            "*.pem\n",
            encoding="utf-8",
        )

    save_yaml(
        data_dir / "config" / "profile.yaml",
        profile,
        header_comment="# Job Radar 个人求职画像与预筛规则（已过 L3 隐私安全检查）",
    )
    save_yaml(
        data_dir / "config" / "weapons.yaml",
        weapons,
        header_comment="# Job Radar 四阶武器库配置",
    )
    save_yaml(
        data_dir / "config" / "schedule.yaml",
        schedule,
        header_comment="# Job Radar 每日自动侦测调度与可视化空间配置",
    )
    resume_profile_path = data_dir / "apply-kit" / "resume_profile.yaml"
    if not resume_profile_path.is_file() or force or isinstance(answers.get("resume_profile"), dict):
        save_yaml(
            resume_profile_path,
            resume_profile,
            header_comment="# Job Radar 脱敏简历与网申素材库（L2 专用，已过 L3 隐私安全检查）",
        )

    # 4. 合并 starter pack + 推荐赛道官网 + custom_sources（按 source_key 去重） -> sources.yaml
    import urllib.parse
    pack_sources = load_starter_pack(pack_choice)
    disabled_keys = set(answers.get("disabled_pack_sources") or [])
    for s in pack_sources:
        if s.get("source_key") in disabled_keys:
            s["active"] = False

    rec_sources: List[Dict[str, Any]] = []
    rec_tracks = [str(t).strip() for t in (answers.get("recommended_tracks") or []) if str(t).strip()]
    if rec_tracks:
        import hub_cli
        target_cities = list((profile.get("preferences") or {}).get("target_cities") or [])
        rec_res = hub_cli.recommend_sources(rec_tracks, target_cities)
        has_explicit_sel = "selected_recommended_keys" in answers and answers["selected_recommended_keys"] is not None
        selected_keys = set(answers.get("selected_recommended_keys") or [])
        for site in rec_res.get("recommended_sites") or []:
            if has_explicit_sel and selected_keys and site.get("source_key") not in selected_keys:
                continue
            item = dict(site)
            item.setdefault("active", True)
            rec_sources.append(item)

    custom_sources: List[Dict[str, Any]] = []
    for cs in answers.get("custom_sources") or []:
        if not isinstance(cs, dict) or not cs.get("name"):
            continue
        url = str(cs.get("entry_url") or "")
        q = str(cs.get("search_query") or "")
        url_path = urllib.parse.urlparse(url).path.lower()
        default_plat = "rss" if url_path.endswith((".xml", ".rss", ".atom")) else "website"
        custom_sources.append({
            "source_key": cs.get("source_key") or make_key("src", str(cs["name"]), url or q),
            "name": str(cs["name"]),
            "platform": str(cs.get("platform") or default_plat),
            "source_type": str(cs.get("source_type") or ("search_keyword" if q else "official_site")),
            "priority_tier": str(cs.get("priority_tier") or "top1"),
            "entry_url": url,
            "search_query": q,
            "preferred_weapons": cs.get("preferred_weapons") or ["T1", "T3"],
            "active": bool(cs.get("active", True)),
            "note": str(cs.get("note") or "用户自定义信息源"),
        })

    all_sources: List[Dict[str, Any]] = []
    seen_skeys = set()
    for s in pack_sources + rec_sources + custom_sources:
        sk = str(s.get("source_key") or make_key("src", str(s.get("name") or ""), str(s.get("entry_url") or "")))
        if sk in seen_skeys:
            continue
        seen_skeys.add(sk)
        all_sources.append(s)
    save_yaml(
        data_dir / "config" / "sources.yaml",
        {"sources": all_sources},
        header_comment="# Job Radar 信息源总表（与 data/job_hub.db 双向同步）",
    )

    # 5. 初始化 SQLite 8 表数据中枢并写入初始源 + 已报名单位
    conn = connect_db(data_dir)
    try:
        synced_sources = sync_sources_yaml_to_db(conn, all_sources)
        ts = now_iso()
        applied_keys = set()
        for au in profile.get("applied_units") or []:
            if not isinstance(au, dict) or not au.get("name"):
                continue
            uname = str(au["name"]).strip()
            if not uname:
                continue
            ukey = make_key("unit", uname)
            aliases = list(au.get("aliases") or [])
            note = str(au.get("note") or "")
            conn.execute(
                """
                INSERT INTO applied_units (unit_key, unit_name, aliases_json, applied_at, latest_progress, note, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(unit_name) DO UPDATE SET
                    aliases_json=CASE WHEN excluded.aliases_json != '[]' THEN excluded.aliases_json ELSE applied_units.aliases_json END,
                    note=CASE WHEN excluded.note != '' THEN excluded.note ELSE applied_units.note END,
                    updated_at=excluded.updated_at
                """,
                (ukey, uname, json.dumps(aliases, ensure_ascii=False), ts[:10], "已登记", note, ts),
            )
            applied_keys.add(ukey)
        applied_count = len(applied_keys)
        conn.commit()
    finally:
        conn.close()

    # 6. 生成初始 USER_SYNC.md、双平台零代码一键启动器与全交互静态 dashboard.html
    user_sync_p = data_dir / "USER_SYNC.md"
    try:
        import co_manage
        conn = connect_db(data_dir)
        try:
            user_sync_p = co_manage.render_user_sync_md(conn, data_dir)
        finally:
            conn.close()
    except Exception:
        pass

    vs_mode = str((schedule.get("visual_space") or {}).get("mode") or "auto").strip().lower()
    if vs_mode == "agent_space":
        launchers = {"windows_launcher": "", "unix_launcher": ""}
        dashboard_path_str = ""
    else:
        launchers = _write_launchers(data_dir)
        dashboard_path = data_dir / "reports" / "dashboard.html"
        dashboard_path_str = str(dashboard_path)
        try:
            import render_report  # type: ignore
            render_report.render_dashboard_only(data_dir)
        except Exception:
            pass

    return {
        "ok": True,
        "data_dir": str(data_dir),
        "starter_pack": pack_choice,
        "sources_count": synced_sources,
        "applied_units_count": applied_count,
        "user_sync_path": str(user_sync_p),
        "resume_profile_path": str(resume_profile_path),
        "launcher_path": launchers["windows_launcher"],
        "unix_launcher_path": launchers["unix_launcher"],
        "dashboard_path": dashboard_path_str,
    }


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="初始化 Job Radar 用户工作区与 SQLite 数据中枢")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--from-json", type=Path, default=None)
    parser.add_argument("--host", default="", help="显式指定宿主 Personal Agent（如 dots/muse/openclaw/manus/claude-cowork/qwenpaw/coze/desktop）")
    parser.add_argument("--defaults", action="store_true", help="使用默认通用聚合包快速初始化")
    parser.add_argument("--force", action="store_true", help="允许覆盖已存在的初始化配置")
    args = parser.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    answers: Dict[str, Any] = {}
    if args.from_json:
        try:
            raw_text = args.from_json.read_text(encoding="utf-8-sig")
            answers = json.loads(raw_text)
        except Exception as exc:
            print(json.dumps({"ok": False, "error": f"读取 answers.json 失败: {exc}"}, ensure_ascii=False, indent=2))
            return 2
        if not isinstance(answers, dict):
            print(json.dumps({"ok": False, "error": "answers.json 根节点必须是 JSON 对象"}, ensure_ascii=False, indent=2))
            return 2
        if answers.get("data_dir") and not args.data_dir:
            data_dir = resolve_data_dir(answers["data_dir"])
    elif not args.defaults:
        parser.print_help()
        return 2
    if args.host:
        answers["host_agent"] = args.host.strip().lower()

    try:
        res = init_workspace(data_dir, answers, force=args.force)
    except (ValueError, FileExistsError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
