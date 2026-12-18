"""关键词与本地向量独立召回。按论文融合，证据永远跟随原 PDF。"""
from .retrieval import TASKS, contains, search, version_key

MODES = {"auto": "自动", "keyword": "关键词", "semantic": "语义", "hybrid": "混合"}


def semantic_search(index, question):
    import numpy as np

    scores = index.scores(question)
    groups = {}
    for i in scores.argsort()[::-1]:
        group = groups.setdefault(index.parts[i][0].path, [])
        if len(group) < 3:
            group.append(i)
    if not groups:
        return []
    # 最强段落决定能否入选，前三段的均分决定论文顺序。避免单个偶然命中排得太高。
    values = [scores[group[0]] for group in groups.values()]
    # 相对通用问题的增量分，不是概率。小库不依赖中位数。
    floor = max(0.025, values[0] - 0.015)
    if len(values) >= 10:
        floor = max(floor, np.median(values) + 0.010)
    # 问题明确点名某项任务、库中却没有相应标题或摘要时，要求更强的语义证据。
    tasks = [group for group in TASKS if any(contains(question, t) for t in group)]
    papers = (index.parts[ids[0]][0] for ids in groups.values())
    if tasks and not any(contains(p.title + " " + p.pages[0][1][:2200], t)
                         for p in papers for group in tasks for t in group):
        floor = max(floor, 0.05)
    seen, selected = set(), []
    for indices in sorted(groups.values(), key=lambda ids: -float(scores[ids].mean())):
        i = indices[0]
        paper, page, text = index.parts[i]
        if scores[i] < floor or version_key(paper) in seen:
            continue
        seen.add(version_key(paper))
        selected.append((paper, [(float(scores[i]), page, text, [])]))
        if len(selected) == 5:
            break
    return selected


def fuse(lexical, semantic, trace, question=""):
    # 先按路径合并，最后才去重版本。不同 PDF 的页码不能互换。
    merged, ranks = {}, {}
    for channel, results in (("关键词", lexical), ("语义", semantic)):
        for rank, (paper, passages) in enumerate(results, 1):
            path = paper.path
            if path not in merged:
                merged[path] = paper, list(passages)
                ranks[path] = {}
            else:
                first = merged[path][1][0]
                if first[1:3] != passages[0][1:3]:
                    merged[path] = paper, [first, passages[0]]
            ranks[path][channel] = rank

    named_task = any(contains(question, t) for group in TASKS for t in group)
    weights = {"关键词": 1.25 if named_task else 1.0, "语义": 1.0}

    def score(path):
        return sum(weights[channel] / (10 + rank) for channel, rank in ranks[path].items())

    seen, selected = set(), []
    for path in sorted(merged, key=score, reverse=True):
        paper, passages = merged[path]
        if version_key(paper) in seen:
            continue
        seen.add(version_key(paper))
        selected.append((paper, passages))
        trace[path] = " · ".join(f"{k}第 {r} 名" for k, r in ranks[path].items())
        if lexical and semantic:
            trace[path] += f" · 融合第 {len(selected)} 名"
        if len(selected) == 10:
            break
    return selected


class Retriever:
    """一次会话只载入一次模型。自动模式允许退回关键词，显式实验模式严格区分。"""
    def __init__(self, papers, mode="auto"):
        self.papers = papers
        self.mode = mode
        self.warning = ""
        self.index = None
        if mode != "keyword":
            try:
                from .embedding import SemanticIndex
                self.index = SemanticIndex(papers)
            except Exception as error:
                self.fallback(error)

    def fallback(self, error):
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        message = f"语义检索不可用（{detail}）。请检查依赖并用菜单 7 重建索引。"
        if self.mode != "auto":
            raise ValueError(message) from error
        self.warning = message + "本次已改用关键词。"
        self.index = None

    def retrieve(self, question, terms, notes, trace):
        trace.clear()
        lexical = [] if self.mode == "semantic" else search(self.papers, question, terms)
        semantic = []
        if self.index is not None:
            try:
                semantic = semantic_search(self.index, question)
            except Exception as error:
                self.fallback(error)
        if self.warning:
            notes.append(self.warning)
        mode = self.mode
        if mode == "auto":
            mode = "hybrid" if self.index is not None else "keyword"
        matches = fuse(lexical, semantic, trace, question)
        counts = []
        if mode != "semantic":
            counts.append(f"关键词 {len(lexical)} 篇")
        if mode != "keyword":
            counts.append(f"语义 {len(semantic)} 篇")
        notes.append(f"{MODES[mode]}检索　" + "，".join(counts) + f"，保留 {len(matches)} 篇候选。")
        return matches
