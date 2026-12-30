#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ui_builder.py — Job Radar 统一全交互 6 标签前端构建器（Apple HIG 极简 Bento 风格）。

同时驱动：
  1. `hub_web.py` 本地实时服务（mode="live"，直连 127.0.0.1 SQLite + USER_SYNC.md）
  2. `render_report.py` 静态归档文件 `reports/dashboard.html`（mode="static"，
     零外部 CDN、全按钮可点击；打开时自动轻探本机服务并支持直连升级，
     未启动服务时支持 Chrome/Edge 目录直写绑定 `showDirectoryPicker`、
     一键导出 `inbox.json` 与复制同步摘要）
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Dict, List, Optional


def _safe_json_for_script(obj: Any) -> str:
    return (
        json.dumps(obj, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def build_funnel_svg(daily_rows: List[Dict[str, Any]]) -> str:
    """生成 Apple Health 风格的左右双坐标轴采集与筛选漏斗 SVG。"""
    if not daily_rows:
        return '<div class="empty-state">暂无历史采集记录，完成首次巡检后将自动生成趋势图。</div>'
    rows = sorted(daily_rows, key=lambda r: str(r.get("date") or ""))[-14:]
    w, h = 680, 272
    pad_l, pad_r, pad_t, pad_b = 58, 54, 48, 36
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    n = len(rows)
    step_x = plot_w / max(n, 1)

    max_raw = max([max(max(0, int(r.get("raw_postings") or 0)), max(0, int(r.get("announcements") or 0)), 1) for r in rows] + [1])
    if max_raw <= 8:
        raw_tick_top = max(((max_raw + 3) // 4) * 4, 4)
    elif max_raw <= 40:
        raw_tick_top = max(((max_raw + 7) // 8) * 8, 8)
    else:
        raw_tick_top = max(((max_raw + 79) // 80) * 80, 80)

    def _conv(r: Dict[str, Any]) -> int:
        if r.get("eligible") is not None:
            return max(0, int(r["eligible"]))
        return max(0, int(r.get("matched") or 0)) + max(0, int(r.get("inspect") or 0))

    max_conv = max([_conv(r) for r in rows] + [1])
    conv_tick_top = max(((max_conv + 3) // 4) * 4, 4)

    grid_lines: List[str] = [
        '<text x="8" y="20" text-anchor="start" font-size="10.5" font-weight="500" fill="#86868b">核查 / 公告</text>',
        f'<text x="{w - 8}" y="20" text-anchor="end" font-size="10.5" font-weight="500" fill="#248a3d">符合转化</text>',
    ]
    for g in range(5):
        frac = 1 - g / 4
        gy = pad_t + plot_h * (1 - frac)
        lv = round(raw_tick_top * frac)
        rv = round(conv_tick_top * frac)
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="#f0f0f2" stroke-width="1"/>'
        )
        grid_lines.append(
            f'<text x="{pad_l - 8}" y="{gy + 3.5:.1f}" text-anchor="end" font-size="10.5" fill="#86868b">{lv}</text>'
        )
        grid_lines.append(
            f'<text x="{w - pad_r + 8}" y="{gy + 3.5:.1f}" text-anchor="start" font-size="10.5" fill="#248a3d">{rv}</text>'
        )

    bars, pts_raw, pts_conv, dots_raw, dots_conv, labels = [], [], [], [], [], []
    for i, r in enumerate(rows):
        cx = pad_l + step_x * (i + 0.5)
        bar_w = min(22.0, step_x * 0.36)
        ann = max(0, int(r.get("announcements") or 0))
        raw_p = max(0, int(r.get("raw_postings") or 0))
        conv = _conv(r)

        bh = (ann / raw_tick_top) * plot_h
        by = pad_t + plot_h - bh
        bars.append(
            f'<rect x="{cx - bar_w / 2:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="5" fill="#e8f2ff" />'
        )

        yr = pad_t + plot_h - (raw_p / raw_tick_top) * plot_h
        pts_raw.append(f"{cx:.1f},{yr:.1f}")
        dots_raw.append(
            f'<circle cx="{cx:.1f}" cy="{yr:.1f}" r="3.6" fill="#0071e3" stroke="#ffffff" stroke-width="1.6"/>'
        )

        yc = pad_t + plot_h - (conv / conv_tick_top) * plot_h
        pts_conv.append(f"{cx:.1f},{yc:.1f}")
        dots_conv.append(
            f'<circle cx="{cx:.1f}" cy="{yc:.1f}" r="3.4" fill="#34c759" stroke="#ffffff" stroke-width="1.6"/>'
        )

        d_short = html.escape(str(r.get("date") or "")[5:], quote=True)
        labels.append(
            f'<text x="{cx:.1f}" y="{h - 12}" text-anchor="middle" font-size="11" fill="#86868b">{d_short}</text>'
        )
        # 动态错开双线数值标签，防止全 0 或间距过近时互相重叠
        if abs(yr - yc) < 22:
            top_y = min(yr, yc)
            raw_ly = max(top_y - 26, 33)
            conv_ly = max(top_y - 11, raw_ly + 13)
        else:
            raw_ly = max(yr - 13, 33)
            conv_ly = yc - 12 if yc < yr else min(yc + 16, pad_t + plot_h - 4)
        labels.append(
            f'<text x="{cx:.1f}" y="{raw_ly:.1f}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#0071e3">{raw_p}</text>'
        )
        labels.append(
            f'<text x="{cx:.1f}" y="{conv_ly:.1f}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#248a3d">{conv}</text>'
        )

    return (
        f'<svg role="img" aria-label="近 14 日采集与筛选漏斗图" viewBox="0 0 {w} {h}" width="100%" style="max-height:272px;display:block;" xmlns="http://www.w3.org/2000/svg">'
        '<title>近 14 日采集与筛选漏斗</title>'
        f'{"".join(grid_lines)}'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#e5e5ea" stroke-width="1"/>'
        f'{"".join(bars)}'
        f'<polyline fill="none" stroke="#0071e3" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points="{" ".join(pts_raw)}"/>'
        f'<polyline fill="none" stroke="#34c759" stroke-width="2.0" stroke-linecap="round" stroke-linejoin="round" points="{" ".join(pts_conv)}"/>'
        f'{"".join(dots_raw)}{"".join(dots_conv)}'
        f'{"".join(labels)}'
        f'</svg>'
    )


_UNIFIED_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Job Radar · 岗位数据中枢</title>
<style>
  :root {
    --bg:#f5f5f7;
    --surface:#ffffff;
    --surface-soft:#f9f9fb;
    --text:#1d1d1f;
    --sub:#6e6e73;
    --muted:#86868b;
    --line:rgba(0,0,0,.065);
    --line-strong:rgba(0,0,0,.11);
    --blue:#0071e3;
    --blue-hover:#0062c4;
    --blue-soft:#eef5ff;
    --green:#34c759;
    --green-text:#248a3d;
    --amber:#ff9500;
    --amber-text:#b25e09;
    --red:#ff3b30;
    --red-text:#c92a2a;
    --radius:18px;
    --shadow:0 1px 2px rgba(0,0,0,.025), 0 8px 24px rgba(0,0,0,.032);
    --shadow-hover:0 4px 12px rgba(0,0,0,.045), 0 12px 30px rgba(0,0,0,.05);
  }
  * { box-sizing:border-box; }
  html { -webkit-font-smoothing:antialiased; }
  body {
    margin:0;
    font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","PingFang SC","Helvetica Neue","Microsoft YaHei",sans-serif;
    background:var(--bg);
    color:var(--text);
    line-height:1.48;
    font-size:14px;
  }

  /* 顶部毛玻璃单行导航 */
  .navbar {
    position:sticky; top:0; z-index:80;
    background:rgba(245,245,247,.84);
    backdrop-filter:saturate(180%) blur(20px);
    -webkit-backdrop-filter:saturate(180%) blur(20px);
    border-bottom:1px solid var(--line);
  }
  .nav-inner {
    max-width:1240px; margin:0 auto; padding:0 24px;
    min-height:60px; display:flex; align-items:center; justify-content:space-between; gap:16px;
    flex-wrap:wrap;
  }
  .brand { display:flex; align-items:baseline; gap:8px; flex-shrink:0; }
  .brand-name { font-size:17px; font-weight:600; letter-spacing:-.022em; color:var(--text); }
  .brand-sub { font-size:12.5px; color:var(--muted); font-weight:400; }

  .tabs {
    display:flex; align-items:center; gap:2px;
    background:rgba(118,118,128,.12);
    padding:3px; border-radius:999px;
    overflow-x:auto; max-width:100%;
  }
  .tab {
    border:none; background:transparent; color:var(--sub);
    padding:6px 14px; border-radius:999px;
    font-size:13px; font-weight:500; cursor:pointer;
    transition:all .18s ease; white-space:nowrap;
  }
  .tab:hover { color:var(--text); }
  .tab.active {
    background:#fff; color:var(--text); font-weight:600;
    box-shadow:0 1px 4px rgba(0,0,0,.09);
  }

  .nav-right { display:flex; align-items:center; gap:8px; flex-shrink:0; }
  .sync-pill {
    display:inline-flex; align-items:center; gap:6px;
    height:32px; padding:0 12px; border-radius:999px;
    border:1px solid var(--line); background:rgba(255,255,255,.88);
    color:var(--sub); font-size:12.5px; font-weight:500;
    cursor:pointer; transition:all .15s ease;
  }
  .sync-pill:hover { background:#fff; border-color:var(--line-strong); color:var(--text); }
  .sync-dot { width:7px; height:7px; border-radius:50%; background:#a1a1a6; flex-shrink:0; }
  .sync-pill.live .sync-dot { background:var(--green); box-shadow:0 0 0 3px rgba(52,199,89,.18); }
  .sync-pill.dir .sync-dot { background:var(--blue); box-shadow:0 0 0 3px rgba(0,113,227,.16); }
  .sync-pill.offline .sync-dot { background:var(--amber); }

  /* 主容器 */
  .wrap { max-width:1240px; margin:0 auto; padding:26px 24px 56px; }
  .page-meta {
    display:flex; justify-content:space-between; align-items:center;
    margin:-8px 2px 18px; font-size:12px; color:var(--muted);
  }

  /* Bento 卡片 */
  .card {
    background:var(--surface);
    border:1px solid var(--line);
    border-radius:var(--radius);
    padding:24px 26px;
    margin-bottom:20px;
    box-shadow:var(--shadow);
  }
  .section-head {
    display:flex; justify-content:space-between; align-items:center;
    flex-wrap:wrap; gap:10px; margin-bottom:18px;
  }
  .section-head h2 {
    margin:0; font-size:18px; font-weight:600; letter-spacing:-.02em;
    display:flex; align-items:center; gap:9px; color:var(--text);
  }
  .count-chip {
    font-size:12px; font-weight:600; padding:2px 9px; border-radius:999px;
    background:#f2f2f7; color:var(--sub); font-variant-numeric:tabular-nums;
  }
  .sub-note { font-size:12.5px; color:var(--muted); }

  /* 区块 1：待决策队列 */
  .decide-grid {
    display:grid;
    grid-template-columns:repeat(2,minmax(0,1fr));
    gap:14px;
  }
  @media (max-width:860px) { .decide-grid { grid-template-columns:1fr; } }
  .dcard {
    background:var(--surface-soft);
    border:1px solid var(--line);
    border-radius:14px;
    padding:18px 20px;
    display:flex; flex-direction:column; gap:9px;
    transition:background .16s ease, box-shadow .16s ease, border-color .16s ease;
  }
  .dcard:hover {
    background:#fff;
    border-color:var(--line-strong);
    box-shadow:var(--shadow-hover);
  }
  .dcard-meta-top {
    display:flex; justify-content:space-between; align-items:center; gap:10px;
    font-size:12px; color:var(--muted);
  }
  .dcard-unit { font-weight:500; color:var(--sub); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .dcard-dl { flex-shrink:0; font-variant-numeric:tabular-nums; }
  .dcard-dl.urgent { color:var(--red-text); font-weight:600; }
  .dcard h4 {
    margin:0; font-size:15.5px; font-weight:600; letter-spacing:-.015em;
    color:var(--text); line-height:1.38; overflow-wrap:anywhere;
  }
  .dcard-tags { display:flex; flex-wrap:wrap; align-items:center; gap:8px; font-size:12px; color:var(--sub); }
  .status-inline { display:inline-flex; align-items:center; gap:5px; font-weight:500; }
  .dot-sm { width:6px; height:6px; border-radius:50%; display:inline-block; flex-shrink:0; }
  .dcard-major { font-size:13px; color:var(--sub); line-height:1.45; min-height:20px; overflow-wrap:anywhere; }
  .dcard-foot {
    display:flex; justify-content:space-between; align-items:center; gap:8px;
    padding-top:12px; margin-top:auto;
    border-top:1px solid var(--line); flex-wrap:wrap;
  }
  .dcard-actions { display:flex; flex-wrap:wrap; align-items:center; gap:6px; }
  .source-link { font-size:12px; color:var(--muted); text-decoration:none; transition:color .14s; }
  .source-link:hover { color:var(--blue); }

  /* 区块 2：一体化 Bento 数据概览 */
  .overview-card { padding:24px 26px 20px; }
  .group-label {
    font-size:11.5px; font-weight:600; color:var(--muted);
    letter-spacing:.03em; margin-bottom:12px;
  }
  .kpis-today {
    display:grid;
    grid-template-columns:repeat(4,minmax(0,1fr));
    gap:0;
  }
  @media (max-width:860px) { .kpis-today { grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px 0; } }
  @media (max-width:520px) { .kpis-today { grid-template-columns:1fr; } }
  .kpi-top { padding:2px 22px; border-left:1px solid var(--line); min-width:0; }
  .kpi-top:first-child { padding-left:0; border-left:none; }
  @media (max-width:860px) { .kpi-top:nth-child(odd) { padding-left:0; border-left:none; } }
  .kpi-top .lbl { font-size:12.5px; color:var(--sub); font-weight:500; }
  .kpi-top .val {
    font-size:30px; font-weight:600; letter-spacing:-.03em;
    color:var(--text); margin-top:4px; font-variant-numeric:tabular-nums;
    line-height:1.15;
  }
  .kpi-top .hint { font-size:12px; color:var(--muted); margin-top:4px; }

  .hairline { height:1px; background:var(--line); margin:22px 0 18px; }

  .kpis-status {
    display:grid;
    grid-template-columns:repeat(4,minmax(0,1fr));
    gap:6px;
    margin:0 -10px;
  }
  @media (max-width:860px) { .kpis-status { grid-template-columns:repeat(2,minmax(0,1fr)); } }
  @media (max-width:520px) { .kpis-status { grid-template-columns:1fr; } }
  .stat-cell {
    padding:12px 14px; border-radius:12px;
    cursor:pointer; transition:background .15s ease, transform .15s ease;
    min-width:0;
  }
  .stat-cell:hover { background:#f5f5f7; }
  .stat-cell-head { display:flex; align-items:center; gap:6px; font-size:12.5px; color:var(--sub); font-weight:500; }
  .stat-cell .val {
    font-size:24px; font-weight:600; letter-spacing:-.025em;
    color:var(--text); margin-top:4px; font-variant-numeric:tabular-nums;
    line-height:1.2;
  }
  .stat-cell .hint { font-size:11.5px; color:var(--muted); margin-top:2px; }

  /* 区块 3：底部 5:7 双栏 Bento */
  .bento-bottom {
    display:grid;
    grid-template-columns:minmax(0, 5fr) minmax(0, 7fr);
    gap:20px;
    align-items:stretch;
  }
  @media (max-width:1024px) { .bento-bottom { grid-template-columns:1fr; } }
  .bento-bottom .card { margin-bottom:0; display:flex; flex-direction:column; }

  .focus-list { display:flex; flex-direction:column; }
  .focus-row {
    display:flex; align-items:center; justify-content:space-between; gap:12px;
    padding:12px 0; border-bottom:1px solid var(--line);
  }
  .focus-row:first-child { padding-top:2px; }
  .focus-row:last-child { border-bottom:none; padding-bottom:2px; }
  .focus-main { min-width:0; flex:1; }
  .focus-line1 { display:flex; align-items:center; gap:7px; margin-bottom:2px; }
  .focus-title {
    font-size:13.5px; font-weight:500; color:var(--text);
    white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
  }
  .focus-sub { font-size:12px; color:var(--muted); display:flex; gap:8px; flex-wrap:wrap; }
  .focus-acts { display:flex; gap:4px; flex-shrink:0; }

  .legend { display:flex; flex-wrap:wrap; gap:14px; font-size:11.5px; color:var(--muted); }
  .legend-item { display:inline-flex; align-items:center; gap:5px; }
  .legend-swatch { width:9px; height:9px; border-radius:3px; display:inline-block; }

  /* 通用按钮（极简克制苹果风） */
  button, .btn {
    display:inline-flex; align-items:center; justify-content:center; gap:4px;
    height:32px; padding:0 13px; border-radius:999px;
    border:1px solid var(--line-strong);
    background:#fff; color:var(--text);
    font-size:12.5px; font-weight:500; font-family:inherit;
    cursor:pointer; transition:all .15s ease; white-space:nowrap;
  }
  button:hover { background:#f5f5f7; }
  button:disabled { opacity:.4; cursor:not-allowed; }
  button.sm { height:28px; padding:0 11px; font-size:12px; }
  button.primary {
    background:var(--blue); border-color:var(--blue); color:#fff;
  }
  button.primary:hover { background:var(--blue-hover); border-color:var(--blue-hover); }
  button.tint {
    background:var(--blue-soft); border-color:transparent; color:var(--blue); font-weight:600;
  }
  button.tint:hover { background:var(--blue); color:#fff; }
  button.ghost {
    background:transparent; border-color:transparent; color:var(--sub); padding:0 9px;
  }
  button.ghost:hover { background:rgba(0,0,0,.05); color:var(--text); }
  button.danger-ghost {
    background:transparent; border-color:transparent; color:var(--muted); padding:0 9px;
  }
  button.danger-ghost:hover { background:rgba(255,59,48,.09); color:var(--red-text); }
  button.danger-soft {
    background:rgba(255,59,48,.08); border-color:transparent; color:var(--red-text);
  }
  button.danger-soft:hover { background:rgba(255,59,48,.16); }

  /* 筛选条与表单控件 */
  .pills { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:16px; }
  .pill {
    height:30px; padding:0 13px; border-radius:999px;
    border:1px solid transparent; background:#f2f2f7; color:var(--sub);
    font-size:12.5px; font-weight:500; cursor:pointer;
  }
  .pill:hover { background:#e8e8ed; color:var(--text); }
  .pill.active { background:var(--text); color:#fff; }
  .row { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:14px; }
  .toolbar-box {
    background:var(--surface-soft); border:1px solid var(--line);
    border-radius:14px; padding:12px 14px; margin-bottom:16px;
  }
  input, select, textarea {
    padding:7px 11px; border:1px solid var(--line-strong); border-radius:10px;
    font-size:13px; background:#fff; color:var(--text); font-family:inherit;
    transition:border-color .15s, box-shadow .15s;
  }
  input:focus, select:focus, textarea:focus {
    outline:none; border-color:var(--blue);
    box-shadow:0 0 0 3px rgba(0,113,227,.14);
  }
  input[type="search"] { min-width:220px; flex:1; }
  .inline-sel { padding:5px 9px; font-size:12px; border-radius:8px; border-color:var(--line); background:var(--surface-soft); font-weight:500; max-width:152px; }
  .inline-sel:hover { border-color:var(--line-strong); background:#fff; }

  /* 极简表格 */
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { padding:12px 10px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top; overflow-wrap:anywhere; }
  th { font-size:11.5px; font-weight:600; color:var(--muted); background:transparent; letter-spacing:.02em; padding-top:6px; }
  tr:last-child td { border-bottom:none; }
  tr.muted-row { opacity:.52; }
  .act-group { display:flex; flex-wrap:wrap; gap:4px; align-items:center; }
  .detail-sub { font-size:12px; color:var(--muted); margin-top:4px; line-height:1.45; overflow-wrap:anywhere; }

  /* 极简徽标 */
  .badge {
    display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px;
    font-size:11px; font-weight:600; white-space:nowrap;
  }
  .b-ok { background:rgba(52,199,89,.12); color:var(--green-text); }
  .b-inspect { background:rgba(255,149,0,.13); color:var(--amber-text); }
  .b-warn { background:rgba(255,149,0,.13); color:var(--amber-text); }
  .b-bad { background:rgba(255,59,48,.11); color:var(--red-text); }
  .b-blue { background:var(--blue-soft); color:var(--blue); }
  .b-muted { background:#f2f2f7; color:var(--sub); }

  .pager { display:flex; justify-content:space-between; align-items:center; margin-top:16px; font-size:12.5px; color:var(--muted); }
  .empty-state { text-align:center; padding:32px 16px; color:var(--muted); font-size:13px; background:var(--surface-soft); border-radius:12px; }
  pre.md {
    white-space:pre-wrap; background:#1d1d1f; color:#f5f5f7;
    padding:16px 18px; border-radius:12px; font-size:12.5px; line-height:1.65;
    max-height:420px; overflow:auto;
    font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  }
  a { color:var(--blue); text-decoration:none; font-weight:500; }
  a:hover { text-decoration:underline; }

  /* 轻提示与毛玻璃弹窗 */
  .toast {
    position:fixed; left:50%; bottom:26px; transform:translateX(-50%);
    background:rgba(29,29,31,.92); color:#fff;
    backdrop-filter:blur(12px);
    padding:9px 18px; border-radius:999px; font-size:13px; font-weight:500;
    box-shadow:0 12px 32px rgba(0,0,0,.18);
    display:none; z-index:220; max-width:90vw; text-align:center;
  }
  .modal-mask {
    position:fixed; inset:0; background:rgba(0,0,0,.28);
    backdrop-filter:blur(8px); -webkit-backdrop-filter:blur(8px);
    display:none; align-items:center; justify-content:center; padding:20px; z-index:160;
  }
  .modal-mask.open { display:flex; }
  .modal {
    background:#fff; border-radius:20px; border:1px solid var(--line);
    box-shadow:0 24px 64px rgba(0,0,0,.18);
    width:100%; max-width:600px; max-height:90vh; overflow:auto; padding:24px 26px;
  }
  .modal h3 { margin:0 0 14px; font-size:18px; font-weight:600; letter-spacing:-.02em; }
  .form-grid { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  @media (max-width:560px) { .form-grid { grid-template-columns:1fr; } }
  .field { display:flex; flex-direction:column; gap:5px; margin-bottom:12px; }
  .field label { font-size:12px; font-weight:600; color:var(--sub); }
  .modal-foot { display:flex; justify-content:flex-end; gap:8px; margin-top:16px; padding-top:14px; border-top:1px solid var(--line); }
  .sync-note-box {
    background:var(--surface-soft); border:1px solid var(--line); border-radius:12px;
    padding:11px 14px; font-size:12.5px; color:var(--sub); margin-bottom:12px; line-height:1.55;
  }
</style>
</head>
<body>
<header class="navbar">
  <div class="nav-inner">
    <div class="brand">
      <span class="brand-name">Job Radar</span>
      <span class="brand-sub">岗位数据中枢</span>
    </div>

    <nav class="tabs" role="tablist" aria-label="主导航">
      <button class="tab active" role="tab" aria-selected="true" data-tab="home">首页</button>
      <button class="tab" role="tab" aria-selected="false" data-tab="jobs">全部岗位</button>
      <button class="tab" role="tab" aria-selected="false" data-tab="applied">已投追踪</button>
      <button class="tab" role="tab" aria-selected="false" data-tab="sources">信息源管理</button>
      <button class="tab" role="tab" aria-selected="false" data-tab="relay" id="relayTabBtn">待人工复核</button>
      <button class="tab" role="tab" aria-selected="false" data-tab="reports">巡检归档</button>
    </nav>

    <div class="nav-right">
      <button class="sync-pill offline" id="syncPill" onclick="openSyncDocModal()" title="查看同步状态与 USER_SYNC.md">
        <span class="sync-dot"></span>
        <span id="syncLabel">同步中...</span>
        <span id="pendingSyncBadge" class="badge b-warn" style="display:none;padding:1px 6px;">0</span>
      </button>
      <button class="primary" onclick="openAddJobModal()">+ 登记</button>
    </div>
  </div>
</header>

<main class="wrap">
  <div class="page-meta">
    <span id="metaLine">人机共管 · 所有操作可实时同步至 Agent</span>
    <span>更新于 <span id="genAt">-</span></span>
  </div>

  <!-- 1. 首页：极简三段式 Bento -->
  <section id="panel-home">
    <div class="card">
      <div class="section-head">
        <h2>待决策队列 <span class="count-chip" id="decideCountTitle">0 项待评估</span></h2>
        <span class="sub-note" id="decideHint"></span>
      </div>
      <div id="decideCards"></div>
    </div>

    <div class="card overview-card">
      <div class="section-head" style="margin-bottom:14px;">
        <h2>数据概览</h2>
        <span class="sub-note">点击任意状态项即可筛选查看明细</span>
      </div>
      <div class="group-label">当日采集指标</div>
      <div class="kpis-today" id="todayStats"></div>
      <div class="hairline"></div>
      <div class="group-label">岗位状态分布</div>
      <div class="kpis-status" id="statusStats"></div>
    </div>

    <div class="bento-bottom">
      <div class="card">
        <div class="section-head" style="margin-bottom:12px;">
          <h2>重点动态与临期提醒</h2>
          <button class="sm ghost" onclick="jumpSeg('eligible')">查看全部 →</button>
        </div>
        <div class="focus-list" id="homeFocusList"></div>
      </div>

      <div class="card">
        <div class="section-head" style="margin-bottom:10px;">
          <h2>近 14 日采集与筛选漏斗</h2>
          <div class="legend">
            <span class="legend-item"><span class="legend-swatch" style="background:#e8f2ff;border:1px solid #c7dfff;"></span>公告（左轴）</span>
            <span class="legend-item"><span class="legend-swatch" style="background:#0071e3;"></span>核查（左轴）</span>
            <span class="legend-item"><span class="legend-swatch" style="background:#34c759;"></span>符合转化（右轴）</span>
          </div>
        </div>
        <div id="funnelBox" style="margin:auto 0;">__FUNNEL_SVG__</div>
      </div>
    </div>
  </section>

  <!-- 2. 全部岗位 -->
  <section id="panel-jobs" class="card" style="display:none;">
    <div class="section-head">
      <h2>全部岗位明细</h2>
      <div class="row" style="margin:0;">
        <button class="sm" onclick="exportCsv()">导出 CSV</button>
        <button class="sm primary" onclick="openAddJobModal()">+ 手动登记岗位</button>
      </div>
    </div>
    <div class="pills" id="segPills"></div>
    <div class="row">
      <input type="search" id="fQuery" placeholder="检索单位、岗位、专业要求或备注..." />
      <select id="fVerdict"><option value="">全部结论</option><option>明确符合</option><option>重点亲检</option><option>可能符合</option><option>待核实</option><option>不符合</option></select>
      <select id="fTrack"><option value="">全部轨道</option><option value="inspect_never_drop">重点亲检</option><option value="strict">严格轨</option><option value="general">常规轨</option></select>
      <select id="fSort">
        <option value="status_priority">按状态优先级</option>
        <option value="deadline_asc">按截止日期</option>
        <option value="seen_desc">按最近收录</option>
      </select>
      <select id="fPageSize"><option value="20">每页 20 条</option><option value="50">每页 50 条</option></select>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead><tr><th>单位与岗位</th><th>初筛结论</th><th>实时状态</th><th>专业与备注</th><th>截止日期</th><th>操作</th></tr></thead>
        <tbody id="jobsBody"></tbody>
      </table>
    </div>
    <div class="pager"><span id="jobsMeta"></span><div class="row" style="margin:0;"><button class="sm" id="prevBtn">上一页</button><button class="sm" id="nextBtn">下一页</button></div></div>
  </section>

  <!-- 3. 已投追踪 -->
  <section id="panel-applied" class="card" style="display:none;">
    <div class="section-head"><h2>已投递单位追踪列表</h2></div>
    <div class="row toolbar-box">
      <input id="auName" placeholder="单位名称（必填）" style="min-width:160px;" />
      <input id="auAliases" placeholder="识别别名（逗号分隔，防重复推荐）" style="min-width:210px;" />
      <select id="auProgress">
        <option>已报名·等通知</option><option>资格初审通过</option><option>待笔试</option>
        <option>笔试已完成</option><option>笔面试中</option><option>一面中</option><option>终面中</option>
        <option>体检/考察</option><option>已录用</option><option>未通过·已结束</option>
      </select>
      <input id="auNote" placeholder="备注（如笔试时间/网申提醒）" style="flex:1;min-width:180px;" />
      <button class="primary" onclick="addAppliedUnit()">+ 登记已投单位</button>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead><tr><th>单位名称</th><th>识别别名</th><th>投递日期</th><th>当前进度</th><th>备注</th><th>操作</th></tr></thead>
        <tbody id="appliedBody"></tbody>
      </table>
    </div>
  </section>

  <!-- 4. 信息源管理 -->
  <section id="panel-sources" class="card" style="display:none;">
    <div class="section-head"><h2>信息源管理与连通性探测</h2></div>
    <div class="row toolbar-box">
      <input id="sName" placeholder="名称（如：XX银行校招官网）" style="min-width:190px;" />
      <input id="sUrl" placeholder="https://..." style="flex:1;min-width:240px;" />
      <select id="sTier"><option value="top1">top1 重点关注</option><option value="top2" selected>top2 常规</option><option value="top3">top3 汇总</option></select>
      <button id="probeBtn" onclick="probeSource()">探测连通性</button>
      <button class="primary" onclick="addSource()">添加并同步</button>
    </div>
    <div id="probeHint" class="sub-note" style="margin:-6px 0 12px;"></div>
    <div style="overflow-x:auto;">
      <table>
        <thead><tr><th>名称</th><th>目标链接 / 关键词</th><th>优先级</th><th>采集阶次</th><th>运行状态</th><th>异常</th><th>操作</th></tr></thead>
        <tbody id="srcBody"></tbody>
      </table>
    </div>
  </section>

  <!-- 5. 待人工复核 -->
  <section id="panel-relay" class="card" style="display:none;">
    <div class="section-head"><h2>待人工复核清单</h2></div>
    <p class="sub-note" style="margin:-8px 0 16px;">以下渠道因动态渲染、登录验证或运行环境限制未能自动采集完整正文。点击「粘贴补录」即可自动抽取条件并预筛入库。</p>
    <div style="overflow-x:auto;">
      <table>
        <thead><tr><th>优先级</th><th>信息源</th><th>状态</th><th>目标链接 / 关键词</th><th>说明</th><th>操作</th></tr></thead>
        <tbody id="relayBody"></tbody>
      </table>
    </div>
  </section>

  <!-- 6. 巡检归档 -->
  <section id="panel-reports" class="card" style="display:none;">
    <div class="section-head">
      <h2>人机共管同步文档（USER_SYNC.md）</h2>
      <div class="row" style="margin:0;">
        <button class="sm" onclick="copySyncDoc()">复制全文</button>
        <button class="sm primary" onclick="downloadInbox()">导出同步包</button>
      </div>
    </div>
    <pre class="md" id="inlineSyncDoc" style="max-height:280px;"></pre>

    <div class="section-head" style="margin-top:24px;"><h2>每日巡检摘要归档</h2></div>
    <div class="row"><select id="reportSelect" style="min-width:280px;"></select></div>
    <pre class="md" id="reportBody"></pre>

    <div class="section-head" style="margin-top:24px;"><h2>逐源采集流水（crawl_ledger）</h2></div>
    <div style="overflow-x:auto;">
      <table>
        <thead><tr><th>日期 / 班次</th><th>信息源</th><th>方式</th><th>状态</th><th>公告 / 新增</th><th>核查 / 符合</th><th>说明</th></tr></thead>
        <tbody id="ledgerBody"></tbody>
      </table>
    </div>
  </section>
</main>

<!-- 弹窗：编辑岗位 -->
<div class="modal-mask" id="jobEditModal" role="dialog" aria-modal="true" aria-labelledby="jeHeading">
  <div class="modal">
    <h3 id="jeHeading">编辑岗位状态与信息</h3>
    <div class="form-grid">
      <div class="field"><label>当前状态</label><select id="jeStatus"></select></div>
      <div class="field"><label>初筛结论</label><select id="jeVerdict"></select></div>
      <div class="field"><label>优先级</label><select id="jePriority"><option value="top1">top1 重点关注</option><option value="top2">top2 常规</option><option value="top3">top3 汇总</option></select></div>
      <div class="field"><label>截止日期</label><input id="jeDeadline" placeholder="YYYY-MM-DD" /></div>
    </div>
    <div class="field"><label>专业要求</label><input id="jeMajor" placeholder="填写专业要求或学科代码" /></div>
    <div class="field"><label>个人备注（同步至 USER_SYNC.md，自动巡检不覆盖）</label><textarea id="jeNote" rows="3" placeholder="记录简历版本、内推信息、笔试时间或放弃原因..."></textarea></div>
    <div class="modal-foot" style="justify-content:space-between;flex-wrap:wrap;">
      <button class="sm tint" onclick="copyEditJobApplyPrompt()">复制投递指令</button>
      <div class="row" style="margin:0;">
        <button onclick="closeModal('jobEditModal')">取消</button>
        <button class="primary" onclick="saveJobEdit()">保存并同步</button>
      </div>
    </div>
  </div>
</div>

<!-- 弹窗：手动登记岗位 -->
<div class="modal-mask" id="jobAddModal" role="dialog" aria-modal="true">
  <div class="modal">
    <h3>手动登记岗位</h3>
    <div class="form-grid">
      <div class="field"><label>单位名称 *</label><input id="jaUnit" placeholder="如：XX银行研发中心" /></div>
      <div class="field"><label>岗位名称 *</label><input id="jaTitle" placeholder="如：2027届后端研发工程师" /></div>
      <div class="field"><label>初始状态</label><select id="jaStatus"></select></div>
      <div class="field"><label>初筛结论</label><select id="jaVerdict"></select></div>
      <div class="field"><label>优先级</label><select id="jaPriority"><option value="top1">top1 重点关注</option><option value="top2">top2 常规</option><option value="top3">top3 汇总</option></select></div>
      <div class="field"><label>截止日期</label><input id="jaDeadline" placeholder="YYYY-MM-DD" /></div>
    </div>
    <div class="field"><label>原文链接</label><input id="jaUrl" placeholder="https://..." /></div>
    <div class="field"><label>专业要求</label><input id="jaMajor" placeholder="如：计算机类、软件工程" /></div>
    <div class="field"><label>备注</label><textarea id="jaNote" rows="2"></textarea></div>
    <div class="modal-foot">
      <button onclick="closeModal('jobAddModal')">取消</button>
      <button class="primary" onclick="submitAddJob()">登记并同步</button>
    </div>
  </div>
</div>

<!-- 弹窗：编辑已投单位 -->
<div class="modal-mask" id="auEditModal" role="dialog" aria-modal="true" aria-labelledby="aeHeading">
  <div class="modal">
    <h3 id="aeHeading">编辑已投单位</h3>
    <div class="form-grid">
      <div class="field"><label>单位名称</label><input id="aeName" /></div>
      <div class="field"><label>当前进度</label><select id="aeProgress"></select></div>
    </div>
    <div class="field"><label>识别别名（逗号分隔）</label><input id="aeAliases" placeholder="如：工行软开,ICBC软开" /></div>
    <div class="field"><label>备注</label><textarea id="aeNote" rows="3"></textarea></div>
    <div class="modal-foot">
      <button onclick="closeModal('auEditModal')">取消</button>
      <button class="primary" onclick="saveAuEdit()">保存并同步</button>
    </div>
  </div>
</div>

<!-- 弹窗：待人工复核粘贴补录 -->
<div class="modal-mask" id="relayModal" role="dialog" aria-modal="true" aria-labelledby="rlHeading">
  <div class="modal">
    <h3 id="rlHeading">粘贴公告正文补录</h3>
    <div class="form-grid">
      <div class="field"><label>招聘单位</label><input id="rlUnit" placeholder="默认使用信息源名称" /></div>
      <div class="field"><label>公告 / 岗位标题</label><input id="rlTitle" placeholder="如：2027届科技菁英招聘简章" /></div>
    </div>
    <div class="field"><label>公告链接</label><input id="rlUrl" placeholder="https://..." /></div>
    <div class="field"><label>公告正文（贴入后自动抽取专业/学历/截止并预筛）</label><textarea id="rlText" rows="6" placeholder="请粘贴公告正文..."></textarea></div>
    <div class="modal-foot">
      <button onclick="closeModal('relayModal')">取消</button>
      <button class="primary" onclick="submitRelayText()">解析入库并同步</button>
    </div>
  </div>
</div>

<!-- 弹窗：人机共管同步中心（收纳全部同步与导出工具，保持主界面纯净） -->
<div class="modal-mask" id="syncDocModal" role="dialog" aria-modal="true">
  <div class="modal" style="max-width:760px;">
    <h3>同步与文档中心 · USER_SYNC.md</h3>
    <div class="sync-note-box" id="syncModalDesc">
      所有按钮操作均已自动记录。双击 <code>打开岗位中枢.bat</code> 可开启实时直连同步；未开服务时，点击「绑定目录自动同步」选一次数据目录即可直写 <code>USER_SYNC.md</code> 与 <code>co-manage/inbox.json</code>。
    </div>
    <div class="row" style="margin-bottom:12px;">
      <button class="sm tint" id="modalBindBtn" onclick="bindDataDir()">绑定目录自动同步</button>
      <button class="sm primary" onclick="downloadInbox()">导出同步包 (inbox.json)</button>
      <button class="sm" onclick="copySyncText()">复制变更发给 Agent</button>
      <button class="sm" onclick="copySyncDoc()">复制全文</button>
      <button class="sm" onclick="exportCsv()">导出 CSV</button>
      <button class="sm" id="refreshStaticBtn" style="display:none;" onclick="refreshStatic()">刷新离线看板</button>
      <button class="sm danger-ghost" id="clearOfflineBtn" onclick="clearOfflineCache()">清空离线缓存</button>
    </div>
    <pre class="md" id="modalSyncDoc" style="max-height:420px;"></pre>
    <div class="modal-foot">
      <button onclick="closeModal('syncDocModal')">完成</button>
    </div>
  </div>
</div>

<div class="toast" id="toast" role="status" aria-live="polite"></div>

<script id="jr-config" type="application/json">__CONFIG_JSON__</script>
<script id="hub-data" type="application/json">__PAYLOAD_JSON__</script>
<script>
(function(){
  const CFG = JSON.parse(document.getElementById('jr-config').textContent);
  const INITIAL = JSON.parse(document.getElementById('hub-data').textContent || '{}');
  const JOB_STATUSES = ['待我决策','待投递','已投递·等通知','笔试面试中','已通过','未通过·已结束','不报考','待核实','已报追踪'];
  const JOB_VERDICTS = ['明确符合','重点亲检','可能符合','待核实','不符合'];
  const PROGRESS_OPTS = ['已报名·等通知','资格初审通过','待笔试','笔试已完成','笔面试中','一面中','终面中','体检/考察','已录用','未通过·已结束'];
  const STATUS_RANK = {'待我决策':0,'待投递':1,'笔试面试中':2,'已投递·等通知':3,'已报追踪':4,'已通过':5,'待核实':6,'不报考':7,'未通过·已结束':8};
  const LS_KEY = 'job_radar_offline_v1_' + (CFG.sync_token || 'default').slice(0, 14);

  let mode = CFG.mode === 'live' ? 'live' : 'offline';
  let apiBase = CFG.mode === 'live' ? '' : `http://127.0.0.1:${CFG.default_port || 8765}`;
  let dirHandle = null;
  let state = {
    generated_at: INITIAL.generated_at || '',
    overview: INITIAL.overview || {},
    jobs: INITIAL.jobs || [],
    sources: INITIAL.sources || [],
    applied_units: INITIAL.applied_units || [],
    ledger: INITIAL.ledger || [],
    reports: INITIAL.reports || [],
    relay_tasks: INITIAL.relay_tasks || [],
    sync_doc_md: INITIAL.sync_doc_md || '',
    recent_actions: INITIAL.recent_actions || [],
  };
  let offlineEvents = [];
  let offlineCacheLoaded = false;
  let activeSeg = 'all', page = 0;
  let editJobKey = '', editAuKey = '', relaySourceKey = '';

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const safeHref = u => {
    const s = String(u ?? '').trim();
    return /^https?:\/\//i.test(s) ? esc(s) : '';
  };
  const safeLinkHtml = (u, label) => {
    const href = safeHref(u);
    return href ? `<a class="source-link" href="${href}" target="_blank" rel="noopener">${label}</a>` : '';
  };
  const uid = () => 'evt_' + Date.now() + '_' + Math.random().toString(16).slice(2, 10);
  const nowStr = () => {
    const d = new Date();
    const p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  };
  const todayIso = () => nowStr().slice(0, 10);
  const isUrgent = dl => {
    if (!dl) return false;
    const diff = (new Date(dl + 'T00:00:00') - new Date(todayIso() + 'T00:00:00')) / 86400000;
    return diff >= 0 && diff <= 3;
  };

  function toast(msg, ms = 2600){
    const el = document.getElementById('toast');
    el.textContent = msg;
    el.style.display = 'block';
    clearTimeout(window.__jrToastTimer);
    window.__jrToastTimer = setTimeout(() => el.style.display = 'none', ms);
  }
  function closeModal(id){ document.getElementById(id).classList.remove('open'); }
  window.closeModal = closeModal;

  // 点击毛玻璃遮罩空白处或按 Esc 关闭弹窗
  document.querySelectorAll('.modal-mask').forEach(mask => {
    mask.addEventListener('click', e => { if (e.target === mask) mask.classList.remove('open'); });
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      document.querySelectorAll('.modal-mask.open').forEach(m => m.classList.remove('open'));
    }
  });

  function fillSelect(id, arr){
    document.getElementById(id).innerHTML = arr.map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
  }
  fillSelect('jeStatus', JOB_STATUSES); fillSelect('jeVerdict', JOB_VERDICTS);
  fillSelect('jaStatus', JOB_STATUSES); fillSelect('jaVerdict', JOB_VERDICTS);
  fillSelect('aeProgress', PROGRESS_OPTS);

  function headersJson(){
    const h = {'Content-Type':'application/json'};
    if (CFG.sync_token) h['X-JobRadar-Token'] = CFG.sync_token;
    return h;
  }
  async function apiReq(path, method = 'GET', body = null){
    const opts = {method, headers: headersJson()};
    if (body !== null) opts.body = JSON.stringify(body);
    const res = await fetch(apiBase + path, opts);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function updateSyncBadge(){
    const pill = document.getElementById('syncPill');
    const lbl = document.getElementById('syncLabel');
    const meta = document.getElementById('metaLine');
    const refBtn = document.getElementById('refreshStaticBtn');
    const pBadge = document.getElementById('pendingSyncBadge');
    pill.classList.remove('live','dir','offline');
    if (mode === 'live') {
      pill.classList.add('live');
      lbl.textContent = '实时同步';
      meta.textContent = '已连接本地数据库 · 每次点击即时写入 USER_SYNC.md';
      refBtn.style.display = '';
      pBadge.style.display = 'none';
    } else if (dirHandle) {
      pill.classList.add('dir');
      lbl.textContent = '目录直写';
      meta.textContent = '已绑定数据目录 · 每次点击自动直写 USER_SYNC.md 与 inbox.json';
      refBtn.style.display = 'none';
      pBadge.style.display = offlineEvents.length ? 'inline-flex' : 'none';
      pBadge.textContent = String(offlineEvents.length);
    } else {
      pill.classList.add('offline');
      lbl.textContent = offlineEvents.length ? `离线 · 待同步 ${offlineEvents.length}` : '离线可编辑';
      meta.textContent = '点击右上角状态胶囊可绑定目录直写或导出同步包 · 双击启动器开启实时直连';
      refBtn.style.display = 'none';
      pBadge.style.display = 'none';
    }
  }

  function saveOfflineCache(){
    try { localStorage.setItem(LS_KEY, JSON.stringify({events: offlineEvents, saved_at: nowStr()})); } catch(e){}
  }
  function loadOfflineCache(){
    if (offlineCacheLoaded) return;
    offlineCacheLoaded = true;
    try {
      const raw = JSON.parse(localStorage.getItem(LS_KEY) || 'null');
      if (raw && Array.isArray(raw.events) && raw.events.length) {
        const absorbed = new Set(Array.isArray(INITIAL.applied_event_ids) ? INITIAL.applied_event_ids.map(String) : []);
        const filtered = raw.events.filter(ev => ev && (!ev.event_id || !absorbed.has(String(ev.event_id))));
        offlineEvents = filtered;
        if (filtered.length !== raw.events.length) saveOfflineCache();
        if (mode !== 'live') {
          offlineEvents.forEach(ev => applyLocalEvent(ev, false));
        }
      }
    } catch(e){}
  }
  window.clearOfflineCache = () => {
    if (!confirm('确定清空浏览器中暂存的离线变更缓存吗？已导出到 inbox.json 或已同步的内容不受影响。')) return;
    offlineEvents = [];
    saveOfflineCache();
    updateSyncBadge();
    toast('已清空本地离线缓存');
  };

  function normalizeInvariants(j, statusChanged, verdictChanged){
    const appliedSet = ['已投递·等通知','笔试面试中','已通过','已报追踪'];
    if (statusChanged) {
      if (j.status === '待投递') { j.decision = '已决策·报'; j.apply_status = '未报名'; if (j.verdict === '待核实') j.verdict = '可能符合'; }
      else if (j.status === '不报考') { j.decision = '已决策·不报'; j.apply_status = '未报名'; }
      else if (appliedSet.includes(j.status)) { j.decision = '已决策·报'; j.apply_status = '已报名'; if (j.verdict === '待核实') j.verdict = '可能符合'; }
      else if (j.status === '待我决策') { j.decision = '未决策'; j.apply_status = '未报名'; if (j.verdict === '不符合') j.verdict = '可能符合'; }
      else if (j.status === '待核实') { j.decision = '未决策'; j.apply_status = '未报名'; if (j.verdict === '不符合') j.verdict = '待核实'; }
      else if (j.status === '未通过·已结束') { if (j.decision === '未决策' && j.verdict === '不符合') j.decision = '已决策·不报'; else if (j.apply_status === '已报名') j.decision = '已决策·报'; }
    }
    if (verdictChanged && j.verdict === '不符合' && j.decision === '未决策' && !statusChanged) {
      j.decision = '已决策·不报'; j.status = '不报考'; j.apply_status = '未报名';
    }
  }

  function classifyJob(j){
    const st = j.status || '', vd = j.verdict || '', dec = j.decision || '', app = j.apply_status || '';
    if (st === '未通过·已结束') return 'closed';
    if (st === '不报考' || (dec === '已决策·不报' && app !== '已报名')) return 'noapply';
    if (st === '待我决策' && vd !== '待核实') return 'decide';
    if (st === '待核实' || (st === '待我决策' && vd === '待核实')) return 'unverified';
    if (['已投递·等通知','笔试面试中','已通过','已报追踪'].includes(st) || app === '已报名') return 'active';
    if (st === '待投递' || dec === '已决策·报') return 'want';
    return 'other';
  }

  function recomputeOverviewFromJobs(){
    const jobs = state.jobs || [];
    const ov = Object.assign({}, state.overview);
    let eligible = 0, pending = 0, want = 0, active = 0, noapply = 0, unverified = 0, closed = 0;
    const pendingItems = [];
    jobs.forEach(j => {
      if (['明确符合','重点亲检','可能符合'].includes(j.verdict)) eligible++;
      const c = classifyJob(j);
      if (c === 'decide') { pending++; pendingItems.push(j); }
      else if (c === 'want') want++;
      else if (c === 'active') active++;
      else if (c === 'noapply') noapply++;
      else if (c === 'unverified') unverified++;
      else if (c === 'closed') closed++;
    });
    const tierRank = {top1:1, top2:2, top3:3};
    pendingItems.sort((a, b) => (tierRank[a.priority_tier]||9) - (tierRank[b.priority_tier]||9) || (a.deadline||'9999').localeCompare(b.deadline||'9999'));
    ov.total_jobs = jobs.length;
    ov.eligible_total = eligible;
    ov.pending_decision = pending;
    ov.want_to_apply = want;
    ov.applied_in_progress = active;
    ov.not_applying = noapply;
    ov.unverified = unverified;
    ov.closed = closed;
    ov.pending_decision_items = pendingItems;
    const tToday = todayIso();
    const excludeFocus = new Set(['不报考','未通过·已结束','已通过']);
    ov.urgent_deadlines_3d = jobs.filter(j => {
      if (excludeFocus.has(j.status) || !j.deadline) return false;
      const diff = (new Date(j.deadline + 'T00:00:00') - new Date(tToday + 'T00:00:00')) / 86400000;
      return diff >= 0 && diff <= 3;
    }).sort((a, b) => (a.deadline || '9999').localeCompare(b.deadline || '9999')).slice(0, 10);
    ov.today_new_eligible_items = jobs.filter(j => {
      if (excludeFocus.has(j.status)) return false;
      return j.first_seen_date === tToday && ['明确符合','重点亲检'].includes(j.verdict);
    }).slice(0, 10);
    ov.active_sources = (state.sources || []).filter(s => s.active).length;
    ov.total_sources = (state.sources || []).length;
    state.overview = ov;
  }

  function buildOfflineUserSyncMd(){
    const lines = [
      '# Job Radar · 人机共管实时同步文档（USER_SYNC）',
      '',
      `> 更新时间：${nowStr()} ｜ 离线待 Agent 吸收改动：${offlineEvents.length} 条`,
      '> 同步说明：此文档由浏览器直接生成；Agent 执行 `hub_cli.py brief` 或 `sync-in` 后将自动对齐并入库。',
      '',
      '## 一、最近用户实时操作记录（Agent 请优先对齐）',
      '',
    ];
    const acts = state.recent_actions.slice(0, 30);
    if (acts.length) {
      lines.push('| 时间 | 来源 | 操作 | 对象 | 状态/备注 | 同步状态 |', '|---|---|---|---|---|---|');
      acts.forEach(a => lines.push(`| ${a.ts||''} | 用户 | ${a.action||''} | ${a.summary||''} | ${a.note||'-'} | ${a.acked_by_agent?'已同步':'待Agent读取'} |`));
    } else lines.push('暂无操作记录。');
    lines.push('', '## 二、意向投递与已投追踪', '');
    state.jobs.filter(j => classifyJob(j) === 'want').forEach(j => lines.push(`- [意向投递] ${j.unit} · ${j.title}（截止：${j.deadline||'-'}）${j.note?' — '+j.note:''}`));
    state.applied_units.forEach(u => lines.push(`- [已投追踪] ${u.unit_name} · ${u.latest_progress||''}（别名：${(u.aliases||[]).join('、')||'-'}）${u.note?' — '+u.note:''}`));
    return lines.join('\n') + '\n';
  }

  function applyLocalEvent(ev, pushLog = true){
    const p = ev.payload || ev;
    if (ev.op === 'job_update' || ev.op === 'job_decide') {
      const j = state.jobs.find(x => x.job_key === p.job_key) || (p.unit && p.title ? state.jobs.find(x => x.unit === p.unit && x.title === p.title) : null);
      if (j) {
        const stCh = p.status && p.status !== j.status;
        const vdCh = p.verdict && p.verdict !== j.verdict;
        if (p.decision) { j.decision = p.decision; if (!p.status) { j.status = p.decision === '已决策·报' ? '待投递' : (p.decision === '已决策·不报' ? '不报考' : j.status); } }
        if (p.status) j.status = p.status;
        if (p.verdict) j.verdict = p.verdict;
        if (p.priority_tier) j.priority_tier = p.priority_tier;
        if (p.deadline !== undefined) j.deadline = p.deadline;
        if (p.major_requirement !== undefined) j.major_requirement = p.major_requirement;
        if (p.note !== undefined) j.note = p.note;
        normalizeInvariants(j, !!stCh || !!p.decision, !!vdCh);
        if (['已投递·等通知','笔试面试中','已通过','已报追踪'].includes(j.status) && !state.applied_units.some(u => u.unit_name === j.unit)) {
          state.applied_units.unshift({unit_key:'unit_'+uid(), unit_name:j.unit, aliases:[], applied_at:todayIso(), latest_progress:'已报名·等通知', note:j.note||''});
        }
        if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'更新岗位', summary:`${j.unit} · ${j.title}`, note:`状态→${j.status}${j.note?' | '+j.note:''}`, acked_by_agent:false});
      }
    } else if (ev.op === 'job_add') {
      const j = {
        job_key: p.job_key || ('job_' + uid()), unit: p.unit, title: p.title, source_key:'manual', source_name:'手动登记',
        source_url: p.source_url||'', first_seen_date: todayIso(), last_seen_date: todayIso(), deadline: p.deadline||'',
        status: p.status||'待我决策', verdict: p.verdict||'明确符合', inspect_tag:'', decision:'未决策', apply_status:'未报名',
        track:'general', priority_tier: p.priority_tier||'top1', major_requirement: p.major_requirement||'', reasons_json:'["手动登记"]', note: p.note||''
      };
      normalizeInvariants(j, true, false);
      state.jobs.unshift(j);
      if (['已投递·等通知','笔试面试中','已通过','已报追踪'].includes(j.status) && !state.applied_units.some(u => u.unit_name === j.unit)) {
        state.applied_units.unshift({unit_key:'unit_'+uid(), unit_name:j.unit, aliases:[], applied_at:todayIso(), latest_progress:j.status==='笔试面试中'?'笔面试中':(j.status==='已通过'?'已录用':'已报名·等通知'), note:j.note||''});
      }
      if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'手动登记岗位', summary:`${j.unit} · ${j.title}`, note:j.note||j.status, acked_by_agent:false});
    } else if (ev.op === 'job_apply' || ev.op === 'applied_add') {
      if (p.job_key) {
        const j = state.jobs.find(x => x.job_key === p.job_key) || (p.unit && p.title ? state.jobs.find(x => x.unit === p.unit && x.title === p.title) : null);
        if (j) {
          j.status='已投递·等通知'; j.decision='已决策·报'; j.apply_status='已报名';
          if (j.verdict === '待核实') j.verdict = '可能符合';
          if (!p.unit_name) p.unit_name = j.unit;
        }
      }
      const ex = state.applied_units.find(u => u.unit_name === p.unit_name);
      const aliases = Array.isArray(p.aliases) ? p.aliases : String(p.aliases||'').split(/[,，、]/).map(s=>s.trim()).filter(Boolean);
      if (ex) { ex.latest_progress = p.latest_progress || ex.latest_progress; if (aliases.length) ex.aliases = aliases; if (p.note !== undefined) ex.note = p.note; }
      else state.applied_units.unshift({unit_key:'unit_'+uid(), unit_name:p.unit_name, aliases, applied_at:todayIso(), latest_progress:p.latest_progress||'已报名·等通知', note:p.note||''});
      if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'标记已投递', summary:p.unit_name, note:p.note||p.latest_progress||'', acked_by_agent:false});
    } else if (ev.op === 'applied_update') {
      const u = state.applied_units.find(x => x.unit_key === p.unit_key || x.unit_name === p.unit_key || (p.unit_name && x.unit_name === p.unit_name));
      if (u) {
        if (p.unit_name) u.unit_name = p.unit_name;
        if (p.latest_progress) u.latest_progress = p.latest_progress;
        if (p.aliases !== undefined) u.aliases = Array.isArray(p.aliases) ? p.aliases : String(p.aliases||'').split(/[,，、]/).map(s=>s.trim()).filter(Boolean);
        if (p.note !== undefined) u.note = p.note;
        if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'更新已投进度', summary:u.unit_name, note:u.latest_progress, acked_by_agent:false});
      }
    } else if (ev.op === 'applied_delete') {
      state.applied_units = state.applied_units.filter(x => x.unit_key !== p.unit_key && x.unit_name !== p.unit_key && (!p.unit_name || x.unit_name !== p.unit_name));
      if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'移除已投单位', summary:p.unit_name||p.unit_key, note:'', acked_by_agent:false});
    } else if (ev.op === 'source_add') {
      state.sources.unshift({source_key:'src_'+uid(), name:p.name, entry_url:p.url||'', search_query:p.search_query||'', priority_tier:p.priority_tier||'top2', preferred_weapons_json:'["T1","T3"]', active:1, last_status:'待运行', consecutive_failures:0});
      if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'新增信息源', summary:p.name, note:p.url||'', acked_by_agent:false});
    } else if (ev.op === 'source_toggle') {
      const s = state.sources.find(x => x.source_key === p.source_key || (p.name && x.name === p.name));
      if (s) { s.active = p.active ? 1 : 0; if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'启停信息源', summary:s.name, note:p.active?'启用':'停用', acked_by_agent:false}); }
    } else if (ev.op === 'source_priority') {
      const s = state.sources.find(x => x.source_key === p.source_key || (p.name && x.name === p.name));
      if (s) { s.priority_tier = p.priority_tier; if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'调整源优先级', summary:s.name, note:p.priority_tier, acked_by_agent:false}); }
    } else if (ev.op === 'relay_ingest_text') {
      state.relay_tasks = state.relay_tasks.filter(x => x.source_key !== p.source_key);
      state.jobs.unshift({
        job_key:'job_'+uid(), unit:p.unit||p.source_key, title:p.title||'人工补录公告', source_key:p.source_key, source_name:p.unit||p.source_key,
        source_url:p.url||'', first_seen_date:todayIso(), last_seen_date:todayIso(), deadline:'', status:'待核实', verdict:'待核实',
        decision:'未决策', apply_status:'未报名', track:'general', priority_tier:'top2', major_requirement:(p.text||'').slice(0,100), reasons_json:'["离线补录，待Agent预筛"]', note:''
      });
      if (pushLog) state.recent_actions.unshift({ts:ev.ts||nowStr(), actor:'human', action:'人工补录正文', summary:`${p.unit||p.source_key} · ${p.title||''}`, note:'', acked_by_agent:false});
    }
    recomputeOverviewFromJobs();
    state.sync_doc_md = buildOfflineUserSyncMd();
  }

  async function writeDirSyncFiles(){
    if (!dirHandle) return false;
    try {
      const cm = await dirHandle.getDirectoryHandle('co-manage', {create:true});
      const ih = await cm.getFileHandle('inbox.json', {create:true});
      const iw = await ih.createWritable();
      await iw.write(JSON.stringify({schemaVersion:1, updated_at:nowStr(), pending_events:offlineEvents}, null, 2));
      await iw.close();
      const uh = await dirHandle.getFileHandle('USER_SYNC.md', {create:true});
      const uw = await uh.createWritable();
      await uw.write(state.sync_doc_md);
      await uw.close();
      return true;
    } catch (e) {
      dirHandle = null;
      updateSyncBadge();
      toast('目录直写失败，已降级为离线暂存：' + e.message, 3800);
      return false;
    }
  }

  async function bindDataDir(){
    if (!window.showDirectoryPicker) return toast('当前浏览器不支持目录直写，请用 Chrome/Edge 或双击启动本地服务');
    try {
      dirHandle = await window.showDirectoryPicker({mode:'readwrite'});
      state.sync_doc_md = buildOfflineUserSyncMd();
      const ok = await writeDirSyncFiles();
      updateSyncBadge();
      if (ok) toast('已绑定目录：后续操作自动写入 USER_SYNC.md 与 inbox.json');
    } catch (e) {
      if (e.name !== 'AbortError') toast('绑定取消或失败：' + e.message);
    }
  }
  window.bindDataDir = bindDataDir;

  async function downloadInbox(){
    const payload = JSON.stringify({schemaVersion:1, exported_at:nowStr(), pending_events:offlineEvents}, null, 2);
    const a = document.createElement('a');
    const objUrl = URL.createObjectURL(new Blob([payload], {type:'application/json'}));
    a.href = objUrl;
    a.download = 'inbox.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
    toast(offlineEvents.length ? `已导出 inbox.json（${offlineEvents.length} 项变更）` : '已导出同步包 inbox.json');
  }
  window.downloadInbox = downloadInbox;

  async function copySyncText(){
    const txt = offlineEvents.length
      ? `请帮我同步以下岗位中枢改动（写入 job_hub.db 并更新 USER_SYNC.md）：\n\n` + state.recent_actions.slice(0, offlineEvents.length).map(a => `- [${a.action}] ${a.summary}：${a.note||''}`).join('\n') + `\n\nJSON:\n` + JSON.stringify(offlineEvents)
      : '当前暂无新的离线改动。';
    try { await navigator.clipboard.writeText(txt); toast('已复制变更，直接发给 Agent 即可'); }
    catch { prompt('请复制以下内容发给 Agent：', txt); }
  }
  window.copySyncText = copySyncText;

  async function copySyncDoc(){
    const txt = state.sync_doc_md || '';
    try { await navigator.clipboard.writeText(txt); toast('已复制 USER_SYNC.md 全文'); }
    catch { prompt('请复制 USER_SYNC.md：', txt); }
  }
  window.copySyncDoc = copySyncDoc;

  async function dispatchAction(op, payload, liveFn, okMsg){
    if (mode === 'live') {
      try {
        await liveFn();
        await reloadAllLive();
        toast(okMsg + ' · 已同步');
      } catch (e) {
        toast('操作失败：' + e.message, 3800);
      }
      return;
    }
    const ev = {event_id: uid(), ts: nowStr(), actor:'human', op, payload};
    offlineEvents.push(ev);
    applyLocalEvent(ev, true);
    saveOfflineCache();
    renderAll();
    if (dirHandle) {
      const wrote = await writeDirSyncFiles();
      toast(wrote ? (okMsg + ' · 已写入 USER_SYNC.md') : (okMsg + ' · 目录直写失败，已暂存浏览器本地'));
    } else {
      updateSyncBadge();
      toast(okMsg + ' · 已暂存待同步');
    }
  }

  async function fetchAllJobsLive(){
    const pageSize = 200;
    let offset = 0;
    const all = [];
    while (true) {
      const res = await apiReq(`/api/jobs?limit=${pageSize}&offset=${offset}`);
      const batch = res.items || [];
      all.push(...batch);
      const total = typeof res.total === 'number' ? res.total : all.length;
      if (!batch.length || all.length >= total) break;
      offset += batch.length;
    }
    return all;
  }

  async function reloadAllLive(){
    const [ov, allJobs, auRes, srcRes, rlRes, repRes, syncRes] = await Promise.all([
      apiReq('/api/overview'),
      fetchAllJobsLive(),
      apiReq('/api/applied-units'),
      apiReq('/api/sources'),
      apiReq('/api/relay'),
      apiReq('/api/reports'),
      apiReq('/api/sync-doc'),
    ]);
    state.generated_at = nowStr();
    state.overview = ov;
    state.jobs = allJobs;
    state.applied_units = auRes.items || [];
    state.sources = srcRes.items || [];
    state.relay_tasks = rlRes.items || [];
    state.reports = repRes.reports || [];
    state.ledger = repRes.ledger || [];
    if (repRes.funnel_svg) document.getElementById('funnelBox').innerHTML = repRes.funnel_svg;
    state.sync_doc_md = syncRes.markdown || '';
    state.recent_actions = syncRes.actions || [];
    renderAll();
  }

  async function tryAutoConnectLive(){
    if (CFG.mode === 'live') {
      updateSyncBadge();
      await reloadAllLive();
      return;
    }
    // 必须先加载 localStorage 缓存，再决定是否上传待同步事件
    loadOfflineCache();
    try {
      const ac = new AbortController();
      const tm = setTimeout(() => ac.abort(), 380);
      const r = await fetch(apiBase + '/api/ping', {headers: headersJson(), signal: ac.signal});
      clearTimeout(tm);
      if (r.ok) {
        const info = await r.json();
        if (info.ok && info.token_valid !== false) {
          mode = 'live';
          updateSyncBadge();
          if (offlineEvents.length) {
            const absRes = await apiReq('/api/sync/absorb', 'POST', {events: offlineEvents});
            if (absRes && absRes.ok !== false && !(absRes.failed_count > 0)) {
              offlineEvents = [];
              saveOfflineCache();
              toast('已连接本地服务并自动同步暂存变更');
            } else {
              toast(`已连接本地服务，但有 ${(absRes && absRes.failed_count) || 0} 项离线变更同步失败，已在浏览器保留`, 4200);
            }
          }
          await reloadAllLive();
          return;
        }
      }
    } catch (e) {}
    recomputeOverviewFromJobs();
    updateSyncBadge();
    renderAll();
  }

  function switchTab(t){
    document.querySelectorAll('.tab').forEach(x => {
      const act = x.dataset.tab === t;
      x.classList.toggle('active', act);
      x.setAttribute('aria-selected', act ? 'true' : 'false');
    });
    ['home','jobs','applied','sources','relay','reports'].forEach(p => {
      document.getElementById('panel-' + p).style.display = (p === t) ? '' : 'none';
    });
  }
  document.querySelectorAll('.tab').forEach(btn => btn.addEventListener('click', () => switchTab(btn.dataset.tab)));

  const verdictBadge = v => {
    if (v === '明确符合') return '<span class="badge b-ok">明确符合</span>';
    if (v === '重点亲检') return '<span class="badge b-inspect">重点亲检</span>';
    if (v === '可能符合') return '<span class="badge b-warn">可能符合</span>';
    if (v === '不符合') return '<span class="badge b-bad">不符合</span>';
    return `<span class="badge b-muted">${esc(v)}</span>`;
  };
  const verdictDot = v => {
    const col = v === '明确符合' ? '#34c759' : (v === '重点亲检' || v === '可能符合' ? '#ff9500' : (v === '不符合' ? '#ff3b30' : '#a1a1a6'));
    return `<span class="status-inline"><span class="dot-sm" style="background:${col};"></span>${esc(v)}</span>`;
  };

  function statusDefs(ov){
    return [
      ['all','全部岗位',ov.total_jobs||0,'累计归档总量','#86868b'],
      ['eligible','符合条件',ov.eligible_total||0,'符合 / 亲检 / 待确认','#34c759'],
      ['decide','待决策',ov.pending_decision||0,'已核实待评估','#ff9500'],
      ['want','意向投递',ov.want_to_apply||0,'已定意向 · 待网申','#0071e3'],
      ['active','已投递 / 推进中',ov.applied_in_progress||0,'等通知 · 笔面试 · 追踪','#5856d6'],
      ['noapply','不报考',ov.not_applying||0,'已排除 / 暂不考虑','#a1a1a6'],
      ['unverified','待核实',ov.unverified||0,'条件或附件待补全','#c7c7cc'],
      ['closed','已完结',ov.closed||0,'流程结束 / 已截止','#c7c7cc'],
    ];
  }

  function matchSeg(j, seg){
    const c = classifyJob(j);
    if (seg === 'all') return true;
    if (seg === 'eligible') return ['明确符合','重点亲检','可能符合'].includes(j.verdict);
    return c === seg;
  }

  function jumpSeg(seg){ activeSeg = seg; page = 0; switchTab('jobs'); renderPills(); renderJobs(); }
  window.jumpSeg = jumpSeg;

  function renderHome(){
    const ov = state.overview || {};
    document.getElementById('genAt').textContent = (state.generated_at || '-').replace('T', ' ').slice(0, 19);
    document.getElementById('decideCountTitle').textContent = `${ov.pending_decision || 0} 项待评估`;
    document.getElementById('decideHint').textContent = (ov.unverified || 0) > 0
      ? `另有 ${ov.unverified} 项待核实记录，核验完成后自动转入` : '待核实队列已清空';

    const items = ov.pending_decision_items || [];
    document.getElementById('decideCards').innerHTML = items.length
      ? '<div class="decide-grid">' + items.slice(0, 12).map(j => {
          const link = safeLinkHtml(j.source_url, '查看原文 ↗');
          const dlText = j.deadline ? `截止 ${esc(j.deadline)}` : '未公布截止';
          const dlCls = isUrgent(j.deadline) ? 'dcard-dl urgent' : 'dcard-dl';
          return `<article class="dcard">
            <div class="dcard-meta-top">
              <span class="dcard-unit" title="${esc(j.unit)}">${esc(j.unit)}</span>
              <span class="${dlCls}">${dlText}</span>
            </div>
            <h4>${esc(j.title)}</h4>
            <div class="dcard-tags">
              ${verdictDot(j.verdict)}
              ${j.inspect_tag ? `<span class="badge b-inspect">${esc(j.inspect_tag)}</span>` : ''}
              <span class="badge b-muted">${esc(j.priority_tier)}</span>
            </div>
            <div class="dcard-major">${esc(j.major_requirement || '专业要求待核验')}</div>
            <div class="dcard-foot">
              <div class="dcard-actions">
                <button class="sm tint" data-act="decide-want" data-key="${esc(j.job_key)}">意向投递</button>
                <button class="sm" data-act="apply" data-key="${esc(j.job_key)}">标记已投</button>
                <button class="sm danger-ghost" data-act="decide-no" data-key="${esc(j.job_key)}">暂不报考</button>
                <button class="sm ghost" data-act="edit-job" data-key="${esc(j.job_key)}">编辑</button>
              </div>
              ${link}
            </div>
          </article>`;
        }).join('') + '</div>'
      : '<div class="empty-state">当前暂无待评估岗位。</div>';

    const tCards = [
      ['今日采集渠道', `${ov.today_crawled_sources||0} 个`, `公告 ${ov.today_announcements_seen||0} 篇 · 新增 ${ov.today_new_urls||0} 条`],
      ['今日核查岗位', ov.today_postings_reviewed||0, '当日展开核查的具体岗位'],
      ['今日新增符合', ov.today_eligible||0, '明确符合与重点亲检'],
      ['活跃监控源', `${ov.active_sources||0} / ${ov.total_sources||0}`, ov.last_crawl_date?`最近巡检 ${ov.last_crawl_date}`:'尚未运行'],
    ];
    document.getElementById('todayStats').innerHTML = tCards.map(([l,v,h]) =>
      `<div class="kpi-top"><div class="lbl">${esc(l)}</div><div class="val">${esc(v)}</div><div class="hint">${esc(h)}</div></div>`
    ).join('');

    document.getElementById('statusStats').innerHTML = statusDefs(ov).map(([seg,l,v,h,dotCol]) =>
      `<div class="stat-cell" role="button" tabindex="0" data-seg="${seg}">
        <div class="stat-cell-head"><span class="dot-sm" style="background:${dotCol};"></span>${esc(l)}</div>
        <div class="val">${esc(v)}</div>
        <div class="hint">${esc(h)}</div>
      </div>`
    ).join('');
    document.querySelectorAll('.stat-cell[data-seg]').forEach(el => {
      el.addEventListener('click', () => jumpSeg(el.dataset.seg));
      el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); jumpSeg(el.dataset.seg); } });
    });

    const focus = [];
    const seenFocus = new Set();
    (ov.urgent_deadlines_3d || []).forEach(j => { if (!seenFocus.has(j.job_key)) { seenFocus.add(j.job_key); focus.push(['临期', j]); } });
    (ov.today_new_eligible_items || []).forEach(j => { if (!seenFocus.has(j.job_key)) { seenFocus.add(j.job_key); focus.push(['新增', j]); } });
    document.getElementById('homeFocusList').innerHTML = focus.slice(0, 6).map(([k, j]) => {
      const live = state.jobs.find(x => x.job_key === j.job_key) || j;
      const bCls = k === '临期' ? 'b-bad' : 'b-ok';
      return `<div class="focus-row">
        <div class="focus-main">
          <div class="focus-line1">
            <span class="badge ${bCls}">${k}</span>
            <span class="focus-title" title="${esc(live.unit)} · ${esc(live.title)}">${esc(live.unit)} · ${esc(live.title)}</span>
          </div>
          <div class="focus-sub">
            <span>${esc(live.verdict)}</span>
            ${live.deadline ? `<span>截止 ${esc(live.deadline)}</span>` : ''}
            ${safeLinkHtml(live.source_url, '原文 ↗')}
          </div>
        </div>
        <div class="focus-acts">
          <button class="sm tint" data-act="decide-want" data-key="${esc(live.job_key)}">意向</button>
          <button class="sm ghost" data-act="edit-job" data-key="${esc(live.job_key)}">编辑</button>
        </div>
      </div>`;
    }).join('') || '<div class="empty-state">暂无重点动态或临期提醒</div>';
  }

  function renderPills(){
    document.getElementById('segPills').innerHTML = statusDefs(state.overview || {}).map(([k,l,v]) =>
      `<button class="pill ${activeSeg===k?'active':''}" onclick="jumpSeg('${k}')">${esc(l)} (${esc(v)})</button>`
    ).join('');
  }

  function renderJobs(){
    const q = (document.getElementById('fQuery').value || '').trim().toLowerCase();
    const fv = document.getElementById('fVerdict').value;
    const ft = document.getElementById('fTrack').value;
    const sort = document.getElementById('fSort').value;
    const size = parseInt(document.getElementById('fPageSize').value, 10) || 20;
    const filtered = (state.jobs || []).filter(j => {
      if (!matchSeg(j, activeSeg)) return false;
      if (fv && j.verdict !== fv) return false;
      if (ft && j.track !== ft) return false;
      if (q && ![j.unit, j.title, j.major_requirement, j.note, j.source_name].join(' ').toLowerCase().includes(q)) return false;
      return true;
    });
    filtered.sort((a, b) => {
      if (sort === 'deadline_asc') return (a.deadline||'9999-99-99').localeCompare(b.deadline||'9999-99-99');
      if (sort === 'seen_desc') return String(b.first_seen_date||'').localeCompare(String(a.first_seen_date||''));
      return (STATUS_RANK[a.status]??9) - (STATUS_RANK[b.status]??9);
    });
    const maxPage = Math.max(0, Math.ceil(filtered.length / size) - 1);
    if (page > maxPage) page = maxPage;
    const slice = filtered.slice(page * size, (page + 1) * size);
    document.getElementById('jobsBody').innerHTML = slice.map(j => {
      let reasons = [];
      try { reasons = JSON.parse(j.reasons_json || '[]'); } catch(e){}
      const opts = JOB_STATUSES.map(st => `<option value="${esc(st)}" ${j.status===st?'selected':''}>${esc(st)}</option>`).join('');
      return `<tr${j.status==='不报考'?' class="muted-row"':''}>
        <td><strong>${esc(j.unit)}</strong><div style="margin-top:2px;">${esc(j.title)}</div><div class="detail-sub">${esc(j.source_name)}${safeHref(j.source_url)?` · <a href="${safeHref(j.source_url)}" target="_blank" rel="noopener">原文 ↗</a>`:''}</div></td>
        <td>${verdictBadge(j.verdict)}<div style="margin-top:4px;"><span class="badge b-muted">${esc(j.priority_tier)}</span></div></td>
        <td><select class="inline-sel" data-act="job-status" data-key="${esc(j.job_key)}">${opts}</select><div class="detail-sub">${esc(j.decision)} / ${esc(j.apply_status)}</div></td>
        <td><div>${esc(j.major_requirement||'待核验')}</div><div class="detail-sub">${esc(reasons.slice(0,2).join(' · '))}${j.note?`<br/>备注：${esc(j.note)}`:''}</div></td>
        <td style="white-space:nowrap;font-variant-numeric:tabular-nums;">${esc(j.deadline||'-')}</td>
        <td><div class="act-group">
          <button class="sm tint" data-act="decide-want" data-key="${esc(j.job_key)}">意向</button>
          ${j.status==='待投递'?`<button class="sm ghost" data-act="copy-apply" data-key="${esc(j.job_key)}" title="复制给 Muse / Agent 的安全网申指令">投递</button>`:''}
          <button class="sm" data-act="apply" data-key="${esc(j.job_key)}">已投</button>
          <button class="sm danger-ghost" data-act="decide-no" data-key="${esc(j.job_key)}">不报</button>
          <button class="sm ghost" data-act="edit-job" data-key="${esc(j.job_key)}">编辑</button>
        </div></td>
      </tr>`;
    }).join('') || '<tr><td colspan="6" style="text-align:center;color:#86868b;padding:28px;">暂无匹配记录</td></tr>';
    document.getElementById('jobsMeta').textContent = `共 ${filtered.length} 条记录 · 第 ${page+1} / ${maxPage+1} 页`;
    document.getElementById('prevBtn').disabled = page <= 0;
    document.getElementById('nextBtn').disabled = page >= maxPage;
  }

  function renderApplied(){
    document.getElementById('appliedBody').innerHTML = (state.applied_units || []).map(u => {
      const pOpts = PROGRESS_OPTS.slice();
      if (u.latest_progress && !pOpts.includes(u.latest_progress)) pOpts.unshift(u.latest_progress);
      const selHtml = pOpts.map(p => `<option value="${esc(p)}" ${u.latest_progress===p?'selected':''}>${esc(p)}</option>`).join('');
      return `<tr>
        <td><strong>${esc(u.unit_name)}</strong></td>
        <td style="color:var(--sub);">${esc((u.aliases||[]).join('、')||'-')}</td>
        <td style="white-space:nowrap;font-variant-numeric:tabular-nums;color:var(--sub);">${esc(u.applied_at||'-')}</td>
        <td><select class="inline-sel" data-act="au-progress" data-key="${esc(u.unit_key)}">${selHtml}</select></td>
        <td style="color:var(--sub);">${esc(u.note||'-')}</td>
        <td><div class="act-group">
          <button class="sm ghost" data-act="edit-au" data-key="${esc(u.unit_key)}">编辑</button>
          <button class="sm danger-ghost" data-act="delete-au" data-key="${esc(u.unit_key)}">移除</button>
        </div></td>
      </tr>`;
    }).join('') || '<tr><td colspan="6" style="text-align:center;color:#86868b;padding:28px;">暂未登记已投递单位</td></tr>';
  }

  function renderSources(){
    document.getElementById('probeBtn').style.display = mode === 'live' ? '' : 'none';
    document.getElementById('srcBody').innerHTML = (state.sources || []).map(s => {
      const st = s.last_status || '待运行';
      const cls = (st==='ok'||st==='empty') ? 'b-ok' : (st==='待运行'?'b-muted':'b-bad');
      const pOpts = ['top1','top2','top3'].map(t => `<option value="${t}" ${s.priority_tier===t?'selected':''}>${t}</option>`).join('');
      return `<tr>
        <td><strong>${esc(s.name)}</strong></td>
        <td style="font-size:12px;">${safeHref(s.entry_url)?`<a href="${safeHref(s.entry_url)}" target="_blank" rel="noopener">${esc(s.entry_url)}</a>`:esc(s.entry_url||s.search_query||'-')}</td>
        <td><select class="inline-sel" data-act="src-priority" data-key="${esc(s.source_key)}">${pOpts}</select></td>
        <td style="font-size:12px;color:var(--sub);">${esc(s.preferred_weapons_json||'["T1","T3"]')}</td>
        <td><span class="badge ${cls}">${esc(st)}</span> ${s.active?'':'<span class="badge b-muted">已停用</span>'}</td>
        <td style="font-variant-numeric:tabular-nums;">${esc(s.consecutive_failures||0)}</td>
        <td><button class="sm ${s.active?'danger-ghost':'tint'}" data-act="src-toggle" data-key="${esc(s.source_key)}">${s.active?'停用':'启用'}</button></td>
      </tr>`;
    }).join('');
  }

  function renderRelay(){
    const items = state.relay_tasks || [];
    document.getElementById('relayTabBtn').textContent = items.length ? `待人工复核 (${items.length})` : '待人工复核';
    document.getElementById('relayBody').innerHTML = items.map(r => `<tr>
      <td><span class="badge b-muted">${esc(r.priority_tier)}</span></td>
      <td><strong>${esc(r.name)}</strong></td>
      <td><span class="badge b-warn">${esc(r.last_status)}</span></td>
      <td style="font-size:12px;">${safeHref(r.entry_url)?`<a href="${safeHref(r.entry_url)}" target="_blank" rel="noopener">${esc(r.entry_url)}</a>`:esc(r.entry_url||r.search_query||'-')}</td>
      <td style="font-size:12px;color:var(--sub);">${esc(r.last_error||'需人工补录正文')}</td>
      <td><button class="sm tint" data-act="open-relay" data-key="${esc(r.source_key)}">粘贴补录</button></td>
    </tr>`).join('') || '<tr><td colspan="6" style="text-align:center;color:#86868b;padding:28px;">当前无待人工复核渠道。</td></tr>';
  }

  function renderReports(){
    document.getElementById('inlineSyncDoc').textContent = state.sync_doc_md || '暂无同步记录。';
    document.getElementById('modalSyncDoc').textContent = state.sync_doc_md || '暂无同步记录。';
    const reps = state.reports || [];
    const sel = document.getElementById('reportSelect');
    sel.innerHTML = reps.map((r,i)=>`<option value="${i}">${esc(r.date)} [${esc(r.shift)}] ${r.verify_passed?'核对通过':'存在遗留项'}</option>`).join('') || '<option>暂无历史摘要</option>';
    sel.onchange = () => { const r = reps[parseInt(sel.value,10)||0]; document.getElementById('reportBody').textContent = r ? (r.markdown_text || r.summary_json) : '尚无巡检归档'; };
    sel.onchange();
    document.getElementById('ledgerBody').innerHTML = (state.ledger || []).slice(0, 100).map(l => `<tr>
      <td style="white-space:nowrap;font-variant-numeric:tabular-nums;">${esc(l.date)} / ${esc(l.shift)}</td>
      <td>${esc(l.source_name)}</td><td>${esc(l.weapon_used)}</td>
      <td>${esc(l.disposition)}</td>
      <td style="font-variant-numeric:tabular-nums;">${esc(l.announcements_seen)} / ${esc(l.new_urls_count)}</td>
      <td style="font-variant-numeric:tabular-nums;">${esc(l.raw_postings_scanned)} / ${esc((l.matched_count||0)+(l.inspect_count||0))}</td>
      <td style="font-size:12px;color:var(--sub);">${esc(l.error||'ok')}</td>
    </tr>`).join('') || '<tr><td colspan="7" style="text-align:center;color:#86868b;padding:28px;">暂无流水记录</td></tr>';
  }

  function renderAll(){ renderHome(); renderPills(); renderJobs(); renderApplied(); renderSources(); renderRelay(); renderReports(); updateSyncBadge(); }

  function confirmResetAppliedIfNeeded(key, nextStatus, nextDecision){
    const j = state.jobs.find(x => x.job_key === key);
    if (!j || j.apply_status !== '已报名') return {allowed:true, confirm_reset_applied:false};
    if (nextStatus === '不报考' || nextDecision === '已决策·不报') {
      const ok = confirm('该岗位已标记「已报名」，改为「不报考」将撤销报名标记。若招聘流程已结束，建议选择「未通过·已结束」。仍要改为「不报考」吗？');
      return {allowed:ok, confirm_reset_applied:ok};
    }
    if (nextStatus === '待投递' || nextStatus === '待我决策' || nextStatus === '待核实' || nextDecision === '已决策·报') {
      const ok = confirm('该岗位已标记「已报名」，改为非已报状态将撤销已报名标记。确定回退吗？');
      return {allowed:ok, confirm_reset_applied:ok};
    }
    return {allowed:true, confirm_reset_applied:false};
  }

  // 动作函数挂到 window 供按钮调用
  window.decideJob = (key, decision) => {
    const j = state.jobs.find(x => x.job_key === key);
    const chk = confirmResetAppliedIfNeeded(key, decision === '已决策·不报' ? '不报考' : (decision === '已决策·报' ? '待投递' : ''), decision);
    if (!chk.allowed) return;
    const body = {decision};
    if (chk.confirm_reset_applied) body.confirm_reset_applied = true;
    const offPayload = {job_key:key, ...body, ...(j ? {unit:j.unit, title:j.title} : {})};
    return dispatchAction('job_decide', offPayload, () => apiReq('/api/jobs/'+encodeURIComponent(key)+'/decide', 'POST', body), '已更新决策：'+decision);
  };
  window.changeJobStatus = (key, status) => {
    const j = state.jobs.find(x => x.job_key === key);
    const chk = confirmResetAppliedIfNeeded(key, status, '');
    if (!chk.allowed) { renderJobs(); return; }
    const body = {status};
    if (chk.confirm_reset_applied) body.confirm_reset_applied = true;
    const offPayload = {job_key:key, ...body, ...(j ? {unit:j.unit, title:j.title} : {})};
    return dispatchAction('job_update', offPayload, () => apiReq('/api/jobs/'+encodeURIComponent(key)+'/update', 'POST', body), '已切换状态：'+status);
  };
  window.markApplied = (key, unit) => {
    const j = state.jobs.find(x => x.job_key === key);
    return dispatchAction('job_apply', {job_key:key, unit_name:unit, ...(j ? {unit:j.unit, title:j.title} : {})}, () => apiReq('/api/applied-units', 'POST', {job_key:key, unit_name:unit}), '已标记投递：'+unit);
  };

  window.openEditJob = key => {
    const j = state.jobs.find(x => x.job_key === key);
    if (!j) return;
    editJobKey = key;
    document.getElementById('jeHeading').textContent = `编辑：${j.unit} · ${j.title}`;
    document.getElementById('jeStatus').value = j.status;
    document.getElementById('jeVerdict').value = j.verdict;
    document.getElementById('jePriority').value = j.priority_tier || 'top2';
    document.getElementById('jeDeadline').value = j.deadline || '';
    document.getElementById('jeMajor').value = j.major_requirement || '';
    document.getElementById('jeNote').value = j.note || '';
    document.getElementById('jobEditModal').classList.add('open');
  };
  window.saveJobEdit = async () => {
    const j = state.jobs.find(x => x.job_key === editJobKey);
    const nextStatus = document.getElementById('jeStatus').value;
    const chk = confirmResetAppliedIfNeeded(editJobKey, nextStatus, '');
    if (!chk.allowed) return;
    const payload = {
      job_key: editJobKey,
      ...(j ? {unit: j.unit, title: j.title} : {}),
      status: nextStatus,
      verdict: document.getElementById('jeVerdict').value,
      priority_tier: document.getElementById('jePriority').value,
      deadline: document.getElementById('jeDeadline').value.trim(),
      major_requirement: document.getElementById('jeMajor').value.trim(),
      note: document.getElementById('jeNote').value.trim(),
    };
    if (chk.confirm_reset_applied) payload.confirm_reset_applied = true;
    closeModal('jobEditModal');
    await dispatchAction('job_update', payload, () => apiReq('/api/jobs/'+encodeURIComponent(editJobKey)+'/update', 'POST', payload), '岗位信息已保存');
  };

  window.openAddJobModal = () => {
    ['jaUnit','jaTitle','jaDeadline','jaUrl','jaMajor','jaNote'].forEach(id => document.getElementById(id).value = '');
    document.getElementById('jaStatus').value = '待我决策';
    document.getElementById('jaVerdict').value = '明确符合';
    document.getElementById('jaPriority').value = 'top1';
    document.getElementById('jobAddModal').classList.add('open');
  };
  window.submitAddJob = async () => {
    const unit = document.getElementById('jaUnit').value.trim();
    const title = document.getElementById('jaTitle').value.trim();
    if (!unit || !title) return toast('请填写单位名称与岗位名称');
    const payload = {
      unit, title,
      status: document.getElementById('jaStatus').value,
      verdict: document.getElementById('jaVerdict').value,
      priority_tier: document.getElementById('jaPriority').value,
      deadline: document.getElementById('jaDeadline').value.trim(),
      source_url: document.getElementById('jaUrl').value.trim(),
      major_requirement: document.getElementById('jaMajor').value.trim(),
      note: document.getElementById('jaNote').value.trim(),
    };
    closeModal('jobAddModal');
    await dispatchAction('job_add', payload, () => apiReq('/api/jobs', 'POST', payload), '已登记岗位：'+unit);
  };

  window.addAppliedUnit = async () => {
    const unit_name = document.getElementById('auName').value.trim();
    if (!unit_name) return toast('请输入单位名称');
    const aliases = document.getElementById('auAliases').value.split(/[,，、]/).map(s=>s.trim()).filter(Boolean);
    const latest_progress = document.getElementById('auProgress').value;
    const note = document.getElementById('auNote').value.trim();
    document.getElementById('auName').value=''; document.getElementById('auAliases').value=''; document.getElementById('auNote').value='';
    await dispatchAction('applied_add', {unit_name, aliases, latest_progress, note}, () => apiReq('/api/applied-units', 'POST', {unit_name, aliases, latest_progress, note}), '已登记已投单位：'+unit_name);
  };
  window.changeAuProgress = (key, latest_progress) => {
    const u = state.applied_units.find(x => x.unit_key === key);
    return dispatchAction('applied_update', {unit_key:key, ...(u ? {unit_name:u.unit_name} : {}), latest_progress}, () => apiReq('/api/applied-units/'+encodeURIComponent(key)+'/update', 'POST', {latest_progress}), '已更新进度：'+latest_progress);
  };
  window.openEditAu = key => {
    const u = state.applied_units.find(x => x.unit_key === key);
    if (!u) return;
    editAuKey = key;
    document.getElementById('aeHeading').textContent = `编辑已投单位：${u.unit_name}`;
    document.getElementById('aeName').value = u.unit_name;
    const opts = PROGRESS_OPTS.slice();
    if (u.latest_progress && !opts.includes(u.latest_progress)) opts.unshift(u.latest_progress);
    fillSelect('aeProgress', opts);
    document.getElementById('aeProgress').value = u.latest_progress || PROGRESS_OPTS[0];
    document.getElementById('aeAliases').value = (u.aliases||[]).join(', ');
    document.getElementById('aeNote').value = u.note || '';
    document.getElementById('auEditModal').classList.add('open');
  };
  window.saveAuEdit = async () => {
    const prev = state.applied_units.find(x => x.unit_key === editAuKey);
    const payload = {
      unit_key: editAuKey,
      old_unit_name: prev ? prev.unit_name : '',
      unit_name: document.getElementById('aeName').value.trim(),
      latest_progress: document.getElementById('aeProgress').value,
      aliases: document.getElementById('aeAliases').value.split(/[,，、]/).map(s=>s.trim()).filter(Boolean),
      note: document.getElementById('aeNote').value.trim(),
    };
    closeModal('auEditModal');
    await dispatchAction('applied_update', payload, () => apiReq('/api/applied-units/'+encodeURIComponent(editAuKey)+'/update', 'POST', payload), '已投单位信息已更新');
  };
  window.deleteAu = (key, name) => {
    if (!confirm(`确定移除已投追踪单位「${name}」吗？`)) return;
    dispatchAction('applied_delete', {unit_key:key, unit_name:name}, () => apiReq('/api/applied-units/'+encodeURIComponent(key)+'/delete', 'POST', {}), '已移除单位：'+name);
  };

  window.probeSource = async () => {
    const url = document.getElementById('sUrl').value.trim();
    if (!url) return toast('请先输入网址');
    document.getElementById('probeHint').textContent = '正在探测连通性...';
    try {
      const r = await apiReq('/api/sources/probe', 'POST', {url});
      document.getElementById('probeHint').textContent = r.reachable
        ? `可达 (HTTP ${r.status_code}) · 标题: ${r.page_title||'-'} · 推荐阶次: ${(r.recommended_weapons||[]).join('/')}`
        : `暂不可直连: ${r.error||'未知原因'}（仍可添加）`;
    } catch (e) { document.getElementById('probeHint').textContent = '探测失败：' + e.message; }
  };
  window.addSource = async () => {
    const name = document.getElementById('sName').value.trim();
    const url = document.getElementById('sUrl').value.trim();
    const priority_tier = document.getElementById('sTier').value;
    if (!name || !url) return toast('请填写名称与网址');
    document.getElementById('sName').value=''; document.getElementById('sUrl').value=''; document.getElementById('probeHint').textContent='';
    await dispatchAction('source_add', {name, url, priority_tier}, () => apiReq('/api/sources', 'POST', {name, url, priority_tier}), '已添加信息源：'+name);
  };
  window.toggleSrc = (key, active) => {
    const s = state.sources.find(x => x.source_key === key);
    return dispatchAction('source_toggle', {source_key:key, ...(s ? {name:s.name} : {}), active}, () => apiReq('/api/sources/'+encodeURIComponent(key)+'/toggle', 'POST', {active}), active?'已启用信息源':'已停用信息源');
  };
  window.changeSourcePriority = (key, priority_tier) => {
    const s = state.sources.find(x => x.source_key === key);
    return dispatchAction('source_priority', {source_key:key, ...(s ? {name:s.name} : {}), priority_tier}, () => apiReq('/api/sources/'+encodeURIComponent(key)+'/priority', 'POST', {priority_tier}), '已调整优先级：'+priority_tier);
  };

  window.openRelayModal = (skey, sname, url) => {
    relaySourceKey = skey;
    document.getElementById('rlHeading').textContent = `补录公告正文：${sname}`;
    document.getElementById('rlUnit').value = sname;
    document.getElementById('rlTitle').value = '';
    document.getElementById('rlUrl').value = url || '';
    document.getElementById('rlText').value = '';
    document.getElementById('relayModal').classList.add('open');
  };
  window.submitRelayText = async () => {
    const text = document.getElementById('rlText').value.trim();
    if (!text) return toast('请粘贴公告正文');
    const payload = {
      source_key: relaySourceKey,
      unit: document.getElementById('rlUnit').value.trim(),
      title: document.getElementById('rlTitle').value.trim() || '人工补录公告',
      url: document.getElementById('rlUrl').value.trim(),
      text,
    };
    closeModal('relayModal');
    await dispatchAction('relay_ingest_text', payload, () => apiReq('/api/relay/ingest-text', 'POST', payload), '已补录并预筛入库');
  };

  window.openSyncDocModal = () => {
    document.getElementById('modalBindBtn').style.display = (mode !== 'live' && window.showDirectoryPicker) ? '' : 'none';
    document.getElementById('modalSyncDoc').textContent = state.sync_doc_md || '暂无同步记录。';
    document.getElementById('syncDocModal').classList.add('open');
  };
  window.refreshStatic = async () => {
    const r = await apiReq('/api/refresh-dashboard', 'POST', {});
    toast('已刷新离线看板：' + (r.dashboard_path||''));
  };
  window.copyEditJobApplyPrompt = () => copyApplyPrompt(editJobKey);
  window.copyApplyPrompt = async key => {
    const j = state.jobs.find(x => x.job_key === key);
    if (!j) return;
    const url = safeHref(j.source_url) ? j.source_url : '';
    const txt = `请帮我准备投递「${j.unit} · ${j.title}」（job_key: ${j.job_key}）。${url ? '官方链接：' + url + '。' : ''}请先核对是否过期或已报过名，再根据 JD 给我 L2 简历微调建议和开放题草稿，并用你的安全浏览器打开官方页面填写已授权信息；遇登录、验证码或身份证号/手机号等 L3 字段立即停下让我接管浏览器（Take over / Take control of the browser）亲自填写，严禁自动点击最终提交（Always Ask / Auto-Review 人工终审），填完发我核对摘要终审。`;
    try { await navigator.clipboard.writeText(txt); toast('已复制安全投递指令，发给 Dots / Muse / Manus 等任意 Personal Agent 即可'); }
    catch { prompt('请复制以下安全投递指令发给你的 Personal Agent：', txt); }
  };

  window.exportCsv = () => {
    if (mode === 'live') { window.open('/api/export?format=csv', '_blank'); return; }
    const cols = ['job_key','unit','title','priority_tier','verdict','status','decision','apply_status','deadline','major_requirement','source_name','source_url','note'];
    const safeCell = v => {
      let s = String(v ?? '');
      if (/^\s*[=+\-@\t\r]/.test(s) || /^[\r\n]/.test(s)) s = "'" + s;
      return `"${s.replace(/"/g, '""')}"`;
    };
    const csv = '\ufeff' + [cols.join(',')].concat(state.jobs.map(j => cols.map(c => safeCell(j[c])).join(','))).join('\n');
    const a = document.createElement('a');
    const objUrl = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}));
    a.href = objUrl;
    a.download = 'jobs_export.csv'; a.click();
    setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
    toast('已导出 jobs_export.csv');
  };

  // 统一事件委托，彻底杜绝内联 onclick/onchange 字符串单引号逃逸 XSS
  document.addEventListener('click', e => {
    const btn = e.target.closest('[data-act]');
    if (!btn) return;
    const act = btn.dataset.act;
    const key = btn.dataset.key || '';
    if (act === 'decide-want') decideJob(key, '已决策·报');
    else if (act === 'decide-no') decideJob(key, '已决策·不报');
    else if (act === 'apply') {
      const j = state.jobs.find(x => x.job_key === key);
      markApplied(key, j ? j.unit : '');
    } else if (act === 'copy-apply') copyApplyPrompt(key);
    else if (act === 'edit-job') openEditJob(key);
    else if (act === 'edit-au') openEditAu(key);
    else if (act === 'delete-au') {
      const u = state.applied_units.find(x => x.unit_key === key);
      deleteAu(key, u ? u.unit_name : key);
    } else if (act === 'src-toggle') {
      const s = state.sources.find(x => x.source_key === key);
      if (s) toggleSrc(key, !s.active);
    } else if (act === 'open-relay') {
      const r = state.relay_tasks.find(x => x.source_key === key);
      if (r) openRelayModal(r.source_key, r.name, r.entry_url || '');
    }
  });
  document.addEventListener('change', e => {
    const sel = e.target.closest('select[data-act]');
    if (!sel) return;
    const act = sel.dataset.act;
    const key = sel.dataset.key || '';
    if (act === 'job-status') changeJobStatus(key, sel.value);
    else if (act === 'au-progress') changeAuProgress(key, sel.value);
    else if (act === 'src-priority') changeSourcePriority(key, sel.value);
  });

  ['fQuery','fVerdict','fTrack','fSort','fPageSize'].forEach(id => {
    document.getElementById(id).addEventListener('input', () => { page = 0; renderJobs(); });
  });
  document.getElementById('prevBtn').onclick = () => { if (page > 0) { page--; renderJobs(); } };
  document.getElementById('nextBtn').onclick = () => { page++; renderJobs(); };

  renderAll();
  tryAutoConnectLive();
})();
</script>
</body>
</html>
"""


def render_hub_html(
    *,
    mode: str,
    initial_payload: Optional[Dict[str, Any]],
    funnel_svg: str,
    sync_token: str,
    default_port: int = 8765,
) -> str:
    cfg = {
        "mode": "live" if mode == "live" else "static",
        "sync_token": sync_token,
        "default_port": int(default_port),
    }
    payload_obj = initial_payload or {}
    repl = {
        "FUNNEL_SVG": funnel_svg,
        "CONFIG_JSON": _safe_json_for_script(cfg),
        "PAYLOAD_JSON": _safe_json_for_script(payload_obj),
    }
    return re.sub(
        r"__(FUNNEL_SVG|CONFIG_JSON|PAYLOAD_JSON)__",
        lambda m: repl[m.group(1)],
        _UNIFIED_HTML_TEMPLATE,
    )


def extract_css_block() -> str:
    """精确提取 Apple HIG 内置样式表（不含 <style> 标签），供 React/Vite/Vue 空间直接复用。"""
    m = re.search(r"<style>(.*?)</style>", _UNIFIED_HTML_TEMPLATE, re.S | re.I)
    if not m:
        raise RuntimeError("未在 ui_builder 模板中找到 <style> 样式块")
    return m.group(1).strip() + "\n"


def export_space_html(
    data_dir: Optional[Any] = None,
    *,
    mode: str = "live",
    default_port: int = 8765,
) -> str:
    """导出完整 6 标签 Apple HIG 空间 HTML，供各类 Personal Agent 直接挂载复用（严禁重写）。"""
    from pathlib import Path

    payload: Dict[str, Any] = {
        "generated_at": "",
        "overview": {},
        "jobs": [],
        "sources": [],
        "applied_units": [],
        "ledger": [],
        "reports": [],
        "daily_funnel": [],
        "relay_tasks": [],
        "sync_doc_md": "",
        "recent_actions": [],
        "applied_event_ids": [],
    }
    sync_token = ""
    if data_dir is not None:
        dd = Path(data_dir).expanduser().resolve()
        if (dd / "data" / "job_hub.db").is_file():
            import sys as _sys
            sdir = str(Path(__file__).resolve().parent)
            if sdir not in _sys.path:
                _sys.path.insert(0, sdir)
            import co_manage
            import common
            import render_report

            conn = common.connect_db(dd)
            try:
                payload = render_report._collect_dashboard_payload(conn, dd)
            finally:
                conn.close()
            sync_token = co_manage.get_or_create_sync_token(dd)
    funnel_svg = build_funnel_svg(payload.get("daily_funnel") or [])
    return render_hub_html(
        mode="live" if mode == "live" else "static",
        initial_payload=payload,
        funnel_svg=funnel_svg,
        sync_token=sync_token,
        default_port=default_port,
    )


def main() -> int:
    import argparse
    import sys as _sys
    from pathlib import Path

    sdir = str(Path(__file__).resolve().parent)
    if sdir not in _sys.path:
        _sys.path.insert(0, sdir)
    from common import configure_utf8_stdio

    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Job Radar 统一 Apple HIG 前端直接导出工具（供空间直接复用）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_space = sub.add_parser("export-space", help="导出完整 6 标签全交互 HTML")
    p_space.add_argument("--data-dir", type=Path, default=None, help="可选：已初始化工作区目录（存在 DB 时预填充数据）")
    p_space.add_argument("--mode", choices=["live", "static"], default="live", help="live 对接 /api/*；static 离线双模式")
    p_space.add_argument("--port", type=int, default=8765)
    p_space.add_argument("--out", type=Path, default=None, help="输出 HTML 文件路径（留空打印至 stdout）")

    p_css = sub.add_parser("export-css", help="仅导出 Apple HIG 原版 CSS 供 React/Vue 空间直接引入")
    p_css.add_argument("--out", type=Path, default=None, help="输出 CSS 文件路径（留空打印至 stdout）")

    args = parser.parse_args()
    if args.cmd == "export-css":
        css = extract_css_block()
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(css, encoding="utf-8")
            print(json.dumps({"ok": True, "css_path": str(args.out), "bytes": len(css.encode("utf-8"))}, ensure_ascii=False))
        else:
            _sys.stdout.write(css)
        return 0

    out_html = export_space_html(args.data_dir, mode=args.mode, default_port=args.port)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(out_html, encoding="utf-8")
        print(json.dumps({"ok": True, "html_path": str(args.out), "bytes": len(out_html.encode("utf-8"))}, ensure_ascii=False))
    else:
        _sys.stdout.write(out_html)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
