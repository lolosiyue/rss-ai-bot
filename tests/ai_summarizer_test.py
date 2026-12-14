"""Command Code Hy4 Flash 摘要呼叫與排程設定測試。"""

import importlib
import os
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

from src.ai_summarizer import (
    AISummarizer,
    COMMAND_CODE_BASE_URL,
    DEFAULT_FALLBACK_MODEL,
    DEFAULT_MODEL,
)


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
        self.assertEqual(bot.fallback_model, DEFAULT_FALLBACK_MODEL)
        self.assertEqual(bot.fallback_model, "deepseek/deepseek-v4-flash")

    def test_cmd_model_env_overrides_default(self):
        env = {"CMD_API_KEY": "test-cmd-key", "CMD_MODEL": "tencent/custom-model"}
        with mock.patch.dict(os.environ, env, clear=True):
            bot = AISummarizer()
        self.assertEqual(bot.model, "tencent/custom-model")
        self.assertEqual(bot.fallback_model, "deepseek/deepseek-v4-flash")

    def test_cmd_fallback_model_env_overrides_default(self):
        env = {
            "CMD_API_KEY": "test-cmd-key",
            "CMD_FALLBACK_MODEL": "deepseek/deepseek-v4.1-flash",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            bot = AISummarizer()
        self.assertEqual(bot.model, "tencent/hy4-flash")
        self.assertEqual(bot.fallback_model, "deepseek/deepseek-v4.1-flash")

    def test_does_not_depend_on_deepseek_pricing(self):
        source = (ROOT / "src" / "ai_summarizer.py").read_text(encoding="utf-8")
        self.assertNotIn("deepseek_pricing", source)
        self.assertNotIn("DEEPSEEK_API_KEY", source)
        self.assertNotIn("api.deepseek.com", source)


class AISummarizerCallTest(unittest.TestCase):
    def test_summarize_sends_reasoning_effort_off_without_deepseek_extra_body(self):
        client = RecordingClient([completion("  繁體摘要內容  ")])
        bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model(
            "測試標題", "<p>第一句</p>  <div>第二句</div>"
        )

        self.assertEqual(summary, "繁體摘要內容")
        self.assertEqual(used_model, "tencent/hy4-flash")
        self.assertEqual(bot.last_model, "tencent/hy4-flash")
        self.assertEqual(bot.success_count, 1)
        self.assertEqual(bot.fallback_count, 0)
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

        summary, used_model = bot.summarize_with_model("標題", "正文")

        self.assertEqual(summary, "重試成功")
        self.assertEqual(used_model, "tencent/hy4-flash")
        self.assertEqual(bot.last_model, "tencent/hy4-flash")
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(
            [r["model"] for r in client.requests],
            ["tencent/hy4-flash", "tencent/hy4-flash"],
        )
        self.assertEqual(bot.success_count, 1)
        self.assertEqual(bot.fallback_count, 0)
        self.assertEqual(bot.fail_count, 0)

    def test_api_failure_after_retries_falls_back_to_deepseek_with_same_prompt(self):
        client = RecordingClient(
            [
                TimeoutError("一次"),
                TimeoutError("兩次"),
                completion("  後備 DeepSeek 摘要  "),
            ]
        )
        bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model("測試標題", "<p>測試內文</p>")

        self.assertEqual(summary, "後備 DeepSeek 摘要")
        self.assertEqual(used_model, "deepseek/deepseek-v4-flash")
        self.assertEqual(bot.last_model, "deepseek/deepseek-v4-flash")
        self.assertEqual(len(client.requests), 3)
        self.assertEqual(
            [r["model"] for r in client.requests],
            [
                "tencent/hy4-flash",
                "tencent/hy4-flash",
                "deepseek/deepseek-v4-flash",
            ],
        )
        self.assertEqual(
            client.requests[2]["messages"], client.requests[0]["messages"]
        )
        self.assertEqual(client.requests[2]["reasoning_effort"], "off")
        self.assertEqual(client.requests[2]["temperature"], 0.3)
        self.assertEqual(client.requests[2]["max_tokens"], 400)
        self.assertFalse(client.requests[2]["stream"])
        self.assertEqual(bot.success_count, 1)
        self.assertEqual(bot.fallback_count, 1)
        self.assertEqual(bot.fail_count, 0)

    def test_api_failure_on_primary_and_fallback_uses_simple_summary(self):
        client = RecordingClient(
            [TimeoutError("一次"), TimeoutError("兩次"), RuntimeError("後備失敗")]
        )
        bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model("標題", "<b>後備正文內容</b>")

        self.assertEqual(summary, "後備正文內容")
        self.assertIsNone(used_model)
        self.assertIsNone(bot.last_model)
        self.assertEqual(len(client.requests), 3)
        self.assertEqual(
            [r["model"] for r in client.requests],
            [
                "tencent/hy4-flash",
                "tencent/hy4-flash",
                "deepseek/deepseek-v4-flash",
            ],
        )
        self.assertEqual(bot.success_count, 0)
        self.assertEqual(bot.fallback_count, 0)
        self.assertEqual(bot.fail_count, 1)

    def test_empty_completion_skips_primary_retry_and_uses_fallback_model(self):
        client = RecordingClient([completion("   "), completion("DeepSeek 補上摘要")])
        bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model("標題", "後備正文")

        self.assertEqual(summary, "DeepSeek 補上摘要")
        self.assertEqual(used_model, "deepseek/deepseek-v4-flash")
        self.assertEqual(bot.last_model, "deepseek/deepseek-v4-flash")
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(
            [r["model"] for r in client.requests],
            ["tencent/hy4-flash", "deepseek/deepseek-v4-flash"],
        )
        self.assertEqual(bot.success_count, 1)
        self.assertEqual(bot.fallback_count, 1)
        self.assertEqual(bot.fail_count, 0)

    def test_empty_completion_on_primary_and_fallback_uses_simple_summary(self):
        client = RecordingClient([completion("   "), completion("  ")])
        bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model("標題", "後備正文")

        self.assertEqual(summary, "後備正文")
        self.assertIsNone(used_model)
        self.assertIsNone(bot.last_model)
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(bot.success_count, 0)
        self.assertEqual(bot.fallback_count, 0)
        self.assertEqual(bot.fail_count, 1)

    def test_refusal_triggers_deepseek_fallback_with_same_prompt(self):
        refusal = (
            "Sorry, I haven't learned how to answer this question yet "
            "and cannot provide relevant information at this time."
        )
        client = RecordingClient([completion(refusal), completion("4Gamers 新聞繁中摘要")])
        bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model("成人向新聞標題", "新聞內文")

        self.assertEqual(summary, "4Gamers 新聞繁中摘要")
        self.assertEqual(used_model, "deepseek/deepseek-v4-flash")
        self.assertEqual(bot.last_model, "deepseek/deepseek-v4-flash")
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(
            [r["model"] for r in client.requests],
            ["tencent/hy4-flash", "deepseek/deepseek-v4-flash"],
        )
        self.assertEqual(
            client.requests[1]["messages"], client.requests[0]["messages"]
        )
        self.assertEqual(client.requests[1]["reasoning_effort"], "off")
        self.assertEqual(bot.success_count, 1)
        self.assertEqual(bot.fallback_count, 1)
        self.assertEqual(bot.fail_count, 0)

    def test_refusal_on_primary_and_fallback_uses_simple_summary(self):
        refusal = (
            "Sorry, I haven't learned how to answer this question yet "
            "and cannot provide relevant information at this time."
        )
        client = RecordingClient(
            [completion(refusal), completion("I'm sorry, I cannot summarize this content.")]
        )
        bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model("成人向新聞標題", "<p>原文節錄內容</p>")

        self.assertEqual(summary, "原文節錄內容")
        self.assertIsNone(used_model)
        self.assertIsNone(bot.last_model)
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(bot.success_count, 0)
        self.assertEqual(bot.fallback_count, 0)
        self.assertEqual(bot.fail_count, 1)

    def test_refusal_detection_does_not_misclassify_normal_summaries(self):
        explicit_refusals = [
            "Sorry, I haven't learned how to answer this question yet and cannot provide relevant information at this time.",
            "  sorry, I haven't learned how to answer this question yet. ",
            "I'm sorry, I cannot assist with that request.",
            "Sorry, I can't summarize this content.",
            "I cannot fulfill this request.",
            "抱歉，我还没有学会如何回答这个问题，暂时无法提供相关信息。",
            "很抱歉，我暫時無法總結這篇文章的內容。",
            "作為一個 AI 助手，我無法處理此請求。",
        ]
        for text in explicit_refusals:
            self.assertTrue(
                AISummarizer._is_refusal(text), f"應該判定為拒答: {text}"
            )

        normal_summaries = [
            "4Gamers 報導成人向視覺小說新作將於夏季在 Steam 發售，支援繁體中文。",
            "研究發現大型語言模型常回覆「Sorry, I haven't learned how to answer this question yet」，引發社群討論。",
            "任天堂表示對延期深感抱歉，目前無法提供更多發售資訊。",
            "「抱歉，我無法回應尚未公布的專案」製作人在訪談中表示新作仍在開發。",
            "騰訊混元與 DeepSeek 發布新版模型，重點強化長文摘要速度。",
        ]
        for text in normal_summaries:
            self.assertFalse(
                AISummarizer._is_refusal(text), f"不應誤判正常摘要: {text}"
            )

        client = RecordingClient([completion(normal_summaries[1])])
        bot = AISummarizer(client=client)
        summary, used_model = bot.summarize_with_model("AI 拒答研究", "內文")
        self.assertEqual(summary, normal_summaries[1])
        self.assertEqual(used_model, "tencent/hy4-flash")
        self.assertEqual(len(client.requests), 1)

    def test_same_primary_and_fallback_skips_duplicate_fallback_request(self):
        client = RecordingClient([completion("   "), completion("不該被叫")])
        env = {
            "CMD_API_KEY": "test-cmd-key",
            "CMD_MODEL": "deepseek/deepseek-v4-flash",
            "CMD_FALLBACK_MODEL": "deepseek/deepseek-v4-flash",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            bot = AISummarizer(client=client)

        summary, used_model = bot.summarize_with_model("標題", "後備正文")

        self.assertEqual(summary, "後備正文")
        self.assertIsNone(used_model)
        self.assertEqual(len(client.requests), 1)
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

    def test_main_propagates_actual_summary_model_to_notifier(self):
        main_mod = self._import_main()

        articles = [
            {
                "id": "a1",
                "title": "主模型文章",
                "content": "內容一",
                "source": "4Gamers",
                "link": "https://example.com/1",
            },
            {
                "id": "a2",
                "title": "後備模型文章",
                "content": "內容二",
                "source": "4Gamers",
                "link": "https://example.com/2",
            },
            {
                "id": "a3",
                "title": "兜底文章",
                "content": "內容三",
                "source": "4Gamers",
                "link": "https://example.com/3",
            },
        ]

        fake_storage = mock.Mock()
        fake_storage.load_read_articles.return_value = []
        fake_fetcher = mock.Mock()
        fake_fetcher.fetch_all.return_value = articles
        fake_summarizer = mock.Mock()
        fake_summarizer.summarize_with_model.side_effect = [
            ("摘要一", "tencent/hy4-flash"),
            ("摘要二", "deepseek/deepseek-v4-flash"),
            ("內容三", None),
        ]
        fake_notifier = mock.Mock()

        env = {
            "DISCORD_WEBHOOK_URL": "https://example.com/hook",
            "CMD_API_KEY": "test-key",
            "GIST_TOKEN": "token",
            "GIST_ID": "gist-id",
        }
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(main_mod, "load_config", return_value={"feeds": []}),
            mock.patch.object(main_mod, "Storage", return_value=fake_storage),
            mock.patch.object(main_mod, "RSSFetcher", return_value=fake_fetcher),
            mock.patch.object(main_mod, "AISummarizer", return_value=fake_summarizer),
            mock.patch.object(main_mod, "DiscordNotifier", return_value=fake_notifier),
        ):
            main_mod.main()

        fake_notifier.send_articles.assert_called_once()
        sent_articles = fake_notifier.send_articles.call_args[0][0]
        self.assertEqual(
            [(a["id"], a["summary"], a["summary_model"]) for a in sent_articles],
            [
                ("a1", "摘要一", "tencent/hy4-flash"),
                ("a2", "摘要二", "deepseek/deepseek-v4-flash"),
                ("a3", "內容三", None),
            ],
        )


if __name__ == "__main__":
    unittest.main()
