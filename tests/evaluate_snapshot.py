"""开发语料回归实验。用 python -m tests.evaluate_snapshot 在本机运行。"""
from dataclasses import replace
from musicagent.retrieval import snapshot_papers, local_terms, search, clean
from musicagent.followup import investigate
from musicagent.hybrid import Retriever, fuse, semantic_search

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
]

PARAPHRASES = [
    ("怎样把一首歌里的演唱声和乐器伴奏拆成单独的音轨", "音源分离"),
    ("如何知道演奏录音中每个时刻对应曲谱上的哪个位置", "对齐"),
    ("怎样给歌曲的每个小节标出 C 大三和 G 属七这样的和声标签", "和弦"),
    ("怎样让计算机自己谱写一段新的旋律", "音乐生成"),
    ("如何从键盘上方的视频看出弹奏者按下了哪些琴键", "视觉"),
    ("怎么从声音里测出一个音每秒振动多少次", "音高"),
    ("怎样把录下来的演奏转换成 MIDI 音符序列", "自动转录"),
    ("怎么让电脑一边听演奏一边在曲谱上移动光标", "跟谱"),
    ("怎样找出混在一起的多个同时发声的音符各自的频率", "音高"),
    ("歌曲中鼓声和贝斯怎样单独提取出来", "音源分离"),
]


# 固定 v0.4 排序规则后追加，不参与调权。仍使用同一批文献。
EXTRA = [
    ("能不能将合奏录音还原为每个乐器各一条的独立声部？", "音源分离"),
    ("把一场演奏的声音和对应的五线谱按时间同步起来", "对齐"),
    ("一段哼唱里每个时刻的音有多高？", "音高"),
    ("从钢琴演奏的画面判断哪些黑白键被按下", "视觉"),
    ("如何让模型接着已有的一串音符往下作曲？", "音乐生成"),
    ("How can we infer harmonic changes and triad labels from a song?", "和弦"),
]


def compare(papers):
    index = Retriever(papers, "hybrid").index
    print("各列依次为关键词、语义、混合。数字为前三名中同类论文的篇数，对照题只列候选总数。")
    for group, cases in [("标准表述", CASES), ("口语改写", PARAPHRASES), ("追加问题", EXTRA),
                         ("MIR 覆盖检查", [("高质量的音乐推荐", None), ("实时节拍跟踪", None)]),
                         ("领域外对照", [("深海火山岩的形成", None), ("冰箱压缩机故障", None)])]:
        hits = [0, 0, 0]
        print(group)
        for q, category in cases:
            words = search(papers, q, local_terms(q))
            meaning = semantic_search(index, q)
            combined = fuse(words, meaning, {}, q)
            values = []
            for i, matches in enumerate((words, meaning, combined)):
                count = sum(category in p.category for p, _ in matches[:3]) if category else len(matches)
                values.append(count)
                hits[i] += int(count > 0)
                for p, passages in matches:
                    for _, page, text, _ in passages:
                        assert text and text in clean(dict(p.pages)[page])
            print(*values, q)
        if cases[0][1]:
            print(f"前三至少命中一篇同类文献的题数（共 {len(cases)} 题）", *hits)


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
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true", help="仅运行旧版关键词与隐藏分类实验")
    if parser.parse_args().baseline:
        evaluate()
    else:
        compare(snapshot_papers())
