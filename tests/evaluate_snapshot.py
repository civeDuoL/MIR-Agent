"""开发语料回归实验。用 python -m tests.evaluate_snapshot 在本机运行。"""
from dataclasses import replace
from musicagent.retrieval import snapshot_papers, local_terms, search, clean
from musicagent.followup import investigate

# 期望值是开发机的目录标签，仅用于发现排序退化，不是独立的相关性标注。
CASES = [
    ("我想研究如何实现高质量的离线钢琴自动转录", "自动转录"),
    ("如何识别音乐和弦", "和弦"),
    ("人声与伴奏的音源分离", "音源分离"),
    ("如何实现实时跟谱", "跟谱"),
    ("多音高估计", "音高"),
    ("音乐生成", "音乐生成"),
    ("音频和乐谱如何对齐", "对齐"),
    ("real-time pitch estimation", "音高"),
    ("高质量的音乐推荐", None),
    ("实时节拍跟踪", None),
    ("深海火山岩的形成", None),
]


def evaluate():
    papers = snapshot_papers()
    labels = {p.path: p.category for p in papers}
    blind = [replace(p, title=f"Doc {i}", category="") for i,p in enumerate(papers)]
    print(f"语料 {len(papers)} 份。列为课题、前三同类数、隐藏标题分类后的前三同类数、候选数、补充片段数。")
    for question, category in CASES:
        matches = search(papers, question, local_terms(question))
        rows = [("", p, v[0][1], v[0][2], "") for p,v in matches]
        findings = investigate(question, rows, {})
        for _, paper, page, text, _ in rows:
            pages = dict(paper.pages)
            assert text in clean(pages[page])
            found = findings.get(paper.path)
            if found and found.text:
                assert found.text in clean(pages[found.page])
        same = sum(category in p.category for p,_ in matches[:3]) if category else "—"
        hidden = search(blind, question, local_terms(question))
        blind_same = sum(category in labels[p.path] for p,_ in hidden[:3]) if category else "—"
        print(question, same, blind_same, len(rows), sum(bool(f.text) for f in findings.values()))


if __name__ == "__main__":
    evaluate()
