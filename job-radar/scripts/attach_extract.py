#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
attach_extract.py — 招聘附件确定性结构化提取（跨平台零依赖兜底）。

原则：只负责无失真抽取表格与正文，不做任何通过/淘汰判定，专业原文、学历、人数、备注完整保留。
零依赖兼容兜底：
  .xlsx：优先 openpyxl，缺库自动降级标准库 zipfile + xml.etree；
  .docx：优先 python-docx，缺库自动降级标准库 zipfile + xml.etree；
  .pdf ：依次 pdfplumber → pypdf → pdftotext -layout；扫描图 PDF（提取字数 < 30）标记 needs_ocr: true。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import configure_utf8_stdio

NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

DEFAULT_MAX_BYTES = 50 * 1024 * 1024
MAX_UNCOMPRESSED_ZIP_BYTES = 100 * 1024 * 1024


def _col_ref_to_idx(ref: str) -> int:
    m = re.match(r"([A-Za-z]+)", ref or "")
    if not m:
        return -1
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _check_zip_safety(zf: zipfile.ZipFile, max_uncompressed: int = MAX_UNCOMPRESSED_ZIP_BYTES) -> None:
    infos = zf.infolist()
    total_size = sum(info.file_size for info in infos)
    total_comp = sum(info.compress_size for info in infos)
    if total_size > max_uncompressed:
        raise ValueError(f"zip_bomb_guard: 解压总大小 {total_size} 超过上限 {max_uncompressed}")
    if total_size > 5 * 1024 * 1024 and total_comp > 0 and (total_size / total_comp) > 100:
        raise ValueError(f"zip_bomb_guard: 整体异常压缩比 {total_size / total_comp:.1f}:1")
    for info in infos:
        if info.compress_size > 0 and info.file_size > 64 * 1024 and (info.file_size / info.compress_size) > 100:
            raise ValueError(f"zip_bomb_guard: 异常压缩比 {info.filename}")


def _xlsx_via_openpyxl(path: Path, max_rows: int) -> Dict[str, Any]:
    import openpyxl  # type: ignore
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets = []
    for ws in wb.worksheets:
        rows: List[List[str]] = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= max_rows:
                break
            rows.append(["" if c is None else str(c) for c in row])
        sheets.append({"name": ws.title, "rows": rows})
    wb.close()
    return {"engine": "openpyxl", "sheets": sheets}


def _xlsx_via_stdlib(path: Path, max_rows: int) -> Dict[str, Any]:
    with zipfile.ZipFile(path) as zf:
        _check_zip_safety(zf)
        names = set(zf.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("main:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['main']}}}t")))
        sheet_files: List[Tuple[str, str]] = []
        if "xl/workbook.xml" in names:
            wb = ET.fromstring(zf.read("xl/workbook.xml"))
            rels: Dict[str, str] = {}
            if "xl/_rels/workbook.xml.rels" in names:
                rroot = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                for rel in rroot.findall("rel:Relationship", NS):
                    rels[rel.get("Id") or ""] = rel.get("Target") or ""
            for sh in wb.iter(f"{{{NS['main']}}}sheet"):
                rid = sh.get(f"{{{NS['r']}}}id") or ""
                target = rels.get(rid, "")
                if target:
                    if target.startswith("/"):
                        norm_target = posixpath.normpath(target.lstrip("/"))
                    else:
                        norm_target = posixpath.normpath(posixpath.join("xl", target))
                    sheet_files.append((sh.get("name") or "Sheet", norm_target))
        if not sheet_files:
            sheet_files = [(n, n) for n in sorted(names) if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]
        sheets = []
        for sheet_name, target in sheet_files:
            if target not in names:
                continue
            root = ET.fromstring(zf.read(target))
            rows: List[List[str]] = []
            for row_el in root.iter(f"{{{NS['main']}}}row"):
                if len(rows) >= max_rows:
                    break
                cells: List[str] = []
                for c in row_el.findall(f"{{{NS['main']}}}c"):
                    col_idx = _col_ref_to_idx(c.get("r") or "")
                    if col_idx >= 0:
                        if col_idx > 200:
                            continue
                        while len(cells) < col_idx:
                            cells.append("")
                    t = c.get("t")
                    v = c.find(f"{{{NS['main']}}}v")
                    is_el = c.find(f"{{{NS['main']}}}is")
                    val_str = ""
                    if t == "s" and v is not None and v.text is not None:
                        try:
                            idx = int(v.text)
                            val_str = shared[idx] if 0 <= idx < len(shared) else ""
                        except ValueError:
                            val_str = ""
                    elif is_el is not None:
                        val_str = "".join(x.text or "" for x in is_el.iter(f"{{{NS['main']}}}t"))
                    elif v is not None and v.text is not None:
                        val_str = v.text
                    if col_idx >= 0:
                        if col_idx == len(cells):
                            cells.append(val_str)
                        else:
                            cells[col_idx] = val_str
                    else:
                        cells.append(val_str)
                rows.append(cells)
            sheets.append({"name": sheet_name, "rows": rows})
    return {"engine": "stdlib-zip-xml", "sheets": sheets}


