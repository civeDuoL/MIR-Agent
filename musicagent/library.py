"""把本地 PDF 转成保留来源与页码的资料库。"""

import hashlib
import json
import logging
from pathlib import Path
from . import CONFIG, DATA

from pypdf import PdfReader


INDEX = DATA / "library.json"


def read_pdf(path):
    """逐页读取。某一页失败时保留页码和错误，不把它冒充成空白页。"""
    pages = []
    with path.open("rb") as stream:
        reader = PdfReader(stream)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("PDF 有密码，无法读取")
        metadata_title = str((reader.metadata or {}).get("/Title") or "").strip()
        for number, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
                pages.append({"page": number, "text": text, "error": None})
            except Exception as error:
                pages.append({"page": number, "text": "", "error": str(error)})
    # PDF 内置标题有时是模板名，因此先保留文件名作为目录名称。
    return {"name": path.stem, "metadata_title": metadata_title, "pages": pages}


def build_index():
    config = json.loads((CONFIG / "sources.json").read_text(encoding="utf-8"))
    roots = [(CONFIG.parent / folder).resolve() for folder in config["folders"]]
    if not roots:
        raise ValueError("sources.json 中至少需要一个资料目录")
    for root in roots:
        if not root.is_dir():
            raise ValueError(f"资料目录不存在：{root}")

    paths = sorted({path.resolve() for root in roots for path in root.rglob("*")
                    if path.is_file() and path.suffix.lower() == ".pdf"})
    INDEX.parent.mkdir(exist_ok=True)
    logging.basicConfig(filename=INDEX.parent / "extraction.log", filemode="w",
                        level=logging.WARNING, encoding="utf-8")
    documents, errors, by_hash = [], [], {}
    for number, path in enumerate(paths, start=1):
        print(f"[{number}/{len(paths)}] {path.name}", flush=True)
        try:
            # 内容完全相同的文件只读取一次，同时保留所有存放地址。
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest in by_hash:
                by_hash[digest]["paths"].append(str(path))
                continue
            document = read_pdf(path)
            document.update({"sha256": digest, "paths": [str(path)]})
            documents.append(document)
            by_hash[digest] = document
        except Exception as error:
            errors.append({"path": str(path), "error": str(error)})

    index = {"schema_version": 1, "sources": [str(root) for root in roots],
             "pdf_file_count": len(paths), "documents": documents, "errors": errors}
    INDEX.parent.mkdir(exist_ok=True)
    temporary = INDEX.with_suffix(".tmp")
    temporary.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(INDEX)
    write_catalog(index)
    pages = [page for document in documents for page in document["pages"]]
    print(f"\n发现 {len(paths)} 个 PDF 文件，读取 {len(documents)} 份不同内容的文档。")
    print(f"共 {len(pages)} 页；提取到文字 {sum(bool(p['text'].strip()) for p in pages)} 页；"
          f"页面读取失败 {sum(p['error'] is not None for p in pages)} 页。")
    print(f"文件读取失败 {len(errors)} 个；详细记录：{INDEX}")
    print(f"可读目录：{INDEX.parent / 'catalog.md'}")
    print(f"解析器警告记录：{INDEX.parent / 'extraction.log'}")


def write_catalog(index):
    lines = ["# 本地 PDF 目录", "", "这是扫描结果，尚未进行课题检索或相关性排序。",
             "名称来自文件名，可能不同于正式论文标题。编号在重新扫描后可能变化。",
             "页码均为 PDF 阅读器页码，从 1 开始。",
             "解析器警告见同目录 extraction.log；提取到文字不代表已核验文字质量。", ""]
    for number, document in enumerate(index["documents"], start=1):
        lines.extend([f"## {number}. {document['name']}", "",
                      f"PDF 共 {len(document['pages'])} 页。", ""])
        for path in document["paths"]:
            lines.append(f"- [打开 PDF](<{Path(path).as_posix()}>)")
        empty = [str(p["page"]) for p in document["pages"]
                 if not p["text"].strip() and p["error"] is None]
        failed = [str(p["page"]) for p in document["pages"] if p["error"]]
        if empty:
            lines.append(f"\n未提取到文字的页：{', '.join(empty)}（空白、图片或扫描页等，需检查）。")
        if failed:
            lines.append(f"\n读取失败的页：{', '.join(failed)}（详见 library.json）。")
        lines.append("")
    if index["errors"]:
        lines.extend(["## 未能读取的文件", ""])
        for error in index["errors"]:
            lines.append(f"- {error['path']}：{error['error']}")
    (INDEX.parent / "catalog.md").write_text("\n".join(lines), encoding="utf-8")


def show_page(document_number, page_number):
    if not INDEX.exists():
        raise ValueError("尚未建立资料库，请先运行 build")
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    documents = index["documents"]
    if not 1 <= document_number <= len(documents):
        raise ValueError(f"文档编号应在 1 到 {len(documents)} 之间")
    document = documents[document_number - 1]
    if not 1 <= page_number <= len(document["pages"]):
        raise ValueError(f"页码应在 1 到 {len(document['pages'])} 之间")
    page = document["pages"][page_number - 1]
    print(f"文档：{document['name']}\nPDF 页码：{page_number}")
    print("地址：" + "\n".join(document["paths"]))
    print("\n" + (f"读取失败：{page['error']}" if page["error"] else
                  page["text"] or "本页未提取到文字，需检查原 PDF。"))
