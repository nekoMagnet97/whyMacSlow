import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

import app


class OpenAITests(TestCase):
    def setUp(self):
        local_config = patch.object(app, "local_secrets", None)
        local_config.start()
        self.addCleanup(local_config.stop)

    def test_local_file_key_takes_precedence(self):
        config = SimpleNamespace(OPENAI_API_KEY=" local-key ")
        with patch.object(app, "local_secrets", config), patch.dict(
            "os.environ", {"OPENAI_API_KEY": "environment-key"}
        ):
            self.assertEqual(app.openai_key(), "local-key")

    def test_diagnosis_sends_minimized_evidence_and_reads_output(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "status": "completed",
            "output": [{"type": "reasoning"}, {"type": "message", "content": [
                {"type": "output_text", "text": '{"findings":["Low disk space."],"confidence":82}'},
            ]}],
        }).encode()
        snapshot = {"processes": [{"name": "Safari", "pid": 42, "cpu": 20}]}
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}), patch.object(
            app.OPENER, "open", return_value=response
        ) as send:
            self.assertEqual(app.model_response(snapshot)["confidence"], 82)
        request = send.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertIs(payload["store"], False)
        evidence = json.loads(payload["input"][0]["content"].split(": ", 1)[1])
        self.assertEqual(evidence["processes"], [{"name": "Safari", "cpu": 20}])

    def test_no_key_keeps_diagnosis_local(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}), patch.object(app.OPENER, "open") as send:
            with self.assertRaisesRegex(app.GPTUnavailable, "No OpenAI API key"):
                app.model_response({})
        send.assert_not_called()

    def test_follow_up_sends_history_and_reads_answer(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "status": "completed",
            "output": [{"type": "message", "content": [
                {"type": "output_text", "text": '{"answer":"Save your work and quit Safari normally."}'},
            ]}],
        }).encode()
        history = [{"role": "user", "content": "Is memory high?"},
                   {"role": "assistant", "content": "Safari has the largest memory total."}]
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}), patch.object(
            app.OPENER, "open", return_value=response
        ) as send:
            answer = app.model_response({"processes": []}, history, "What should I kill?")
        self.assertEqual(answer, "Save your work and quit Safari normally.")
        payload = json.loads(send.call_args.args[0].data)
        self.assertEqual(payload["input"][1:-1], history)
        self.assertEqual(payload["input"][-1]["content"], "What should I kill?")

    def test_timeout_falls_back_and_releases_model_lock(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}), patch.object(
            app.OPENER, "open", side_effect=TimeoutError
        ):
            with self.assertRaisesRegex(app.GPTUnavailable, "timed out"):
                app.model_response({"processes": []})
        self.assertFalse(app.MODEL_LOCK.locked())