def _docx_via_python_docx(path: Path, max_rows: int) -> Dict[str, Any]:
    import docx  # type: ignore
    doc = docx.Document(str(path))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    tables = []
    for table in doc.tables:
        rows = [[cell.text for cell in row.cells][:50] for row in table.rows[:max_rows]]
        tables.append({"rows": rows})
    return {"engine": "python-docx", "paragraphs": paragraphs, "tables": tables}


def _w_text(el: ET.Element) -> str:
    return "".join(t.text or "" for t in el.iter(f"{{{NS['w']}}}t"))


def _docx_via_stdlib(path: Path, max_rows: int) -> Dict[str, Any]:
    with zipfile.ZipFile(path) as zf:
        _check_zip_safety(zf)
        root = ET.fromstring(zf.read("word/document.xml"))
    body = root.find(f"{{{NS['w']}}}body")
    paragraphs: List[str] = []
    tables: List[Dict[str, Any]] = []
    if body is not None:
        for child in body:
            if child.tag == f"{{{NS['w']}}}p":
                text = _w_text(child)
                if text.strip():
                    paragraphs.append(text)
            elif child.tag == f"{{{NS['w']}}}tbl":
                rows: List[List[str]] = []
                for tr in child.findall(f"{{{NS['w']}}}tr"):
                    if len(rows) >= max_rows:
                        break
                    rows.append([_w_text(tc) for tc in tr.findall(f"{{{NS['w']}}}tc")])
                tables.append({"rows": rows})
    return {"engine": "stdlib-zip-xml", "paragraphs": paragraphs, "tables": tables}


def _pdf_via_pdfplumber(path: Path) -> Dict[str, Any]:
    import pdfplumber  # type: ignore
    pages: List[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
    return {"engine": "pdfplumber", "pages": len(pages), "text": "\n".join(pages)}


def _pdf_via_pypdf(path: Path) -> Dict[str, Any]:
    from pypdf import PdfReader  # type: ignore
    reader = PdfReader(str(path))
    texts = [(p.extract_text() or "") for p in reader.pages]
    return {"engine": "pypdf", "pages": len(texts), "text": "\n".join(texts)}


def _pdf_via_pdftotext(path: Path) -> Dict[str, Any]:
    out = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(f"pdftotext 失败：{out.stderr.strip()[:200]}")
    pages = out.stdout.count("\f") or 1
    return {"engine": "pdftotext", "pages": pages, "text": out.stdout.replace("\f", "\n")}


def extract_pdf(path: Path) -> Dict[str, Any]:
    errors: List[str] = []
    result = None
    for fn in (_pdf_via_pdfplumber, _pdf_via_pypdf, _pdf_via_pdftotext):
        try:
            result = fn(path)
            break
        except Exception as exc:
            errors.append(f"{fn.__name__}: {exc}")
            result = None
    if result is None:
        return {
            "engine": None, "pages": 0, "text": "", "needs_ocr": False,
            "error": f"PDF 解析失败: {'; '.join(errors)[:200]}",
            "ocr_hint": "若为扫描件或缺少 PDF 解析器，可安装 pdfplumber 与 RapidOCR (pip install pdfplumber rapidocr onnxruntime)",
            "errors": errors,
        }
    text_len = len(re.sub(r"\s+", "", result["text"]))
    result["needs_ocr"] = bool(result["pages"] > 0 and text_len < 30)
    if result["needs_ocr"]:
        result["ocr_hint"] = "检测到扫描版 PDF（正文 < 30 字），可从 GitHub 安装 RapidAI/RapidOCR (pip install rapidocr onnxruntime) 或 microsoft/markitdown 进行识别"
    if errors:
        result["fallback_notes"] = errors
    return result


def extract(path: Path, max_rows: int = 200, max_bytes: int = DEFAULT_MAX_BYTES) -> Dict[str, Any]:
    p = Path(path)
    suffix = p.suffix.lower()
    result: Dict[str, Any] = {"file": str(p), "type": suffix.lstrip(".")}
    if not p.is_file():
        result["error"] = f"文件不存在：{p}"
        return result
    if max_bytes > 0:
        fsize = p.stat().st_size
        if fsize > max_bytes:
            result["error"] = f"attachment_too_large: {fsize} > {max_bytes}"
            return result
    if suffix == ".xlsx":
        try:
            with zipfile.ZipFile(p) as zf:
                _check_zip_safety(zf)
        except Exception as exc:
            result["error"] = f"xlsx 文件损坏或超限：{exc}"
            return result
        try:
            result.update(_xlsx_via_openpyxl(p, max_rows))
        except Exception as exc1:
            try:
                result.update(_xlsx_via_stdlib(p, max_rows))
            except Exception as exc2:
                result["error"] = f"xlsx 解析失败：{exc2}"
                return result
        result["row_counts"] = {s["name"]: len(s["rows"]) for s in result["sheets"]}
    elif suffix == ".docx":
        try:
            with zipfile.ZipFile(p) as zf:
                _check_zip_safety(zf)
        except Exception as exc:
            result["error"] = f"docx 文件损坏或超限：{exc}"
            return result
        try:
            result.update(_docx_via_python_docx(p, max_rows))
        except Exception:
            try:
                result.update(_docx_via_stdlib(p, max_rows))
            except Exception as exc2:
                result["error"] = f"docx 解析失败：{exc2}"
                return result
    elif suffix == ".pdf":
        result.update(extract_pdf(p))
    else:
        result["error"] = f"不支持的文件类型：{suffix}（支持 .xlsx/.docx/.pdf）"
    return result


def make_sample_xlsx(path: Path) -> None:
    shared = [
        "岗位名称", "专业要求", "学历", "招聘人数", "备注",
        "后端研发工程师", "计算机科学与技术、软件工程、工学门类", "硕士研究生", "3",
        "2027 届应届毕业生可报，专业原文完整保留",
    ]
    si = "".join(f"<si><t>{s}</t></si>" for s in shared)
    sheet_rows = (
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
        '<c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c><c r="E1" t="s"><v>4</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>5</v></c><c r="B2" t="s"><v>6</v></c>'
        '<c r="C2" t="s"><v>7</v></c><c r="D2" t="s"><v>8</v></c><c r="E2" t="s"><v>9</v></c></row>'
    )
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>'
        ),
        "_rels/.rels": (
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="岗位表" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
        ),
        "xl/sharedStrings.xml": f'<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{si}</sst>',
        "xl/worksheets/sheet1.xml": f'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{sheet_rows}</sheetData></worksheet>',
    }
    with zipfile.ZipFile(path, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)


