import os
import google.generativeai as genai
from typing import List, Dict
import fitz # PyMuPDF

class AIService:
    def __init__(self, api_key: str):
        if not api_key:
            print("Warning: No GEMINI_API_KEY provided.")
        else:
            genai.configure(api_key=api_key)
        # Initialize the underlying client
        self._client = genai.GenerativeModel(model_name='models/gemini-2.5-flash')
        self.model = self._client

        # Conversation history buffer (stores strings of past messages)
        self.chat_history = []

    @property
    def system_prompt(self):
        """Reads the AI persona continuously from soul.md so it updates dynamically."""
        try:
            import datetime
            import pytz
            jst = pytz.timezone('Asia/Tokyo')
            now_str = datetime.datetime.now(jst).strftime('%Y年%m月%d日 (%A) %H時%M分')
            
            with open(os.path.join(os.path.dirname(__file__), 'soul.md'), 'r', encoding='utf-8') as f:
                core = f.read()
            return f"{core}\n\n[System Info: あなたの現在の時間は {now_str} です。]"
        except Exception:
            return "あなたは、ユーザーのデジタル活動を補助する常駐型AI秘書「ZWEI（ツバイ）」です。"

    @property
    def document_context(self):
        """Reads the persistent knowledge context from knowledge.txt."""
        doc_store_file = os.path.join(os.path.dirname(__file__), 'knowledge.txt')
        if os.path.exists(doc_store_file):
            try:
                with open(doc_store_file, 'r', encoding='utf-8') as f:
                    return f.read()
            except Exception:
                pass
        return ""

    def process_pdf(self, file_path: str, filename: str) -> str:
        """Extracts text from a PDF and appends it to the persistent knowledge.txt file."""
        try:
            doc = fitz.open(file_path)
            extracted_text = ""
            for page in doc:
                extracted_text += page.get_text()
                
            new_text = f"\n--- Document {filename} ---\n{extracted_text}\n"
            
            # Save to persistent knowledge.txt
            doc_store_file = os.path.join(os.path.dirname(__file__), 'knowledge.txt')
            with open(doc_store_file, 'a', encoding='utf-8') as f:
                f.write(new_text)
                
            return f"先生、資料「{filename}」の内容を長期記憶フォルダ（knowledge.txt）に保存いたしました。"
        except Exception as e:
            return f"資料の読み込み中にエラーが発生しました: {e}"

    def get_weather(self, location="Gifu") -> str:
        """Fetches the weather forecast using wttr.in format."""
        try:
            import requests
            url = f"https://wttr.in/{location}?format=3&lang=ja"
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                weather_short = response.text.strip()
                return f"本日の{location}の天気: {weather_short}"
        except Exception:
            pass
        return "天気情報の取得に失敗しました。"

    def process_url(self, url: str) -> str:
        """Fetches a URL, extracts text using BeautifulSoup, and appends to persistent knowledge."""
        try:
            import requests
            from bs4 import BeautifulSoup
            
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
            }
            
            # Use Jina AI Reader to handle JS-heavy sites like x.com natively
            jina_url = f"https://r.jina.ai/{url}"
            response = requests.get(jina_url, headers=headers, timeout=15)
            
            if response.status_code == 200 and len(response.text) > 100:
                text = response.text
            else:
                # Fallback to direct request if Jina fails or blocks
                response = requests.get(url, headers=headers, timeout=10)
                response.raise_for_status()
                
                soup = BeautifulSoup(response.content, 'html.parser')
                
                # Remove script and style elements
                for script in soup(["script", "style"]):
                    script.decompose()
                    
                text = soup.get_text(separator=' ', strip=True)
            
            # Limit the text length to avoid exploding the knowledge base
            if len(text) > 10000:
                text = text[:10000] + "\n...(省略: 長すぎるためカットされました)"
                
            new_text = f"\n--- URL Document {url} ---\n{text}\n"
            
            doc_store_file = os.path.join(os.path.dirname(__file__), 'knowledge.txt')
            with open(doc_store_file, 'a', encoding='utf-8') as f:
                f.write(new_text)
                
            # Generate 3-point summary
            prompt = f"以下のテキストは指定されたURLからの抽出テキストです。この内容を3つの箇条書きで短く分かりやすく要約してください。\n\n{text[:5000]}"
            try:
                summary_response = self.model.generate_content(prompt)
                summary = summary_response.text.strip()
            except:
                summary = "（要約の生成に失敗しました）"
                
            return f"先生、リンク先のページを読み込み、記憶いたしました。\n\n**【3行まとめ】**\n{summary}"
        except Exception as e:
            return f"URLの読み込み中にエラーが発生しました: {e}"

    def classify_and_summarize_emails(self, emails: List[Dict]) -> str:
        """Uses AI to summarize a list of emails."""
        if not emails:
            return "新しいメールはありません。"

        email_text = "\n".join([f"件名: {e['subject']}\n送信者: {e['sender']}\n内容の抜粋: {e['snippet']}\n" for e in emails])
        
        prompt = f"""
{self.system_prompt}

以下のメールを受信しました。内容を重要度順に分類し、先生にとってわかりやすく要約して伝えてください。
対応が必要そうなもの（締切や依頼など）があれば、それも教えてください。

[受信メール]
{email_text}

出力はZWEIとしてのセリフ形式でお願いします。
"""
        try:
            response = self.model.generate_content(prompt)
            return response.text
        except Exception as e:
            print(f"AI Email Summarization Error: {e}")
            return "先生、申し訳ありません。メールの要約中にエラーが発生しました。"

    def evaluate_email_urgency(self, email: dict) -> dict:
        """Evaluates if an email is urgent or VIP."""
        sender = email.get("sender", "")
        subject = email.get("subject", "")
        snippet = email.get("snippet", "")
        
        prompt = f"""
以下のメールはあるユーザー宛てに届いた新着メールです。
送信者: {sender}
件名: {subject}
本文: {snippet}

このメールが「至急対応が必要なもの」「教授や重要人物からの直接の連絡」「何かトラブル・エラーの発生」「期限が迫っている重要な内容」であるかを判定してください。単なるプロモーションや急務ではない通知は NO と判定してください。

もし「至急・重要（VIP）」である場合、以下のJSON形式で出力してください。余計な文字列は含めないでください。
{{"urgent": true, "reason": "短い要約と、なぜ至急対応が必要なのかの理由"}}

重要でない場合は以下のように出力してください。
{{"urgent": false, "reason": ""}}
"""
        try:
            response = self.model.generate_content(prompt)
            import json
            import re
            match = re.search(r'\{.*\}', response.text, re.DOTALL)
            if match:
                return json.loads(match.group())
            return {"urgent": False, "reason": ""}
        except Exception:
            return {"urgent": False, "reason": ""}

    def extract_journal_data(self, text: str) -> dict:
        """Extracts structured journal data from user text."""
        prompt = f"""
以下のテキストは、ユーザーが一日の終わりに振り返り（日記・ジャーナリング）として発話した内容です。
これを分析し、以下の4つの項目に分類してJSON形式で出力してください。

1. "summary": 今日やったこと、起きたことの事実に基づく要約
2. "emotion": メンタル状態、感情、気づき、所感
3. "goal": 明日への課題、目標、次にやること
4. "feedback": 秘書として、この日記内容に対する労いや応援の短いあたたかいコメント

ユーザーのテキスト:
「{text}」

必ず以下のJSON形式のみを出力してください。余計な文字列は含めないでください。
{{
    "summary": "...",
    "emotion": "...",
    "goal": "...",
    "feedback": "..."
}}
"""
        try:
            response = self.model.generate_content(prompt)
            import json
            import re
            match = re.search(r'\{.*\}', response.text, re.DOTALL)
            if match:
                return json.loads(match.group())
            return {"summary": "解析失敗", "emotion": "", "goal": "", "feedback": "今日もお疲れ様でした！"}
        except Exception:
            return {"summary": "解析エラー", "emotion": "", "goal": "", "feedback": "今日もお疲れ様でした！"}

    def generate_daily_brief(self, schedule_text: str, email_summary: str, weather_text: str = "", tasks_text: str = "") -> str:
        """Generates the morning daily brief."""
        prompt = f"""
{self.system_prompt}

以下の情報を元に、先生に向けて素晴らしい朝の定期報告（モーニングブリーフィング）を作成してください。

[本日の天気]
{weather_text}

[本日のスケジュール]
{schedule_text}

[現在残っているタスク]
{tasks_text}

[新着メールの要約]
{email_summary}

秘書として、今日の天気や残務に気を配りつつ、今日の予定とメールの要件をわかりやすくまとめて伝えてください。
"""
        try:
            response = self.model.generate_content(prompt)
            return response.text
        except Exception as e:
            print(f"AI Prompt Error: {e}")
            return "先生、申し訳ありません。本日の報告をまとめる際にエラーが発生しました。"

    def generate_schedule_summary(self, calendar_text: str, emails: List[Dict], period_str: str) -> str:
        """Uses AI to summarize a list of calendar events and related emails."""
        
        email_text = "関連メールなし"
        if emails:
            email_text = "\n".join([f"件名: {e['subject']}\n送信者: {e['sender']}\n内容の抜粋: {e['snippet']}\n" for e in emails])

        prompt = f"""
{self.system_prompt}

先生から「{period_str}」の予定について確認の依頼がありました。
以下の「カレンダーに登録されている予定」と「最近のメールのやり取り」の両方を参照して、期間内のスケジュールを秘書としてわかりやすく整理して伝えてください。
メールの中に、予定に関連しそうな情報（ミーティングの調整、締切、課題など）が含まれていれば、カレンダーの予定と適宜結びつけて補足情報を教えてあげてください。
もしスケジュールに関連するメールが見当たらない場合は、カレンダーの予定をわかりやすく伝えるだけで構いません。

[カレンダーに登録されている予定]
{calendar_text}

[期間内の関連メール]
{email_text}

出力はZWEIとしてのセリフ形式でお願いします。
"""
        try:
            response = self.model.generate_content(prompt)
            return response.text
        except Exception as e:
            print(f"AI Schedule Summarization Error: {e}")
            return "先生、申し訳ありません。スケジュールの整理中にエラーが発生しました。"

    def chat(self, user_message: str) -> str:
        """Handles a regular chat message using the AI persona and context."""
        
        self.chat_history.append(f"ユーザー: {user_message}")
        
        # Keep only the last 20 messages (10 interactions)
        if len(self.chat_history) > 20:
            self.chat_history = self.chat_history[-20:]
            
        history_text = "\n".join(self.chat_history)
        
        prompt = f"""
{self.system_prompt}

以下はシステムが保持しているコンテキスト（資料や直近の出来事）です。
{self.document_context}

【これまでの会話履歴】
{history_text}

あなた（ZWEI）は上記の会話の流れを踏まえて、直前のユーザーの発言に対して返答を行ってください。アシスタントとして自然に振る舞い、ZWEIとしての返答のみを出力します。
"""
        try:
            response = self.model.generate_content(prompt)
            response_text = response.text
            self.chat_history.append(f"ZWEI: {response_text}")
            return response_text
        except Exception as e:
            # Revert the last user message append so it doesn't pollute history on error
            self.chat_history.pop()
            return "先生、通信状況が不安定なようです..."

    def parse_schedule_intent(self, text: str, current_time: str) -> dict:
        """Parses natural language into structured schedule data."""
        prompt = f"""
以下のテキストから、カレンダー登録用のスケジュール情報を抽出し、必ず指定のフォーマットの**JSONのみ**を出力してください。
現在の時刻（基準）は {current_time} です。これを基準に日付や時間を正確に計算し、ISO 8601形式（YYYY-MM-DDTHH:MM:SS）で出力してください。
時間は日本時間（Asia/Tokyo）を想定しています。
終了時間が指定されていない場合は、開始時間から1時間後に設定してください。
終了時間だけが示されている場合（例：「午前中」「〜12時まで」など）は妥当な開始時間と終了時間を推測してください。

テキスト: "{text}"

出力JSONフォーマット（これ以外の文章は一切含めないでください）:
{{
  "summary": "スケジュールのタイトル",
  "start_dt": "2026-04-11T14:00:00",
  "end_dt": "2026-04-11T15:00:00"
}}
"""
        try:
            response = self.model.generate_content(prompt)
            raw = response.text.strip()
            if raw.startswith("```json"):
                raw = raw[7:]
            elif raw.startswith("```"):
                raw = raw[3:]
            if raw.endswith("```"):
                raw = raw[:-3]
            
            import json
            data = json.loads(raw.strip())
            return data
        except Exception as e:
            print(f"AI Parse Schedule Error: {e}")
            return None

    def parse_reminder_intent(self, text: str, current_time: str) -> dict:
        """Parses natural language into structured reminder data."""
        prompt = f"""
以下のテキストから、リマインダー・アラーム設定用の情報を抽出し、必ず指定のフォーマットの**JSONのみ**を出力してください。
現在の時刻（基準）は {current_time} です。これを基準に「何時に鳴らすべきか」を計算し、ISO 8601形式（YYYY-MM-DDTHH:MM:SS）で出力してください。
時間は日本時間（Asia/Tokyo）を想定しています。
また、リマインドの内容（何をお知らせするか）を短くまとめてください。

テキスト: "{text}"

出力JSONフォーマット（これ以外の文章は一切含めないでください）:
{{
  "message": "カップ麺のタイマー（3分経過しました）",
  "run_at": "2026-04-11T14:03:00"
}}
"""
        try:
            response = self.model.generate_content(prompt)
            raw = response.text.strip()
            if raw.startswith("```json"):
                raw = raw[7:]
            elif raw.startswith("```"):
                raw = raw[3:]
            if raw.endswith("```"):
                raw = raw[:-3]
            
            import json
            data = json.loads(raw.strip())
            return data
        except Exception as e:
            print(f"AI Parse Reminder Error: {e}")
            return None
