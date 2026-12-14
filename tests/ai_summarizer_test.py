"""Command Code Hy4 Flash 摘要呼叫與排程設定測試。"""

import importlib
import os
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

from src.ai_summarizer import AISummarizer, COMMAND_CODE_BASE_URL, DEFAULT_MODEL


ROOT = Path(__file__).resolve().parents[1]


def completion(text):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
    )


class RecordingCompletions:
    def __init__(self, effects):
        self.effects = list(effects)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        effect = self.effects.pop(0)
        if isinstance(effect, Exception):
            raise effect
        return effect


class RecordingClient:
    def __init__(self, effects):
        self.completions = RecordingCompletions(effects)
        self.chat = SimpleNamespace(completions=self.completions)

    @property
    def requests(self):
        return self.completions.requests


class AISummarizerConfigTest(unittest.TestCase):
    def test_default_client_uses_command_code_and_hy4_flash(self):
        env = {"CMD_API_KEY": "test-cmd-key"}
        with mock.patch.dict(os.environ, env, clear=True):
            bot = AISummarizer()

        self.assertEqual(bot.client.api_key, "test-cmd-key")
        self.assertEqual(
            str(bot.client.base_url).rstrip("/"),
            COMMAND_CODE_BASE_URL,
        )
        self.assertEqual(bot.client.max_retries, 0)
        self.assertEqual(bot.model, DEFAULT_MODEL)
        self.assertEqual(bot.model, "tencent/hy4-flash")

    def test_cmd_model_env_overrides_default(self):
        env = {"CMD_API_KEY": "test-cmd-key", "CMD_MODEL": "tencent/custom-model"}
        with mock.patch.dict(os.environ, env, clear=True):
            bot = AISummarizer()
        self.assertEqual(bot.model, "tencent/custom-model")

    def test_does_not_depend_on_deepseek_pricing(self):
        source = (ROOT / "src" / "ai_summarizer.py").read_text(encoding="utf-8")
        self.assertNotIn("deepseek_pricing", source)
        self.assertNotIn("DEEPSEEK_API_KEY", source)
        self.assertNotIn("api.deepseek.com", source)


class AISummarizerCallTest(unittest.TestCase):
    def test_summarize_sends_reasoning_effort_off_without_deepseek_extra_body(self):
        client = RecordingClient([completion("  繁體摘要內容  ")])
        bot = AISummarizer(client=client)

        summary = bot.summarize("測試標題", "<p>第一句</p>  <div>第二句</div>")

        self.assertEqual(summary, "繁體摘要內容")
        self.assertEqual(bot.success_count, 1)
        self.assertEqual(bot.fail_count, 0)
        self.assertEqual(len(client.requests), 1)

        req = client.requests[0]
        self.assertEqual(req["model"], "tencent/hy4-flash")
        self.assertEqual(req["reasoning_effort"], "off")
        self.assertFalse(req["stream"])
        self.assertNotIn("extra_body", req)
        self.assertIn("標題：測試標題", req["messages"][1]["content"])
        self.assertIn("內容：第一句 第二句", req["messages"][1]["content"])

    def test_system_prompt_requires_well_known_translation_with_original(self):
        client = RecordingClient([completion("摘要")])
        bot = AISummarizer(client=client)

        bot.summarize("標題", "正文")

        system_msg = client.requests[0]["messages"][0]
        self.assertEqual(system_msg["role"], "system")
        prompt = system_msg["content"]
        self.assertIn("140 字以內", prompt)
        self.assertIn("只輸出一段摘要", prompt)
        self.assertIn("必須保留事件主體", prompt)
        self.assertIn("客觀中立", prompt)
        self.assertIn("全文使用繁體中文", prompt)
        self.assertIn("作品、角色、人名、品牌、活動", prompt)
        self.assertIn("必須寫成「譯名（原文）」", prompt)
        self.assertIn("機動戰士高達（機動戦士ガンダム）", prompt)
        self.assertIn("沒有通行中文譯名時可保留原文，不要硬造譯名", prompt)
        self.assertNotIn("優先保留原文", prompt)
        self.assertNotIn("可用「中文譯名（原文）」", prompt)

    def test_retry_once_then_succeed(self):
        client = RecordingClient([TimeoutError("逾時"), completion("重試成功")])
        bot = AISummarizer(client=client)

        summary = bot.summarize("標題", "正文")

        self.assertEqual(summary, "重試成功")
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(bot.success_count, 1)
        self.assertEqual(bot.fail_count, 0)

    def test_api_failure_falls_back_to_simple_summary_after_two_attempts(self):
        client = RecordingClient([TimeoutError("一次"), TimeoutError("兩次")])
        bot = AISummarizer(client=client)

        summary = bot.summarize("標題", "<b>後備正文內容</b>")

        self.assertEqual(summary, "後備正文內容")
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(bot.success_count, 0)
        self.assertEqual(bot.fail_count, 1)

    def test_empty_completion_does_not_retry_and_uses_fallback(self):
        client = RecordingClient([completion("   "), completion("不該再叫")])
        bot = AISummarizer(client=client)

        summary = bot.summarize("標題", "後備正文")

        self.assertEqual(summary, "後備正文")
        self.assertEqual(len(client.requests), 1)
        self.assertEqual(bot.success_count, 0)
        self.assertEqual(bot.fail_count, 1)


class MainAndWorkflowConfigTest(unittest.TestCase):
    def _import_main(self):
        stubs = {}
        for mod_name in ("feedparser", "requests"):
            if mod_name not in sys.modules:
                stubs[mod_name] = ModuleType(mod_name)
        with mock.patch.dict(sys.modules, stubs):
            sys.modules.pop("main", None)
            return importlib.import_module("main")

    def test_main_requires_cmd_api_key_instead_of_deepseek(self):
        main_mod = self._import_main()

        with mock.patch.dict(
            os.environ,
            {
                "DISCORD_WEBHOOK_URL": "https://example.com/hook",
                "CMD_API_KEY": "test-key",
                "GIST_TOKEN": "token",
                "GIST_ID": "gist-id",
            },
            clear=True,
        ):
            main_mod.check_env_vars()

        with mock.patch.dict(
            os.environ,
            {
                "DISCORD_WEBHOOK_URL": "https://example.com/hook",
                "DEEPSEEK_API_KEY": "legacy-key",
                "GIST_TOKEN": "token",
                "GIST_ID": "gist-id",
            },
            clear=True,
        ):
            with self.assertRaises(SystemExit) as ctx:
                main_mod.check_env_vars()
            self.assertEqual(ctx.exception.code, 1)

    def test_workflow_uses_cmd_api_key_and_removes_peak_wait(self):
        text = (ROOT / ".github" / "workflows" / "rss-bot.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("cron: '23 16 * * *'", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("CMD_API_KEY: ${{ secrets.CMD_API_KEY }}", text)
        self.assertNotIn("DEEPSEEK_API_KEY", text)
        self.assertNotIn("WAIT_FOR_OFF_PEAK", text)
        self.assertNotIn("timeout-minutes: 300", text)
        self.assertIn("UTC", text)
        self.assertIn("東京", text)
        self.assertIn("香港", text)


if __name__ == "__main__":
    unittest.main()
