# ZWEI (Zenith Work & Executive Intelligence)

**ZWEI** は、Discord上に常駐し、あなたの生活・研究・作業を24時間体制でフルサポートする「パーソナルAI統合秘書システム」です。
Gemini 2.5 Flashの高度な推論能力と、Google Workspace（Gmail, Calendar, Drive, Sheets）のAPIを統合し、ただのチャットボットを超えた「自律的で有能なアシスタント」として機能します。

## ✨ 主な機能 (Features)

### 🧠 高度な情報処理・学習
* **URLの自動要約**: DiscordにWebページのURLを貼り付けるだけで、Jina AI Readerを経由して内容（XなどのJS必須サイトも含む）を読み込み、3行で要約します。
* **PDF自動整理**: PDFファイルを送信すると、内容を読み取って記憶した上で、自動的にGoogle Drive（`ZWEI_Storage`）へ保管します。
* **長期記憶（Long-term Memory）**: 読み込ませた記事やPDFの内容は `knowledge.txt` に蓄積され、過去の文脈を踏まえた深い議論が可能です。

### 📅 タスク・スケジュール管理
* **予定の自然言語登録 (`!add_sche`)**: 「明日14時にゼミ」とチャットするだけで、AIが意図を解釈しGoogleカレンダーに自動登録します。
* **リマインダー・アラーム (`!remind`)**: 任意の時間を指定すると、ZWEIがバックグラウンドで時間を計測し、指定時刻にDMでお知らせします。
* **ToDo管理 (`!todo`)**: 簡易的なタスクリストをシステム内で管理できます。

### 📨 Google Workspace 連携
* **日次報告（Daily Brief）**: 毎朝決まった時間に、今日の予定、未読メールのサマリー、天気、残っているタスクをまとめて報告します。
* **緊急メールパトロール**: 15分間隔でGmailを巡回。AIが「緊急性が高い」と判断したメールのみ、即座にDiscordへ通知します。
* **研究日記 (`!journal`)**: 1日の終わりにZWEIと会話をするだけで、内容を「事実・感情・次の目標」に分解し、Google Sheetsへ自動で構造化して記録します。

### 🛠 システム管理・拡張性
* **OTAアップデート**: ZWEIの動作中に、Discord上で新しい `main.py` や `soul.md`（人格設定ファイル）を送信するだけで、サーバーにログインすることなくシステムを書き換え・更新できます。
* **稼働状況モニタリング (`!status`)**: VPSやサーバーのCPU・メモリ・ストレージ状況を監視・報告します。

---

## 🚀 導入方法 (Setup)

### 1. 必要な環境
* Python 3.9 以上
* Discord Bot Token
* Gemini API Key
* Google Cloud Platform プロジェクト（OAuth 2.0 クライアント ID）

### 2. インストール
```bash
git clone https://github.com/your-username/ZWEI.git
cd ZWEI
python3 -m venv venv
source venv/bin/activate
pip install discord.py google-generativeai google-api-python-client google-auth-httplib2 google-auth-oauthlib pymupdf beautifulsoup4 requests apscheduler pytz
```

### 3. 設定ファイルの準備
1. プロジェクトルートに `.env` ファイルを作成し、トークンを記述します。
   ```env
   DISCORD_TOKEN=your_discord_token
   GEMINI_API_KEY=your_gemini_api_key
   ```
2. Google Cloud Platformから取得した `credentials.json` を配置します。
3. `config.example.json` をコピーして `config.json` を作成し、ご自身の環境に合わせて編集します。

### 4. Googleアカウントの認証
ローカル環境で以下のコマンドを実行し、Googleアカウントとの連携（通行手形の発行）を行います。
```bash
python3 auth_drive.py your_account_alias
```
完了後、生成された `token_your_account_alias.json` がフォルダ内に配置されます。

### 5. 起動
```bash
python3 main.py
```
（※サーバーで24時間稼働させる場合は、付属の `run.sh` などを利用してバックグラウンドプロセスとして起動してください。）

## ⚠️ セキュリティに関する注意
ZWEIは「個人の生産性を最大化するための完全プライベートアシスタント」として設計されています。
Googleドライブの操作やシステム設定の変更（`!reboot`など）は、**Botのオーナー権限を持つユーザーからしか実行できない**ようにハードコードで保護されています。ご自身の個人サーバー以外での運用は推奨されません。

## 📜 License
This project is open-source and available under the MIT License.
