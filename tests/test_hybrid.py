"""用可控向量分数验证两路检索和索引，不访问模型站或真实论文。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock

import numpy as np

from musicagent import embedding
from musicagent.hybrid import Retriever, fuse, semantic_search
from musicagent.retrieval import Paper, local_terms


def doc(name):
    return Paper(name, "", Path(name + ".pdf"), [(3, "The proposed method studies musical signals. " * 3)])


def match(paper, page=3):
    return paper, [(1, page, paper.pages[0][1], [])]


class HybridTests(unittest.TestCase):
    def test_consistent_passages_outrank_one_accidental_peak(self):
        a, b = doc("A"), doc("B")
        index = Mock(parts=[(p, page, f"passage {page}") for p in (a, b) for page in (1, 2, 3)])
        index.scores.return_value = np.array([0.06, 0.01, 0.02, 0.05, 0.055, 0.05])
        results = semantic_search(index, "未收录的研究方向")
        self.assertEqual([p for p, _ in results], [b, a])
        self.assertEqual(results[0][1][0][1:3], (2, "passage 2"))

    def test_keyword_weight_only_for_named_tasks(self):
        lexical = [match(doc(name)) for name in "ABC"]
        semantic = [match(doc("D"))]
        self.assertEqual(fuse(lexical, semantic, {}, "和弦识别")[2][0].title, "C")
        self.assertEqual(fuse(lexical, semantic, {}, "新问题")[1][0].title, "D")

    def test_failed_download_cannot_replace_existing_file(self):
        with TemporaryDirectory() as tmp, patch.object(embedding, "DIRECTORY", Path(tmp)), \
                patch.object(embedding, "urlopen") as net:
            model = Path(tmp) / embedding.MODEL
            model.write_bytes(b"old")
            net.return_value.__enter__.return_value.read.side_effect = [b"truncated", b""]
            with self.assertRaisesRegex(ValueError, "校验失败"):
                embedding.prepare_model()
            self.assertEqual(model.read_bytes(), b"old")
            self.assertEqual(list(Path(tmp).iterdir()), [model])

    def test_rank_agreement_and_same_pdf(self):
        a, b, c = map(doc, "ABC")
        trace = {}
        results = fuse([match(a), match(b)], [match(c), match(b, 7)], trace)
        self.assertEqual(results[0][0], b)
        self.assertEqual([p[1] for p in results[0][1]], [3, 7])
        self.assertIn("融合第 1 名", trace[b.path])
        other = doc("B - 123abc")
        results = fuse([match(b)], [match(other, 9)], {})
        self.assertEqual(results, [match(b)])
        self.assertEqual(len(fuse([match(doc(str(i))) for i in range(15)], [], {})), 10)

    def test_semantic_can_retrieve_without_literal_match(self):
        paper = doc("Unknown")
        question = "如何从旋律中找到相似的乐句"
        retriever = Retriever([paper], "keyword")
        self.assertFalse(retriever.retrieve(question, local_terms(question), [], {}))
        index = Mock(parts=list(embedding.chunks([paper])))
        index.scores.return_value = np.array([0.95])
        with patch.object(embedding, "SemanticIndex", return_value=index):
            trace = {}
            result = Retriever([paper], "hybrid").retrieve(question, local_terms(question), [], trace)
        index.scores.assert_called_once_with(question)
        self.assertEqual(result[0][1][0][1:3], (3, paper.pages[0][1].strip()))
        self.assertIn("语义", trace[paper.path])
        index.scores.return_value = np.array([0.01])
        self.assertFalse(semantic_search(index, question))

    def test_fingerprint_order_content_and_stale_cache(self):
        papers = [doc("A"), doc("B")]
        with TemporaryDirectory() as tmp, patch.object(embedding, "DIRECTORY", Path(tmp)), \
                patch.object(embedding, "INDEX", Path(tmp)/"test.npz"), \
                patch.object(embedding, "Encoder") as encoder, patch.object(embedding, "urlopen") as net:
            encoder.return_value.encode.return_value = np.ones((2, 384))
            embedding.build(papers)
            self.assertEqual(len(embedding.SemanticIndex(papers[::-1]).parts), 2)
            papers[0].pages = [(3, "updated " * 20)]
            with self.assertRaisesRegex(ValueError, "不一致"):
                Retriever(papers, "hybrid")
            notes = []
            Retriever(papers).retrieve("测试", [], notes, {})
            self.assertIn("改用关键词", str(notes))
            embedding.INDEX.write_bytes(b"bad index")
            with self.assertRaises(ValueError):
                Retriever(papers, "semantic")
            net.assert_not_called()

    def test_no_download_or_load_in_keyword_mode(self):
        with patch.object(embedding, "SemanticIndex") as index, patch.object(embedding, "urlopen") as net:
            Retriever([doc("A")], "keyword")
            index.assert_not_called()
            net.assert_not_called()


if __name__ == "__main__":
    unittest.main()
