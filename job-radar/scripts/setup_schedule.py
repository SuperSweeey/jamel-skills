#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
setup_schedule.py — 跨 OS 每日自动爬取调度器生成器（Windows / macOS / Linux / Agent Prompt）。
"""
from __future__ import annotations

import argparse
import json
import platform
import plistlib
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SKILL_DIR, TEMPLATES_DIR, configure_utf8_stdio, load_yaml, resolve_data_dir

_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _build_runner_command(data_dir: Path, shift: str, *, posix_placeholder: bool = False) -> str:
    if posix_placeholder:
        py = "python3"
        sk = "<SKILL_DIR>"
        dd = "<DATA_DIR>"
        probe = f'"{py}" "{sk}/scripts/probe_runner.py" --data-dir "{dd}" --shift {shift}'
        verify = f'"{py}" "{sk}/scripts/verify_shift.py" --data-dir "{dd}" --shift {shift}'
        render = f'"{py}" "{sk}/scripts/render_report.py" --data-dir "{dd}" --shift {shift}'
    else:
        py = shlex.quote(sys.executable)
        sk_p = shlex.quote(str(SKILL_DIR / "scripts"))
        dd_p = shlex.quote(str(data_dir))
        probe = f"{py} {shlex.quote(str(SKILL_DIR / 'scripts' / 'probe_runner.py'))} --data-dir {dd_p} --shift {shift}"
        verify = f"{py} {shlex.quote(str(SKILL_DIR / 'scripts' / 'verify_shift.py'))} --data-dir {dd_p} --shift {shift}"
        render = f"{py} {shlex.quote(str(SKILL_DIR / 'scripts' / 'render_report.py'))} --data-dir {dd_p} --shift {shift}"
    # 保留 verify_shift 非 0 退出码，避免 render_report 覆盖失败信号
    return f"{probe}; PRC=$?; {verify}; VRC=$?; {render}; if [ $PRC -ne 0 ]; then exit $PRC; fi; exit $VRC"


def generate_plan(data_dir: Path, os_override: str = "") -> Dict[str, Any]:
    sched = load_yaml(data_dir / "config" / "schedule.yaml")
    mode = str(sched.get("mode") or "daily")
    if mode not in ("daily", "every_n_days", "weekdays", "manual"):
        raise ValueError(f"非法 schedule.mode: {mode!r}")
    raw_iv = sched.get("interval_days")
    interval_days = 1 if raw_iv is None else int(raw_iv)
    if interval_days < 1 or interval_days > 31:
        raise ValueError(f"非法 interval_days: {interval_days}（需在 1..31 之间）")

    raw_times = sched.get("times")
    if mode == "manual":
        times: List[str] = []
    elif raw_times is None:
        times = ["10:00", "16:30"]
    else:
        times = [str(t).strip() for t in raw_times]

    for hhmm in times:
        if not _HHMM_RE.match(hhmm):
            raise ValueError(f"非法时间格式: {hhmm!r}（需 HH:MM，范围 00:00-23:59）")

    sys_name = os_override or platform.system()
    host_is_win = platform.system().lower().startswith("win")
    target_is_win = sys_name.lower().startswith("win")
    is_cross_os = bool(os_override) and (target_is_win != host_is_win)

    tasks: List[Dict[str, Any]] = []
    for idx, hhmm in enumerate(times, 1):
        hh, mm = hhmm.split(":")
        shift = f"auto{idx}"
        task_name = f"JobRadar_{shift}"

        if target_is_win:
            bat_path_str = f"<DATA_DIR>\\config\\run_{shift}.bat" if is_cross_os else str(data_dir / "config" / f"run_{shift}.bat")
            py = "python" if is_cross_os else sys.executable
            sk = "<SKILL_DIR>" if is_cross_os else str(SKILL_DIR)
            dd = "<DATA_DIR>" if is_cross_os else str(data_dir)
            py_esc = py.replace("%", "%%")
            sk_esc = sk.replace("%", "%%")
            dd_esc = dd.replace("%", "%%")
            bat_body = (
                "@echo off\r\nchcp 65001 >nul\r\n"
                f'"{py_esc}" "{sk_esc}\\scripts\\probe_runner.py" --data-dir "{dd_esc}" --shift {shift}\r\n'
                "set PRC=%ERRORLEVEL%\r\n"
                f'"{py_esc}" "{sk_esc}\\scripts\\verify_shift.py" --data-dir "{dd_esc}" --shift {shift}\r\n'
                "set VRC=%ERRORLEVEL%\r\n"
                f'"{py_esc}" "{sk_esc}\\scripts\\render_report.py" --data-dir "{dd_esc}" --shift {shift}\r\n'
                "if not %PRC%==0 exit /b %PRC%\r\n"
                "exit /b %VRC%\r\n"
            )
            sc_type = "WEEKLY" if mode == "weekdays" else "DAILY"
            argv = ["schtasks", "/Create", "/F", "/TN", task_name, "/TR", f'"{bat_path_str}"', "/SC", sc_type]
            if mode == "weekdays":
                argv.extend(["/D", "MON,TUE,WED,THU,FRI"])
            elif mode == "every_n_days":
                argv.extend(["/MO", str(interval_days)])
            argv.extend(["/ST", f"{hh}:{mm}"])
            tasks.append({
                "shift": shift,
                "time": hhmm,
                "wrapper_path": bat_path_str,
                "wrapper_content": bat_body,
                "install_argv": argv,
                "install_cmd": subprocess.list2cmdline(argv),
            })
        elif sys_name.lower() == "darwin":
            plist_path = (
                f"~/Library/LaunchAgents/com.jobradar.{shift}.plist"
                if is_cross_os
                else str(Path.home() / "Library" / "LaunchAgents" / f"com.jobradar.{shift}.plist")
            )
            runner_cmd = _build_runner_command(data_dir, shift, posix_placeholder=is_cross_os)
            plist_obj = {
                "Label": f"com.jobradar.{shift}",
                "ProgramArguments": ["/bin/sh", "-c", runner_cmd],
                "StartCalendarInterval": {"Hour": int(hh), "Minute": int(mm)},
            }
            plist_xml = plistlib.dumps(plist_obj, fmt=plistlib.FMT_XML).decode("utf-8")
            tasks.append({
                "shift": shift,
                "time": hhmm,
                "wrapper_path": plist_path,
                "wrapper_content": plist_xml,
                "install_cmd": f'launchctl load -w "{plist_path}"',
            })
        else:
            dow = "1-5" if mode == "weekdays" else "*"
            dom = f"*/{interval_days}" if mode == "every_n_days" and interval_days > 1 else "*"
            runner_cmd = _build_runner_command(data_dir, shift, posix_placeholder=is_cross_os).replace("%", "\\%")
            cron_line = f"{int(mm)} {int(hh)} {dom} * {dow} {runner_cmd} # job-radar-{shift}"
            tasks.append({"shift": shift, "time": hhmm, "cron_line": cron_line})

    return {
        "os": sys_name,
        "cross_os_preview": is_cross_os,
        "mode": mode,
        "interval_days": interval_days,
        "times": times,
        "tasks": tasks,
    }


def apply_plan(plan: Dict[str, Any]) -> Dict[str, Any]:
    if plan.get("cross_os_preview"):
        raise ValueError("跨操作系统预览方案不可直接写入当前宿主机，请移除 --os 参数后执行 --apply")
    if plan["mode"] == "manual":
        return {"ok": True, "message": "当前调度模式为 manual，未写入任何后台定时任务。"}
    applied: List[str] = []
    if plan["os"].lower().startswith("win"):
        for t in plan["tasks"]:
            p = Path(t["wrapper_path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("w", encoding="utf-8", newline="") as fh:
                fh.write(t["wrapper_content"])
            subprocess.run(t["install_argv"], check=True)
            applied.append(t["install_cmd"])
    elif plan["os"].lower() == "darwin":
        for t in plan["tasks"]:
            p = Path(t["wrapper_path"]).expanduser()
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(t["wrapper_content"])
            subprocess.run(["launchctl", "load", "-w", str(p)], check=True)
            applied.append(str(p))
    else:
        cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        if cur.returncode != 0 and "no crontab" not in (cur.stderr or "").lower():
            raise RuntimeError(f"读取现有 crontab 失败: {(cur.stderr or '').strip()}")
        marker_re = re.compile(r"# job-radar-auto\d+$")
        existing = [ln for ln in (cur.stdout or "").splitlines() if not marker_re.search(ln.strip())]
        existing.extend(t["cron_line"] for t in plan["tasks"])
        proc = subprocess.run(["crontab", "-"], input="\n".join(existing) + "\n", text=True, check=True)
        applied.append(f"crontab updated (rc={proc.returncode})")
    return {"ok": True, "applied": applied}


_HOST_PROMPT_ADDENDA: Dict[str, str] = {
    "dots": (
        "\n\n---\n### OpenAI Dots 原生适配指令\n"
        "- 以**只读后台 Routine** 执行巡检，结果直接刷新私有 **ChatGPT Space** 协作页「岗位数据中枢」（支持 `@dot` 召唤）；\n"
        "- 无新增「明确符合 / 重点亲检」且无 72 小时临期/阻塞告警时保持静默不发推送；\n"
        "- 网申遇登录/验证码/L3 字段时立即暂停提示 **`Take over`**，完成后 **`Return control`**，提交前必经 **Auto-Review** 与人工终审。\n"
    ),
    "muse": (
        "\n\n---\n### Meta Muse 原生适配指令（Mode M / Mode P）\n"
        "- 直接刷新私有 Muse Space「岗位数据中枢」（slug: `job-radar-hub`），严禁开启公开分享链接，不交付本地 `dashboard.html` 或 `.bat`；\n"
        "- 使用原生 Cron / `/loop` 静默巡检；有新增符合/重点亲检/临期提醒才主动发送摘要；\n"
        "- 网申登录托管于 **Secure Credentials Store**，遇验证码/L3 字段请用户 **`Take control of the browser`**，提交前保持 **`Always Ask`** 人工终审。\n"
    ),
    "openclaw": (
        "\n\n---\n### OpenClaw 原生适配指令\n"
        "- 精确班次建议挂载 **Gateway Cron**；若放入 **`HEARTBEAT.md`** 周期检查且本轮无新增符合/重点亲检/临期告警，**严格只回复 `HEARTBEAT_OK`（或 `NO_REPLY`）**防打扰；\n"
        "- 看板优先用原生 **`canvas`** 工具渲染交互视图，并同步本地 SQLite `job_hub.db` 与 `USER_SYNC.md`；\n"
        "- 调用类型化 **`browser`** 工具须遵守 `openclaw.json` 的 `tools.allow` / `tools.deny` 配置。\n"
    ),
    "manus": (
        "\n\n---\n### Manus 原生适配指令\n"
        "- 使用 **Scheduled Tasks 2.0** 在**同一任务线程续跑**以保留 `seen_urls`、人工锁定备注与已报单位历史上下文；\n"
        "- 直接更新私有 **Manus Cloud Web App**「岗位数据中枢」；\n"
        "- 优先使用隔离 **Cloud Browser**，强登录站可提示切换 **Manus Browser Operator** 扩展接管；最终提交前强制人工终审。\n"
    ),
    "claude-cowork": (
        "\n\n---\n### Claude Cowork / Code 原生适配指令\n"
        "- 通过 **Scheduled Tasks** 执行周期巡检（仅云端 Connector 可关机运行；读写本地 `DATA_DIR` 需保持桌面端在线）；\n"
        "- 同步结果至 Interactive Artifact 或已授权 Connectors（Notion / Google Drive / Slack，严守本人 OAuth 边界）；\n"
        "- 敏感写入与表单提交严格遵守 OS 级权限确认门禁与人工终审。\n"
    ),
    "qwenpaw": (
        "\n\n---\n### 阿里千问 QwenPaw / QwenWork 原生适配指令\n"
        "- 通过原生 Cron Skill（`qwenpaw cron create`）按班次调度，严守 **Sandbox / Tool Guard** 隔离边界；\n"
        "- 刷新工作空间与隔离 SQLite；经钉钉/飞书/QQ 推送时仅发新增符合/重点亲检/临期精炼卡片，无新增静默；\n"
        "- 浏览器自动化遇验证码立即标记 `blocked_captcha`，提交前强制人工终审。\n"
    ),
    "coze": (
        "\n\n---\n### 字节扣子空间 (Coze Space) / 豆包工作适配指令\n"
        "- 使用空间内数据表与私有网页更新「岗位数据中枢」，由原生定时触发器驱动模型自主规划；\n"
        "- 遇阻塞链接诚实列为待人工复核并支持贴文补录；仅高匹配或临期变化触发消息提醒，提交前强制人工终审。\n"
    ),
}


def render_agent_prompt(data_dir: Path, shift: str = "am", host: str = "generic") -> str:
    tpl = (TEMPLATES_DIR / "shift-prompt.template.md").read_text(encoding="utf-8")
    body = (
        tpl.replace("{{DATA_DIR}}", str(data_dir))
        .replace("{{SKILL_DIR}}", str(SKILL_DIR))
        .replace("{{SHIFT}}", shift)
    )
    hk = str(host or "generic").strip().lower()
    if hk in _HOST_PROMPT_ADDENDA:
        body = body.rstrip() + _HOST_PROMPT_ADDENDA[hk]
    return body


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 跨 OS 每日定时调度生成")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--os", default="", help="预览指定操作系统方案：Windows / Darwin / Linux")
    parser.add_argument("--dry-run", action="store_true", help="只预览不写入系统定时")
    parser.add_argument("--apply", action="store_true", help="正式写入系统定时任务")
    parser.add_argument("--print-agent-prompt", action="store_true")
    parser.add_argument(
        "--host",
        default="generic",
        choices=["generic", "dots", "muse", "openclaw", "manus", "claude-cowork", "qwenpaw", "coze"],
        help="输出指定 Personal Agent 平台专属定时指令",
    )
    parser.add_argument("--shift", default="am")
    args = parser.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    if args.print_agent_prompt:
        print(render_agent_prompt(data_dir, args.shift, host=args.host))
        return 0

    try:
        plan = generate_plan(data_dir, os_override=args.os)
        if args.apply:
            res = apply_plan(plan)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
