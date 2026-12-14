# 🤖 RSS AI Bot

自動抓取 RSS 訂閱源、使用 AI 總結文章、推送到 Discord。

## ✨ 特色

- 🤖 AI 自動總結文章重點
- 📰 支援多個 RSS 源
- 🔔 自動推送到 Discord
- 💰 完全免費（使用 GitHub Actions）
- 🔄 自動去重（不會重複推送）

## 🚀 快速開始

### 1. Fork 這個專案

點擊右上角的 Fork 按鈕

### 2. 設定 Secrets

前往 Settings → Secrets and variables → Actions → New repository secret

新增以下 Secrets：

- `DISCORD_WEBHOOK_URL`: Discord Webhook URL
- `DEEPSEEK_API_KEY`: Deepseek API Key
- `GEMINI_API_KEY`: Google Gemini API Key
- `GIST_TOKEN`: GitHub Personal Access Token
- `GIST_ID`: GitHub Gist ID
- `NVIDIA_API_KEY`: NVIDIA API Key

### 3. 啟用 Actions

前往 Actions 標籤，點擊 "I understand my workflows, go ahead and enable them"

### 4. 測試執行

Actions → RSS AI Bot → Run workflow

## 📝 自訂 RSS 源

編輯 `config/feeds.json`：

\`\`\`json
{
  "feeds": [
    {
      "name": "你的網站",
      "url": "https://example.com/feed",
      "category": "分類"
    }
  ]
}
\`\`\`

## 📅 執行頻率

每日香港時間 00:23（UTC 16:23）排程一次，每批最多 60 篇。GitHub Actions 可能延遲啟動。

工作流程設定 `WAIT_FOR_OFF_PEAK=1`。每次 DeepSeek 請求和重試前均檢查實際時間。
若撞上尖峰，保留當前批次在記憶體中，等到香港時間 12:00 或 18:00 後再檢查並繼續。
等待期間佔用 runner，整個作業限時 300 分鐘，並禁止並行執行。若作業中斷，未儲存的文章只能從後續 RSS 重新取得。
本機未設定此變數時，尖峰仍直接略過。

## 📄 授權

MIT License
