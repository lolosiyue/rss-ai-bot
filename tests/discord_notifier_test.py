"""Discord 通知模組 footer 與模型顯示測試。"""

import json
import unittest
from unittest import mock

from src.discord_notifier import DiscordNotifier


class DiscordNotifierFooterTest(unittest.TestCase):
    def _send_and_capture_embeds(self, articles):
        notifier = DiscordNotifier("https://discord.example/webhook")
        fake_response = mock.Mock(status_code=204, text="")

        with (
            mock.patch("src.discord_notifier.requests.post", return_value=fake_response) as post_mock,
            mock.patch("src.discord_notifier.time.sleep"),
        ):
            notifier.send_articles(articles)

        self.assertEqual(post_mock.call_count, 1)
        payload = json.loads(post_mock.call_args.kwargs["data"])
        return payload["embeds"]

    def test_footer_shows_primary_model_name(self):
        embeds = self._send_and_capture_embeds(
            [
                {
                    "title": "新聞一",
                    "summary": "摘要內容",
                    "source": "4Gamers",
                    "link": "https://example.com/1",
                    "summary_model": "tencent/hy4-flash",
                }
            ]
        )

        self.assertEqual(
            embeds[0]["footer"]["text"],
            "來源: 4Gamers | AI: tencent/hy4-flash",
        )

    def test_footer_shows_fallback_deepseek_model_name(self):
        embeds = self._send_and_capture_embeds(
            [
                {
                    "title": "新聞二",
                    "summary": "後備摘要內容",
                    "source": "4Gamers",
                    "link": "https://example.com/2",
                    "summary_model": "deepseek/deepseek-v4-flash",
                }
            ]
        )

        self.assertEqual(
            embeds[0]["footer"]["text"],
            "來源: 4Gamers | AI: deepseek/deepseek-v4-flash",
        )

    def test_footer_does_not_claim_model_when_using_simple_summary(self):
        embeds = self._send_and_capture_embeds(
            [
                {
                    "title": "新聞三",
                    "summary": "原文節錄",
                    "source": "4Gamers",
                    "link": "https://example.com/3",
                    "summary_model": None,
                },
                {
                    "title": "新聞四",
                    "summary": "原文節錄二",
                    "source": "TechNews",
                    "link": "https://example.com/4",
                },
            ]
        )

        self.assertEqual(embeds[0]["footer"]["text"], "來源: 4Gamers | 簡單摘要")
        self.assertEqual(embeds[1]["footer"]["text"], "來源: TechNews | 簡單摘要")
        for embed in embeds:
            footer = embed["footer"]["text"]
            self.assertNotIn("DeepSeek", footer)
            self.assertNotIn("AI:", footer)

    def test_mixed_batch_preserves_each_article_actual_model(self):
        embeds = self._send_and_capture_embeds(
            [
                {
                    "title": "主模型成功",
                    "summary": "摘要一",
                    "source": "巴哈姆特",
                    "link": "https://example.com/a",
                    "summary_model": "tencent/hy4-flash",
                },
                {
                    "title": "後備模型成功",
                    "summary": "摘要二",
                    "source": "4Gamers",
                    "link": "https://example.com/b",
                    "summary_model": "deepseek/deepseek-v4-flash",
                },
                {
                    "title": "兜底摘要",
                    "summary": "原文截斷",
                    "source": "IT之家",
                    "link": "https://example.com/c",
                    "summary_model": None,
                },
            ]
        )

        self.assertEqual(
            [e["footer"]["text"] for e in embeds],
            [
                "來源: 巴哈姆特 | AI: tencent/hy4-flash",
                "來源: 4Gamers | AI: deepseek/deepseek-v4-flash",
                "來源: IT之家 | 簡單摘要",
            ],
        )


if __name__ == "__main__":
    unittest.main()