def _make_sample_docx(path: Path) -> None:
    doc_xml = (
        '<?xml version="1.0"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        '<w:p><w:r><w:t>2027年校园招聘公告</w:t></w:r></w:p>'
        '<w:tbl>'
        '<w:tr><w:tc><w:p><w:r><w:t>岗位</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>专业要求</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>人数</w:t></w:r></w:p></w:tc></w:tr>'
        '<w:tr><w:tc><w:p><w:r><w:t>研究助理</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>不限专业</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>5</w:t></w:r></w:p></w:tc></w:tr>'
        '</w:tbl></w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        zf.writestr("word/document.xml", doc_xml)


def self_test() -> int:
    checks: List[Tuple[str, bool, str]] = []
    with tempfile.TemporaryDirectory(prefix="attach-extract-test-") as td:
        tmp = Path(td)
        xlsx = tmp / "sample.xlsx"
        make_sample_xlsx(xlsx)
        r = extract(xlsx)
        rows = r["sheets"][0]["rows"] if r.get("sheets") else []
        checks.append(("xlsx 引擎", r.get("engine") is not None, str(r.get("engine"))))
        checks.append(("xlsx 表头", rows[:1] == [["岗位名称", "专业要求", "学历", "招聘人数", "备注"]], str(rows[:1])))
        checks.append(("xlsx 专业原文完整", len(rows) > 1 and rows[1][1] == "计算机科学与技术、软件工程、工学门类", rows[1][1] if len(rows) > 1 else "无数据行"))

        docx = tmp / "sample.docx"
        _make_sample_docx(docx)
        r = extract(docx)
        tbl = r["tables"][0]["rows"] if r.get("tables") else []
        checks.append(("docx 引擎", r.get("engine") is not None, str(r.get("engine"))))
        checks.append(("docx 段落", any("校园招聘公告" in p for p in r.get("paragraphs", [])), str(r.get("paragraphs"))))
        checks.append(("docx 表格", tbl == [["岗位", "专业要求", "人数"], ["研究助理", "不限专业", "5"]], str(tbl)))

    failed = 0
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}")
        failed += 0 if ok else 1
    print(f"self-test: {len(checks) - failed}/{len(checks)} 通过")
    return 1 if failed else 0


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="招聘附件确定性结构化提取（只抽取，不判定）")
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--max-rows", type=int, default=200)
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not args.file:
        parser.print_help()
        return 2
    if args.max_bytes > 0 and args.file.is_file():
        size = args.file.stat().st_size
        if size > args.max_bytes:
            print(json.dumps({
                "ok": False,
                "error": "attachment_too_large",
                "file": str(args.file),
                "size_bytes": size,
                "max_bytes": args.max_bytes,
            }, ensure_ascii=False))
            return 3
    result = extract(args.file, args.max_rows, args.max_bytes)
    if result.get("error"):
        print(json.dumps({"ok": False, **result}, ensure_ascii=False))
        return 2
    digest = hashlib.sha1(str(args.file.resolve()).encode("utf-8")).hexdigest()[:10]
    base_tmp = Path(tempfile.gettempdir())
    out_dir = (args.out_dir or base_tmp) / f"extract-{digest}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "result.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"提取完成：{args.file} → {out_path}（引擎 {result.get('engine')}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
