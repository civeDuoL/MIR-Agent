"""从模拟模型决策到逐页证据和报告。全程不联网。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import agent
from musicagent import report
from musicagent.retrieval import Paper, search, local_terms
from musicagent.followup import Check, find_context, investigate, model_check

MAIN = "We propose an accurate piano transcription model for estimating note onset and offset events."
METHOD = "Our acoustic encoder uses future frames in a symmetric analysis window during inference."
DOC = Paper("Piano transcription", "转录", Path("one.pdf"), [(1, MAIN), (4, METHOD)])
ROW = ("直接相关", DOC, 1, MAIN, "音符建模")
CHECK = Check("上下文", ("future frames",), "模型建议")


class FollowupTests(unittest.TestCase):
    def test_cross_topic_search_without_labels(self):
        chord = Paper("Audio chord recognition", "待分类", Path("x.pdf"),
                      [(1, "We propose an audio chord recognition system using pitch distributions over time.")])
        for q in ("和弦识别", "chord recognition"):
            terms = local_terms(q)
            self.assertNotIn("piano", terms)
            self.assertEqual([p for p,_ in search([DOC, chord], q, terms)], [chord])
        self.assertEqual(search([DOC, chord], "实时节拍跟踪", ["time", "pitch", "audio"]), [])

    def test_unlisted_task_from_model(self):
        paper = Paper("Audio fingerprinting", "待分类", Path("y.pdf"),
                      [(1, "We introduce robust audio fingerprinting based on time-frequency landmark pairs.")])
        found = search([paper, DOC], "如何用音频指纹辨认歌曲", ["audio fingerprinting", "landmark"])
        self.assertEqual([p for p,_ in found], [paper])

    def test_single_topic_without_filename_or_category(self):
        paper = Paper("doc100", "", Path("x.pdf"),
                      [(1, "We propose a robust method to identify the chord played in an audio recording.")])
        self.assertEqual(search([paper], "和弦识别", local_terms("和弦识别"))[0][0], paper)

    @patch("agent.chat")
    def test_model_requests_local_lookup_without_extra_upload(self, chat):
        chat.side_effect = [{"intent":"测试", "terms":["piano"]},
                            {"items":[{"id":"E1", "kind":"直接相关", "reason":"音符建模",
                                       "check":{"topic":"上下文","terms":["future frames"]}}]}]
        findings = {}
        *_, rows = agent.run("钢琴转录", [DOC], "fake", allow_review=True, findings=findings)
        self.assertEqual(rows, [ROW])
        self.assertEqual(chat.call_count, 2)
        self.assertNotIn(METHOD, str(chat.call_args_list))
        self.assertEqual(findings[DOC.path].text, METHOD)
        self.assertEqual(findings[DOC.path].page, 4)
        self.assertEqual(findings[DOC.path].check, CHECK)

    def test_stop_and_fallback_are_distinct(self):
        self.assertEqual(investigate("离线", [ROW], {DOC.path:None}), {})
        self.assertEqual(investigate("离线", [ROW], {})[DOC.path].page, 4)
        self.assertIn("停止", find_context(DOC, METHOD, CHECK).status)
        self.assertIsNone(model_check({"topic":"x", "terms":[".*", None]}))

    def test_unverified_and_references(self):
        doc = Paper("other", "转录", Path("other.pdf"), [(1, MAIN), (2, "References\n"+METHOD)])
        item = find_context(doc, MAIN, CHECK)
        self.assertFalse(item.text)
        self.assertIn("待核实", item.status)

    def test_report_keeps_both_pages_and_escapes_model_text(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(report, "OUTPUT", Path(tmp)):
            pdf = Path(tmp)/"论文.pdf"
            pdf.touch()
            doc = Paper(DOC.title, DOC.category, pdf, DOC.pages)
            rows = [("直接相关", doc, 1, MAIN, "测试")]
            findings = investigate("测试", rows, {pdf:Check("<script>", CHECK.terms, "模型建议")})
            html = report.save_report("测试","快照","测试",[],[],rows,"test",findings).read_text("utf8")
            self.assertIn("#page=1", html)
            self.assertIn("#page=4", html)
            self.assertNotIn("<script>", html)
            self.assertIn(METHOD, html)
