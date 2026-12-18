"""生成分类副本、可检索书目及来源清单。原始资料只读。"""
import hashlib
import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote

from . import CONFIG, ROOT
OUT = ROOT / "文献库"


def records():
    groups = json.loads((CONFIG / "categories.json").read_text("utf8"))
    index = json.loads((ROOT / "data/library.json").read_text("utf8"))
    if index["errors"]:
        raise ValueError("请先检查扫描失败的文件")
    for doc in index["documents"]:
        key = doc["sha256"]
        group = groups.get(key, "待分类")
        name = re.sub(r"^\d{1,2} ", "", doc["name"]).replace("_", " ")
        if "pianovam" in name.lower():
            name = "PianoVAM - A Multimodal Piano Performance Dataset - " + key[:6]
        target = OUT / group / (name + ".pdf")
        yield doc, group, target


def build():
    books = []
    sources = ["# 来源清单", "", "按文件 SHA-256 合并完全相同的副本。", ""]
    for doc, group, target in records():
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copyfile(doc["paths"][0], target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != doc["sha256"]:
            raise ValueError(f"副本与索引不符，未覆盖 {target}")
        link = quote(target.relative_to(OUT).as_posix())
        sources += [f"## [{target.stem}]({link})", "", group, "", doc["sha256"], ""]
        sources += [f"- [{p}](<{Path(p).as_posix()}>)" for p in doc["paths"]] + [""]
        pages = [re.sub(r"\s+", " ", p["text"]).strip() for p in doc["pages"]]
        books.append(dict(title=target.stem, group=group, link=link, pages=pages))
    (OUT / "来源清单.md").write_text("\n".join(sources), "utf8")
    data = json.dumps(books, ensure_ascii=False).replace("<", r"\u003c")
    html = (Path(__file__).with_name("catalog.html")).read_text("utf8").replace("/*DATA*/[]", data)
    (OUT / "打开文献库.html").write_text(html, "utf8")
    papers = [b for b in books if not b["group"].startswith("附录")]
    print(len(books), "份资料，正文库", len(papers), "份，", sum(len(b["pages"]) for b in papers), "页")


if __name__ == "__main__":
    build()
