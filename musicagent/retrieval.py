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


# 不联网时也能识别常见的 MIR 课题。前两列为触发词及同义词。
VOCAB = [
    ("钢琴", "piano"), ("转录", "transcription", "amt"), ("实时", "real-time", "streaming"),
    ("低延迟", "low latency"), ("音高", "pitch"), ("复音", "polyphonic"),
    ("和弦", "chord"), ("跟谱", "score following"), ("对齐", "alignment", "synchronization"),
    ("源分离", "source separation", "demucs"), ("生成", "generation", "generating"),
    ("合成", "synthesis"), ("混响", "reverberation"), ("音色", "timbre"),
    ("视觉", "visual"), ("多模态", "multimodal"), ("半监督", "semi-supervised"),
    ("数据集", "dataset"), ("小样本", "few-shot"), ("蒸馏", "distillation"),
    ("踏板", "pedal"), ("起音", "onset"), ("力度", "velocity"),
    ("离线", "offline", "bidirectional", "non-causal"),
]


def local_terms(question):
    q = question.lower()
    terms = [t for group in VOCAB if any(t in q for t in group) for t in group]
    terms += [w for w in re.findall(r"[a-z0-9][a-z0-9-]{1,35}", q)
              if w not in "how to in on an the is for of and with from using can do my".split()]
    if "钢琴" in q and "转录" in q:
        terms += ["piano transcription", "onset", "offset", "note f1", "pedal", "velocity"]
    return list(dict.fromkeys(terms))[:24]


def clean(s):
    # 保留引文原词，仅消除 PDF 折行和排版连字。
    s = re.sub(r"(?<=[a-z])-\s*\n(?=[a-z])", "", s)
    return " ".join(unicodedata.normalize("NFKC", s).split())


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
    for paper in papers:
        title_hits = [t for t, p in patterns.items() if p.search(paper.title)]
        title_score = sum(4 if " " in t else 2 for t in title_hits)
        if offline and re.search("real.time|streaming|latency", paper.title, re.I):
            title_score -= 6
        if "钢琴" in question and "转录" in question:
            title_score += 5 * bool(re.search("piano.*transcription|transcription.*piano",paper.title,re.I))
            if "视觉" not in question and "视觉" in paper.category:
                title_score -= 7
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
        if score < 3 or (not title_hits and len(passages[0][3]) < 2 and "数据集" not in paper.category):
            continue
        ranked.append((score, paper, passages[:2]))
    # 同题版本只占一个推荐位。给辅助数据集留位置，但要求实际命中主题。
    ranked.sort(key=lambda x:-x[0])
    seen, chosen, datasets = set(), [], []
    for score, paper, passages in ranked:
        key = re.sub(r" - [a-f0-9]{6}$", "", paper.title.lower())
        if key in seen:
            continue
        seen.add(key)
        if "数据集" in paper.category and "数据集" not in question and "dataset" not in question.lower():
            if "钢琴" not in question or "piano" in (paper.title+passages[0][2]).lower():
                datasets.append((paper, passages))
        else:
            chosen.append((paper, passages))
    return chosen[:8] + datasets[:2]
