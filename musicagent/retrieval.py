"""小型本地语料的可解释检索。两种数据源共用同一套页面筛选规则。"""
from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata


@dataclass
class Paper:
    title: str
    category: str
    path: Path
    pages: list


def mysql_papers(user, password):
    import mysql.connector
    papers = {}
    with mysql.connector.connect(host="127.0.0.1", port=3306, user=user, password=password,
                                 database="music_agent", charset="utf8mb4", connection_timeout=6) as db:
        db.start_transaction(readonly=True)
        with db.cursor() as cur:
            cur.execute("""
                SELECT c.document_id, c.local_pdf, c.category, p.page_number, p.page_text
                FROM library_catalog c JOIN document_pages p ON p.document_id=c.document_id
                WHERE p.extraction_error IS NULL ORDER BY c.document_id, p.page_number
            """)
            for doc_id, filename, category, n, body in cur:
                if doc_id not in papers:
                    path = Path(filename)
                    papers[doc_id] = Paper(path.stem, category, path, [])
                papers[doc_id].pages.append((n, body))
    return list(papers.values())


def snapshot_papers():
    from .organize import records
    return [Paper(path.stem, group, path,
                  [(p["page"], p["text"]) for p in doc["pages"] if p["error"] is None])
            for doc, group, path in records() if not group.startswith("附录")]


# 任务词约束候选范围，条件词和模型扩展词只用于排序。
TASKS = [
    ("转录", "扒谱", "transcription", "amt"),
    ("音高", "基频", "pitch", "f0", "multipitch"),
    ("和弦", "chord"), ("跟谱", "乐谱跟踪", "score following"),
    ("对齐", "alignment", "synchronization"),
    ("源分离", "人声分离", "伴奏分离", "分轨", "source separation", "demucs"),
    ("音乐生成", "生成音乐", "music generation", "generating music", "generate music",
     "generating musical", "music modeling", "music composition", "generative music"),
    ("合成", "synthesis"), ("混响", "reverberation"), ("音色", "timbre"),
    ("节拍跟踪", "beat tracking"), ("节奏检测", "tempo estimation"),
    ("调性识别", "key detection", "key estimation"),
    ("情绪识别", "emotion recognition"), ("音乐推荐", "music recommendation"),
    ("旋律提取", "melody extraction"), ("乐器识别", "instrument recognition"),
    ("曲风分类", "流派分类", "genre classification"), ("翻唱识别", "cover song identification"),
    ("歌声合成", "singing voice synthesis"), ("语音增强", "speech enhancement"),
]
VOCAB = [
    ("钢琴", "piano"), ("实时", "real-time", "streaming"),
    ("低延迟", "low latency"), ("复音", "polyphonic"), ("多音高", "multi-pitch"),
    ("视觉", "visual"), ("多模态", "multimodal"), ("半监督", "semi-supervised"),
    ("数据集", "dataset"), ("小样本", "few-shot"), ("蒸馏", "distillation"),
    ("踏板", "pedal"), ("起音", "onset"), ("止音", "offset"), ("力度", "velocity"),
    ("人声", "vocals"), ("高质量", "accuracy", "f1 score"), ("符号", "symbolic"),
    ("离线", "offline", "bidirectional", "non-causal"),
]


def contains(text, term):
    if not term.isascii():
        return term in text
    pattern = re.escape(term).replace(r"\ ", r"[\s-]+")
    return bool(re.search(r"(?<![a-z0-9])" + pattern + r"(?:s|es)?(?![a-z0-9])", text, re.I))


def local_terms(question):
    q = question.lower()
    terms = [t for group in TASKS + VOCAB if any(contains(q,t) for t in group) for t in group]
    terms += [w for w in re.findall(r"[a-z0-9][a-z0-9-]{1,35}", q)
              if w not in "how to in on an the is for of and with from using can do my music audio research high quality".split()]
    if not terms:
        terms = re.findall(r"[\u4e00-\u9fff]{2,32}", q)
    return list(dict.fromkeys(terms))[:24]


def category_match(question, paper):
    """类别仅作为排序和辅助标记的提示，新资料允许没有分类。"""
    task_groups = [g for g in TASKS if any(contains(question,t) for t in g)]
    if not task_groups or "数据集" in paper.category or not any(
            contains(paper.category,t) for g in TASKS for t in g):
        return None
    return any(contains(paper.category,t) for g in task_groups for t in g)


