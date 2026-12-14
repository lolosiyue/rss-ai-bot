"""AI 總結模組 - Command Code Hy4 Flash 版"""

import os
import re

from openai import OpenAI

COMMAND_CODE_BASE_URL = "https://api.commandcode.ai/provider/v1"
DEFAULT_MODEL = "tencent/hy4-flash"


class AISummarizer:
    """AI 文章總結器（Command Code / Hy4 Flash）"""

    # 首次 + 1 次重試；SDK 重試設為 0，由本模組統一控制重試次數。
    _ATTEMPTS = 2

    def __init__(self, client=None):
        if client is None:
            self.client = OpenAI(
                api_key=os.getenv("CMD_API_KEY"),
                base_url=COMMAND_CODE_BASE_URL,
                timeout=45.0,
                max_retries=0,
            )
        else:
            self.client = client
        self.model = os.getenv("CMD_MODEL") or DEFAULT_MODEL

        self.success_count = 0
        self.fail_count = 0

    def summarize(self, title: str, content: str) -> str:
        """總結文章。"""
        content = self._clean_html(content)
        content = content[:6000]

        for attempt in range(self._ATTEMPTS):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                """# 角色與任務
                                你是一位專業的新聞摘要助手。請閱讀以下文章，將重點摘要並翻譯為繁體中文。

                                # 嚴格約束條件
                                1. 總字數嚴格控制在 140 字以內。
                                2. 只輸出一段摘要，不要標題、條列、前言或結語。
                                3. 必須保留事件主體、重要技術細節、數字、產品名稱、時間、地點與結果。
                                4. 語氣必須客觀中立，只陳述文章內容，不得推測、評論或延伸。
                                5. 全文使用繁體中文；專有名詞（作品、角色、人名、品牌、活動）若有大眾知道的繁體中文譯名，必須寫成「譯名（原文）」，例如「機動戰士高達（機動戦士ガンダム）」；沒有通行中文譯名時可保留原文，不要硬造譯名。
                                6. 若內容過長，優先刪除背景、形容詞與重複資訊，保留最重要事實。


                                # 待摘要文章"""
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"標題：{title}\n\n內容：{content}",
                        },
                    ],
                    temperature=0.3,
                    max_tokens=400,
                    stream=False,
                    reasoning_effort="off",
                )
            except Exception as e:
                print(f"❌ Command Code API 錯誤: {e}")
                if attempt + 1 < self._ATTEMPTS:
                    continue
                self.fail_count += 1
                return self._simple_summary(content)

            summary = (response.choices[0].message.content or "").strip()
            if summary:
                self.success_count += 1
                return summary

            print("❌ Command Code 回傳空摘要")
            self.fail_count += 1
            return self._simple_summary(content)

    def _simple_summary(self, content: str) -> str:
        """簡單摘要（當 AI API 失敗時）"""
        summary = content[:180].strip()
        if len(content) > 180:
            summary += "..."
        return summary

    def _clean_html(self, text: str) -> str:
        """清理 HTML 標籤"""
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def print_stats(self):
        """印出統計資訊"""
        total = self.success_count + self.fail_count
        if total > 0:
            print("\n📊 AI 總結統計：")
            success_rate = (self.success_count / total) * 100
            print(f"   成功：{self.success_count}/{total} ({success_rate:.1f}%)")
            print(f"   失敗：{self.fail_count}/{total}")
