"""AI 總結模組 - Command Code Hy4 Flash 為主、DeepSeek 後備"""

import os
import re
from typing import Optional, Tuple

from openai import OpenAI

COMMAND_CODE_BASE_URL = "https://api.commandcode.ai/provider/v1"
DEFAULT_MODEL = "tencent/hy4-flash"
DEFAULT_FALLBACK_MODEL = "deepseek/deepseek-v4-flash"

SYSTEM_PROMPT = (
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
)

# 只匹配明確的 AI 自我拒答句（錨定開頭），避免誤判報導拒答或道歉內容的正常新聞摘要。
_REFUSAL_PATTERNS = (
    re.compile(
        r"^(?:i(?:'m|\s+am)\s+)?sorry[,.!]?\s+i\s+haven'?t\s+learned\s+how\s+to\s+answer\s+this\s+question",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:i(?:'m|\s+am)\s+)?sorry[,.!]?\s+(?:but\s+)?i\s+(?:can(?:'?t|not)|am\s+unable\s+to)\s+"
        r"(?:assist|help|fulfill|comply|answer|provide|summarize|process|generate)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^i\s+(?:can(?:'?t|not)|am\s+unable\s+to)\s+"
        r"(?:assist\s+with|help\s+with|fulfill|comply\s+with|answer\s+this|"
        r"provide\s+relevant\s+information|summarize\s+this|process\s+this)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^as\s+an\s+ai\b.*\b(?:can(?:'?t|not)|unable\s+to)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:很)?(?:抱歉|對不起|对不起)[，,、。！!\s]*"
        r"(?:我(?:還|还)?(?:沒有|没有|沒|没)(?:學會|学会)如何回答(?:這個|这个|此)?(?:問題|问题)|"
        r"我(?:暫時|暂时)?(?:無法|无法|不能)(?:回答|處理|处理|提供|摘要|總結|总结|協助|协助))"
    ),
    re.compile(
        r"^(?:作為|作为)(?:一個|一个)?\s*AI(?:\s*(?:語言模型|语言模型|助手))?[，,、\s]*"
        r"我(?:暫時|暂时)?(?:無法|无法|不能)"
    ),
    re.compile(
        r"^我(?:暫時|暂时)?(?:無法|无法|不能)(?:回答|處理|处理|提供|摘要|總結|总结)"
        r"(?:這|这|此|該|该|相關|相关)(?:個|个|篇|些|類|类)?(?:文章的?)?(?:問題|问题|內容|内容|資訊|信息|請求|请求)"
    ),
)


class AISummarizer:
    """AI 文章總結器（Command Code / Hy4 Flash 為主、DeepSeek 後備）"""

    # 主模型：首次 + 1 次重試；SDK 重試設為 0，由本模組統一控制重試次數。
    _ATTEMPTS = 2
    # 後備模型：補做 1 次。
    _FALLBACK_ATTEMPTS = 1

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
        self.fallback_model = (
            os.getenv("CMD_FALLBACK_MODEL") or DEFAULT_FALLBACK_MODEL
        )

        self.last_model: Optional[str] = None
        self.success_count = 0
        self.fallback_count = 0
        self.fail_count = 0

    def summarize(self, title: str, content: str) -> str:
        """總結文章。"""
        summary, _ = self.summarize_with_model(title, content)
        return summary

    def summarize_with_model(
        self, title: str, content: str
    ) -> Tuple[str, Optional[str]]:
        """總結文章並回傳 (摘要, 實際產出摘要的模型 ID；簡單摘要兜底時模型為 None)。"""
        content = self._clean_html(content)
        content = content[:6000]
        messages = self._build_messages(title, content)

        summary, reason = self._request_summary(
            self.model, messages, attempts=self._ATTEMPTS
        )
        if summary:
            self.success_count += 1
            self.last_model = self.model
            return summary, self.model

        if self.fallback_model and self.fallback_model != self.model:
            print(
                f"🔁 主模型 {self.model} 未產出有效摘要（{reason}），改用後備模型 {self.fallback_model}"
            )
            fallback_summary, _ = self._request_summary(
                self.fallback_model, messages, attempts=self._FALLBACK_ATTEMPTS
            )
            if fallback_summary:
                self.success_count += 1
                self.fallback_count += 1
                self.last_model = self.fallback_model
                return fallback_summary, self.fallback_model

        self.fail_count += 1
        self.last_model = None
        return self._simple_summary(content), None

    def _build_messages(self, title: str, content: str):
        return [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": f"標題：{title}\n\n內容：{content}",
            },
        ]

    def _request_summary(
        self, model: str, messages, attempts: int
    ) -> Tuple[Optional[str], Optional[str]]:
        """呼叫指定模型，回傳 (有效摘要, 失敗原因)。"""
        for attempt in range(attempts):
            try:
                response = self.client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=0.3,
                    max_tokens=400,
                    stream=False,
                    reasoning_effort="off",
                )
            except Exception as e:
                print(f"❌ Command Code API 錯誤 ({model}): {e}")
                if attempt + 1 < attempts:
                    continue
                return None, "api_error"

            choices = getattr(response, "choices", None) or []
            raw_content = choices[0].message.content if choices else ""
            summary = (raw_content or "").strip()
            if not summary:
                print(f"❌ Command Code 回傳空摘要 ({model})")
                return None, "empty"

            if self._is_refusal(summary):
                print(f"⚠️ Command Code 回傳拒答 ({model}): {summary[:120]}")
                return None, "refusal"

            return summary, None

        return None, "api_error"

    @classmethod
    def _is_refusal(cls, text: str) -> bool:
        """判斷輸出是否為明確的 AI 拒答句。"""
        normalized = re.sub(r"\s+", " ", text).strip()
        if not normalized:
            return False
        return any(pattern.search(normalized) for pattern in _REFUSAL_PATTERNS)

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
            if self.fallback_count > 0:
                print(f"   其中後備模型成功：{self.fallback_count}/{total}")
            print(f"   失敗：{self.fail_count}/{total}")
