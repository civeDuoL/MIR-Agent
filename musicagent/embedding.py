"""本地多语言 E5。只有显式准备索引时允许下载公开模型。"""
import hashlib
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

import numpy as np

from . import DATA
from .retrieval import clean

DIRECTORY = DATA / "e5"
MODEL = "model_qint8_avx512_vnni.onnx"
FILES = {
    MODEL: "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}
INDEX = DIRECTORY / "passages.npz"


def verified(path, digest):
    if not path.is_file():
        return False
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest() == digest


def prepare_model():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        path = DIRECTORY / name
        if verified(path, digest):
            continue
        print("从 ModelScope 下载并校验", name, flush=True)
        url = f"https://modelscope.cn/models/intfloat/multilingual-e5-small/resolve/master/onnx/{name}"
        with NamedTemporaryFile(dir=DIRECTORY, delete=False) as f:
            tmp = Path(f.name)
        try:
            with urlopen(url, timeout=90) as response, tmp.open("wb") as out:
                for block in iter(lambda: response.read(1024 * 1024), b""):
                    out.write(block)
            if not verified(tmp, digest):
                raise ValueError(f"{name} 校验失败")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


class Encoder:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        if not all(verified(DIRECTORY / name, digest) for name, digest in FILES.items()):
            raise ValueError("模型缺失或校验失败")
        self.tokenizer = Tokenizer.from_file(str(DIRECTORY / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=192)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(DIRECTORY / MODEL), options,
                                            providers=["CPUExecutionProvider"])

    def encode(self, texts):
        tokens = self.tokenizer.encode_batch(texts)
        ids = np.array([t.ids for t in tokens], dtype=np.int64)
        mask = np.array([t.attention_mask for t in tokens], dtype=np.int64)
        hidden, = self.session.run(None, {"input_ids": ids, "attention_mask": mask,
                                          "token_type_ids": np.zeros_like(ids)})
        # 忽略补齐位置，平均池化后归一化，向量点积就是余弦相似度。
        mean = (hidden * mask[:, :, None].astype(np.float32)).sum(1) / mask.sum(1, keepdims=True)
        return (mean / np.linalg.norm(mean, axis=1, keepdims=True)).astype(np.float32)


def chunks(papers):
    for paper in sorted(papers, key=lambda p: str(p.path)):
        for page, raw in paper.pages:
            body = re.split(r"(?im)^\s*(?:\d+\.?\s+)?references\s*$", raw, 1)
            text = clean(body[0])
            if page == 1:
                text = re.split(r"(?i)\babstract\b\s*[—:.-]?\s*", text, 1)[-1]
            while len(text) >= 65:
                end = min(len(text), 450)
                if len(text) > end:
                    boundary = max(text.rfind(c, 220, end) for c in (". ", "! ", "? ", "。"))
                    if boundary >= 0:
                        end = boundary + 1
                snippet = text[:end].strip()
                if len(re.findall(r"\b(?:19|20)\d\d\b", snippet)) < 3:
                    yield paper, page, snippet
                text = text[end:].lstrip()
            if len(body) > 1:
                break


def fingerprint(parts):
    h = hashlib.sha256(("v1-192-" + str(FILES)).encode())
    for paper, page, snippet in parts:
        h.update(f"{paper.path}\0{paper.title}\0{page}\0{snippet}\0".encode())
    return h.hexdigest()


def build(papers):
    parts = list(chunks(papers))
    if not parts:
        raise ValueError("没有可编码的正文")
    encoder = Encoder()
    vectors = []
    for start in range(0, len(parts), 12):
        if start % 240 == 0:
            print(f"本地编码 {start}/{len(parts)}", flush=True)
        batch = parts[start:start+12]
        vectors.append(encoder.encode([f"passage: {p.title[:120]}. {s}" for p, _, s in batch]))
    with NamedTemporaryFile(dir=DIRECTORY, delete=False) as f:
        tmp = Path(f.name)
    try:
        with tmp.open("wb") as f:
            np.savez(f, fingerprint=fingerprint(parts), vectors=np.vstack(vectors))
        tmp.replace(INDEX)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"索引已保存，{len(parts)} 段，每段 384 维。")


class SemanticIndex:
    def __init__(self, papers):
        if not INDEX.exists():
            raise ValueError("尚未建立索引")
        self.parts = list(chunks(papers))
        with np.load(INDEX, allow_pickle=False) as data:
            if str(data["fingerprint"]) != fingerprint(self.parts):
                raise ValueError("向量索引与当前文献不一致")
            self.vectors = data["vectors"]
        if self.vectors.shape != (len(self.parts), 384) or not np.isfinite(self.vectors).all():
            raise ValueError("向量索引损坏")
        self.encoder = Encoder()
        self.backgrounds = {}

    def scores(self, question):
        # 估计每段对泛泛问题的相似度，降低总会排在前面的通用段落的权重。
        chinese = bool(re.search(r"[\u4e00-\u9fff]", question))
        if chinese not in self.backgrounds:
            prompts = (["如何研究音乐信息检索", "如何对音乐音频进行处理", "如何分析歌曲",
                        "如何对演奏建模", "怎样处理声音", "怎么处理信号", "相关论文",
                        "怎么解决这个问题", "如何实现"] if chinese else
                       ["music information retrieval", "music audio processing", "song analysis",
                        "modeling performances", "sound processing", "signal processing",
                        "related papers", "how to solve the problem", "how to implement"])
            self.backgrounds[chinese] = self.encoder.encode(["query: " + p for p in prompts]).mean(0)
        query = self.encoder.encode(["query: " + question])[0]
        return self.vectors @ (query - self.backgrounds[chinese])
