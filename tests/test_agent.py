"""以模拟响应验证 API 边界，测试不需要密钥或 MySQL。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import agent
from musicagent import report
from musicagent.retrieval import Paper
from musicagent.siliconflow import APIError, MODEL, chat

TEXT = "We propose an approach to piano transcription that jointly estimates onset and offset times from audio."
PAPER = Paper("Piano transcription", "自动转录", Path("private-dir") / "paper.pdf", [(5, TEXT)])


def response(data):
    r = MagicMock(status=200)
    r.read.return_value = json.dumps({"choices": [{"message": {"content": json.dumps(data)}}]}).encode()
    return r


class AgentTests(unittest.TestCase):
    @patch("musicagent.siliconflow.http.client.HTTPSConnection")
    def test_pasted_key(self, https):
        https.return_value.getresponse.return_value = response({"ok":True})
        chat('\ufeff “Bearer sk-test-only”\u200b ', "test", {}, 20)
        headers = https.return_value.request.call_args.kwargs["headers"]
        self.assertEqual(headers["Authorization"], "Bearer sk-test-only")

    @patch("musicagent.siliconflow.http.client.HTTPSConnection")
    def test_reject_before_sending(self, https):
        for value in ["\x16", "sk-test only", "sk-test\r\nother", "sk-***", "sk-测"]:
            with self.assertRaises(APIError) as error:
                chat(value, "test", {}, 20)
            self.assertNotIn(value, str(error.exception))
        https.assert_not_called()

    @patch.dict("os.environ", {"SILICONFLOW_API_KEY":"sk-invalid key"})
    @patch("agent.input_key", side_effect=["\x16", "sk-example"])
    @patch("builtins.print")
    def test_retry_without_printing_key(self, output, prompt):
        self.assertEqual(agent.read_key(True), "sk-example")
        self.assertEqual(prompt.call_count, 2)
        self.assertNotIn("sk-", str(output.call_args_list))

    @patch("musicagent.siliconflow.http.client.HTTPSConnection")
    def test_two_calls_and_grounded_evidence(self, https):
        conn = https.return_value
        conn.getresponse.side_effect = [
            response({"intent": "钢琴转录", "terms": ["piano transcription"]}),
            response({"items": [
                {"id": "E999", "kind": "直接相关", "reason": "虚构"},
                {"id": "E1", "kind": "直接相关", "reason": "时间建模", "page": 99},
                {"id": "E1", "kind": "辅助参考", "reason": "重复"}]})]
        *_, rows = agent.run("钢琴转录", [PAPER], "fake", allow_review=True)
        self.assertEqual(rows, [("直接相关", PAPER, 5, TEXT, "时间建模")])
        calls = conn.request.call_args_list
        self.assertEqual(len(calls), 2)
        for call in calls:
            body = json.loads(call.kwargs["body"])
            self.assertEqual(body["model"], "Qwen/Qwen2.5-7B-Instruct")
            self.assertNotIn("private-dir", str(body))
        self.assertNotIn(TEXT, str(json.loads(calls[0].kwargs["body"])))
        self.assertIn(TEXT, str(json.loads(calls[1].kwargs["body"])))

    @patch("musicagent.siliconflow.http.client.HTTPSConnection")
    def test_question_only_and_rate_limit(self, https):
        conn = https.return_value
        conn.getresponse.return_value = response({"intent": "转录", "terms": ["piano"]})
        agent.run("钢琴转录", [PAPER], "fake", allow_review=False)
        self.assertEqual(conn.request.call_count, 1)
        conn.getresponse.return_value = MagicMock(status=429)
        _, _, notes, rows = agent.run("钢琴转录", [PAPER], "fake", allow_review=True)
        self.assertIn("429", str(notes))
        self.assertEqual(rows[0][0], "本地候选")
        self.assertEqual(conn.request.call_count, 2)

    def test_payload_caps(self):
        matches = [(PAPER, [(1, i, "x"*500, []) for i in range(4)])]*14
        ids = agent.make_evidence(matches)
        self.assertEqual(len(ids), 20)
        self.assertTrue(all(len(v[2]) <= 450 for v in ids.values()))

    @patch("musicagent.siliconflow.http.client.HTTPSConnection")
    def test_bad_response_and_no_key(self, https):
        https.return_value.getresponse.return_value = response([])
        with self.assertRaises(APIError):
            chat("fake", "test", {}, 20)
        https.reset_mock()
        *_, rows = agent.run("钢琴转录", [PAPER], None)
        self.assertTrue(rows)
        https.assert_not_called()

    def test_report_escapes_and_links(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(report, "OUTPUT", Path(tmp)):
            pdf = Path(tmp) / "测试 #1.pdf"
            pdf.touch()
            doc = Paper("title", "category", pdf, [])
            path = report.save_report("<script>", "test", "", [], [],
                                      [("直接相关",doc,3,"<script>","<script>")],MODEL)
            html = path.read_text("utf8")
            self.assertIn("%231.pdf#page=3", html)
            self.assertNotIn("<script>", html)


if __name__ == "__main__":
    unittest.main()
