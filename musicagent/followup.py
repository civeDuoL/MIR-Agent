"""按推荐回查缺失条件。补查的原文只留在本机。"""
from dataclasses import dataclass
import re
from .retrieval import clean


@dataclass(frozen=True)
class Check:
    topic: str
    terms: tuple
    source: str


@dataclass(frozen=True)
class Finding:
    check: Check
    status: str
    page: int = 0
    text: str = ""


# 模型没有指定检查项时，根据问题中最明确的限制选一项。
RULES = [
    (("离线", "offline"), "推理上下文", ("bidirectional", "bilstm", "bigru", "non-causal", "future frames", "offline")),
    (("低延迟", "实时", "latency", "real-time"), "实时性", ("latency", "lookahead", "look-ahead", "real-time factor")),
    (("踏板", "pedal"), "踏板处理", ("sustain pedal", "pedal detection", "pedal offset")),
    (("力度", "velocity"), "力度估计", ("velocity", "velocities")),
    (("小样本", "少量标注", "半监督", "semi-supervised"), "标注需求", ("labeled data", "labelled data", "pseudo-label", "low-resource")),
    (("音源分离", "人声分离", "source separation"), "分离质量评测", ("sdr", "si-sdr", "signal-to-distortion ratio")),
    (("和弦", "chord"), "和弦评测与标签", ("weighted chord symbol recall", "wcsr", "vocabulary", "majmin")),
    (("音高", "基频", "pitch"), "音高误差评测", ("raw pitch accuracy", "cents", "voicing", "rpa")),
    (("跟谱", "对齐", "alignment", "score following"), "对齐误差", ("alignment error", "tolerance", "milliseconds")),
    (("生成", "generation", "generating"), "生成质量评测", ("listening test", "human evaluation", "perplexity", "subjective evaluation")),
    (("高质量", "精度", "准确率", "accuracy"), "评测指标", ("f1 score", "f-measure", "accuracy", "precision", "recall")),
]


def model_check(value):
    if not isinstance(value, dict):
        return None
    topic, words = value.get("topic"), value.get("terms")
    if not isinstance(topic, str) or not topic.strip() or not isinstance(words, list):
        return None
    terms = tuple(dict.fromkeys(
        w.strip().lower() for w in words if isinstance(w, str)
        and re.fullmatch(r"[\w +\-]{2,48}", w.strip()) and any(c.isalpha() for c in w)
    ))[:5]
    if terms:
        return Check(topic.strip()[:45], terms, "模型建议")


def matcher(terms):
    parts = []
    for term in terms:
        pattern = re.escape(term).replace(r"\ ", r"[\s-]+").replace(r"\-", r"[\s-]?")
        if term.isascii():
            pattern = r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])"
        parts.append(pattern)
    return re.compile("|".join(parts), re.I)


def find_context(paper, primary, check):
    """返回原文位置，优先方法句，过滤明显的参考文献。"""
    pattern = matcher(check.terms)
    if pattern.search(primary):
        return Finding(check, "主摘录已有关键词，停止补查")
    best = None
    for page, raw in paper.pages:
        raw = re.split(r"(?im)^\s*(?:\d+\.?\s+)?references\s*$", raw, 1)[0]
        text = clean(raw)
        for hit in pattern.finditer(text):
            start = max(0, hit.start() - 150)
            end = min(len(text), hit.end() + 230)
            boundary = text.rfind(". ", start, hit.start())
            if boundary >= 0:
                start = boundary + 2
            stop = text.find(". ", hit.end(), end)
            if stop >= 0 and stop - start >= 70:
                end = stop + 1
            excerpt = text[start:end].strip()
            if len(excerpt) < 50 or excerpt in primary:
                continue
            if re.search(r"(?i)\b(?:proceedings of|arxiv preprint|doi:)", excerpt):
                continue
            if len(re.findall(r"\b(?:19|20)\d\d\b", excerpt)) >= 2:
                continue
            score = len({m.group().lower() for m in pattern.finditer(excerpt)})
            if re.search(r"(?i)\b(?:we|our|consists of|composed of|architecture)\b", excerpt):
                score += 3
            if re.search(r"(?i)et al\.|fig\.|table \d", excerpt):
                score -= 2
            if best is None or score > best[0]:
                best = (score, page, excerpt)
    if not best:
        return Finding(check, "全文未找到可用补充片段，条件待核实")
    return Finding(check, "找到补充线索，需核对原页", best[1], best[2])


def default_check(question, paper):
    if "数据集" in paper.category:
        return Check("数据标注与划分", ("aligned", "training set", "annotation", "annotations", "ground truth"), "本地规则")
    for triggers, topic, words in RULES:
        if any(t in question.lower() for t in triggers):
            return Check(topic, words, "本地规则")


def investigate(question, rows, suggested):
    """每篇至多回查一次。保留原推荐，补查不生成新结论。"""
    results = {}
    for _, paper, _, primary, _ in rows:
        # 明确的 null 代表模型决定停止。只有省略或无效建议才走本地规则。
        check = suggested[paper.path] if paper.path in suggested else default_check(question, paper)
        if check:
            results[paper.path] = find_context(paper, primary, check)
    return results