def clean(s):
    # 保留引文原词，仅消除 PDF 折行和排版连字。
    s = re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", s)
    return " ".join(unicodedata.normalize("NFKC", s).split())


def version_key(paper):
    return re.sub(r" - [a-f0-9]{6}$", "", paper.title.lower())


def search(papers, question, terms):
    patterns = {}
    for term in terms:
        pat = re.escape(term).replace(r"\ ", r"[\s-]+")
        if term.isascii():
            pat = r"(?<![a-z0-9])" + pat + r"(?:s|es)?(?![a-z0-9])"
        patterns[term] = re.compile(pat, re.I)
    if not patterns:
        return []
    ranked = []
    offline = "离线" in question or "offline" in question.lower()
    tasks = [group for group in TASKS if any(contains(question,t) for t in group)]
    dataset_query = "数据集" in question or "dataset" in question.lower()
    for paper in papers:
        title_hits = [t for t, p in patterns.items() if p.search(paper.title)]
        title_score = sum(4 if " " in t else 2 for t in title_hits)
        # 目录外的新论文也可以依靠标题和首页进入候选。多个任务按并集召回。
        heading = paper.title + " " + paper.category
        front = clean(paper.pages[0][1])[:2200] if paper.pages else ""
        title_topics = sum(any(contains(heading,t) for t in group) for group in tasks)
        # 文件名可能只是编号。首页反复提到同一任务比只出现一次更可信。
        task_hits = [p for group in tasks for t in group if (p := patterns.get(t)) and p.search(front)]
        if tasks and not title_topics and not task_hits:
            continue
        title_score += min(7, sum(len(p.findall(front)) for p in task_hits))
        title_score += 5 * title_topics
        if category_match(question, paper):
            title_score += 5
        if offline and re.search("real.time|streaming|latency", paper.title, re.I):
            title_score -= 6
        if not any(t in question.lower() for t in ("视觉", "多模态", "visual", "multimodal")) and "视觉" in paper.category:
            title_score -= 5
        passages = []
        for n, raw in paper.pages:
            text = re.split(r"(?im)^\s*(?:\d+\.?\s+)?references\s*$", raw, 1)[0]
            text = clean(text)
            if n == 1:
                text = re.split(r"(?i)\babstract\b\s*[—:.-]?\s*", text, 1)[-1]
            # 先快速跳过没有任何查询词的页。
            lower = text.lower().replace("-", " ")
            if not any(t.replace("-", " ") in lower for t in terms):
                continue
            candidates = []
            for m in re.finditer(r"(?:^|(?<=[.!?]) )(?=\S)", text):
                start = m.end()
                snippet = text[start:start+450]
                if len(snippet) < 65:
                    continue
                end = max(snippet.rfind(c) for c in ".!?")
                if end > 140:
                    snippet = snippet[:end+1]
                hits = [t for t, p in patterns.items() if p.search(snippet)]
                if not hits:
                    continue
                if len(re.findall(r"\b(?:19|20)\d\d\b", snippet)) >= 3:
                    continue
                score = len(hits) + sum(" " in t for t in hits)
                if n == 1 and start < 1600:
                    score += 3
                if re.search(r"(?i)\b(we (introduce|propose|present|develop|advance)|our (model|system|approach))\b", snippet):
                    score += 3
                if re.search(r"\[\d+\].*\[\d+\]", snippet):
                    score -= 3
                if offline and re.search("bidirectional|non.causal|future frames", snippet, re.I):
                    score += 3
                candidates.append((score, n, snippet, hits))
            if candidates:
                passages.append(max(candidates, key=lambda x:x[0]))
        if not passages:
            continue
        passages.sort(key=lambda x:-x[0])
        score = title_score + passages[0][0]
        if score < 3 or (not task_hits and not title_topics and not title_hits and len(passages[0][3]) < 2 and "数据集" not in paper.category):
            continue
        ranked.append((score, paper, passages[:2]))
    # 同题版本只占一个推荐位。给辅助数据集留位置，但要求实际命中主题。
    ranked.sort(key=lambda x:-x[0])
    seen, chosen, datasets = set(), [], []
    for score, paper, passages in ranked:
        key = version_key(paper)
        if key in seen:
            continue
        seen.add(key)
        if "数据集" in paper.category and not dataset_query:
            datasets.append((paper, passages))
        else:
            chosen.append((paper, passages))
    return chosen[:8] + datasets[:2]
