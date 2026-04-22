import os
import json
import discord
from discord.ext import commands
from dotenv import load_dotenv
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import aiohttp
import asyncio

from google_service import GoogleService
from ai_service import AIService

# Load environment variables
load_dotenv()
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')

# Initialize Discord Intents
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)

# Load / Save Configuration
CONFIG_FILE = 'config.json'
default_config = {
    "daily_target": "tusq_26@iamas.ac.jp",
    "daily_brief_hour": 14,
    "daily_brief_minute": 0
}

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
                # Merge loaded with default to ensure keys exist
                return {**default_config, **loaded}
        except:
            pass
    return default_config

def save_config(config_data):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config_data, f, indent=4, ensure_ascii=False)

config = load_config()

# Initialize Services
google_service = GoogleService()
ai_service = AIService(api_key=GEMINI_API_KEY)

# Scheduler for daily briefs
import pytz
scheduler = AsyncIOScheduler(timezone=pytz.timezone('Asia/Tokyo'))

@bot.event
async def on_ready():
    print(f'Logged in as {bot.user.name} ({bot.user.id})')
    print('ZWEI is now active.')
    
    # Start the scheduler
    if not scheduler.running:
        scheduler.add_job(send_daily_brief, 'cron', hour=config["daily_brief_hour"], minute=config["daily_brief_minute"], id='daily_brief')
        scheduler.add_job(check_urgent_emails, 'interval', minutes=15, id='urgent_email_patrol')
        scheduler.start()
        
    await load_and_schedule_reminders()

TASKS_FILE = 'tasks.json'
ALIASES_FILE = 'aliases.json'
REMINDERS_FILE = 'reminders.json'
seen_email_ids = set()

def load_reminders():
    if os.path.exists(REMINDERS_FILE):
        try:
            with open(REMINDERS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            pass
    return {}

def save_reminders(data):
    with open(REMINDERS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

async def trigger_reminder(rem_id: str, message: str):
    app_info = await bot.application_info()
    owner = app_info.owner
    if owner:
        await owner.send(f"⏰ **【ZWEI リマインダー】**\n先生、お時間となりました。\n「{message}」")
    
    # Remove from reminders.json
    rems = load_reminders()
    if rem_id in rems:
        del rems[rem_id]
        save_reminders(rems)

async def load_and_schedule_reminders():
    rems = load_reminders()
    import datetime
    import pytz
    jst = pytz.timezone('Asia/Tokyo')
    now = datetime.datetime.now(jst)
    
    to_delete = []
    for rem_id, data in list(rems.items()):
        run_at_str = data.get('run_at')
        message = data.get('message', '')
        try:
            dt = datetime.datetime.strptime(run_at_str, '%Y-%m-%dT%H:%M:%S')
            dt = jst.localize(dt)
                
            if dt > now:
                scheduler.add_job(trigger_reminder, 'date', run_date=dt, args=[rem_id, message], id=f'rem_{rem_id}')
            else:
                # Trigger immediately for missed alarms
                asyncio.create_task(trigger_reminder(rem_id, f"【遅延報告】{message}"))
        except Exception as e:
            print(f"Failed to schedule reminder {rem_id}: {e}")
            to_delete.append(rem_id)
            
    for d in to_delete:
        if d in rems:
            del rems[d]
    if to_delete:
        save_reminders(rems)


def load_aliases():
    if os.path.exists(ALIASES_FILE):
        try:
            with open(ALIASES_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            pass
    return {}

def save_aliases(aliases_dict):
    with open(ALIASES_FILE, 'w', encoding='utf-8') as f:
        json.dump(aliases_dict, f, indent=4, ensure_ascii=False)

def load_tasks():
    if os.path.exists(TASKS_FILE):
        try:
            with open(TASKS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_tasks(tasks_list):
    with open(TASKS_FILE, 'w', encoding='utf-8') as f:
        json.dump(tasks_list, f, indent=4, ensure_ascii=False)

async def check_urgent_emails():
    """Patrols for urgent emails every 15 minutes."""
    app_info = await bot.application_info()
    owner = app_info.owner
    if not owner: return
    
    try:
        import datetime
        import pytz
        jst = pytz.timezone('Asia/Tokyo')
        # 深夜（2時〜5時）はサイレントにする
        current_hour = datetime.datetime.now(jst).hour
        if 2 <= current_hour <= 5:
            return
            
        for alias in list(google_service.accounts.keys()):
            emails = google_service.get_recent_emails(max_results=10, target_alias=alias, unread_only=True, query_str='is:unread')
            for em in emails:
                e_id = em.get('id')
                if e_id and e_id not in seen_email_ids:
                    seen_email_ids.add(e_id)
                    
                    eval_data = ai_service.evaluate_email_urgency(em)
                    if eval_data.get('urgent'):
                        reason = eval_data.get('reason', '至急対応が必要です。')
                        sender = em.get('sender', '')
                        subject = em.get('subject', '')
                        msg = f"🚨 **先生！至急のメールを受信しました！ (`{alias}`)**\n\n**送信者**: {sender}\n**件名**: {subject}\n\n**【ZWEIの判断理由】**\n{reason}"
                        await owner.send(msg)
                        await asyncio.sleep(1)
    except Exception as e:
        print(f"Urgent Email Patrol Error: {e}")

async def send_daily_brief(target_alias: str = None):
    """Fetches data and sends the daily brief to the bot owner."""
    app_info = await bot.application_info()
    owner = app_info.owner
    
    use_target = target_alias if target_alias else config["daily_target"]
    
    # 1. Fetch Schedule
    schedule = google_service.get_todays_schedule(target_alias=use_target)
    
    # 2. Fetch Emails (today only, both read/unread)
    emails = google_service.get_recent_emails(max_results=30, target_alias=use_target, unread_only=False, query_str='newer_than:1d')
    
    # 3. Classify and generate brief with AI
    email_summary = ai_service.classify_and_summarize_emails(emails)
    
    weather = await asyncio.to_thread(ai_service.get_weather, "Gifu")
    tasks = load_tasks()
    tasks_text = "\n".join([f"・{t}" for t in tasks]) if tasks else "現在残っているタスクはありません。"
    
    daily_brief = ai_service.generate_daily_brief(schedule, email_summary, weather_text=weather, tasks_text=tasks_text)
    
    # 4. Send DM
    if owner:
        try:
            await owner.send(daily_brief)
        except Exception as e:
            print(f"Could not send DM to owner: {e}")


# Commands
bot.remove_command('help')

@bot.command()
async def help(ctx):
    """Shows the custom command list."""
    if not await bot.is_owner(ctx.author): return
    
    help_text = """先生、現在私がサポートしているコマンドの一覧です！

【日常・タスク管理】
`!journal` (または `!diary`) - 本日の研究や作業の振り返りを開始します。
`!todo add [内容]` - やるべきタスクを新しく登録します。
`!todo list` - 現在残っているタスクを確認します。
`!todo done [番号/内容]` - 完了したタスクを消去します。
`!remind [時間] [内容]` - 指定した時間（または〇分後）にアラームとしてお知らせします。

【Google 連携・情報取得】
`!mail [アカウント] [日付/tw]` - 指定したアカウントのメールを取得・要約します。
`!sche [アカウント] [日付/tw]` - 指定したアカウントのカレンダー予定を取得します。
`!add_sche [アカウント] [内容]` - 「明日14時にゼミ」など自然な言葉で予定を登録します。

【機能・設定変更】
`!notice now` - 今すぐ定期報告（天気やタスク）を作成して送信します。
`!notice time [HH:MM]` - 毎日の定期報告の時間を変更します。
`!def [アカウント名]` - 定期報告で読み込むカレンダーのアカウントを変更します。
`!add_account [アカウント名]` - 新しいGoogleアカウントを追加します。
`!alias [元のコマンド] to [短いコマンド]` - コマンドの短縮名を作ります。（確認: `!alias list`）

【システム管理】
`!status` - 現在のサーバーの稼働状況（Ping, メモリ, 容量）を報告します。
`!read [URL]` - 指定されたWebページを読んで記憶します（DMへのURL直貼りでも自動動作します）。
`!forget` - 知識（knowledge.txt）と会話履歴を全て白紙に戻します。
`!dl [ファイル名]` - システムファイルをダウンロードします。
`!reboot` - ZWEIシステムを再起動します。

その他、PDFファイルを送っていただければ内容を記憶・整理し、原本をGoogle Driveに保管いたします。普通に話しかけていただければ、チャットとしてお返事しますよ！
"""
    await ctx.send(help_text)

@bot.command()
async def status(ctx):
    """Checks the server status and sends a DM."""
    if not await bot.is_owner(ctx.author): return
    
    await ctx.send("先生、サーバーの稼働状況を確認し、DMでお知らせいたしますね。")
    async with ctx.typing():
        try:
            import subprocess
            
            # 1. System Uptime & Load Average
            try:
                uptime_out = subprocess.check_output(['uptime'], text=True).strip()
            except:
                uptime_out = "取得不能"
                
            # 2. Disc Space
            try:
                df_out = subprocess.check_output(['df', '-h', '/'], text=True).split('\n')[1]
                parts = df_out.split()
                disk_usage = f"Total: {parts[1]}, Used: {parts[2]}, Free: {parts[3]} ({parts[4]})"
            except:
                disk_usage = "取得不能"
                
            # 3. RAM
            try:
                free_out = subprocess.check_output(['free', '-m'], text=True).split('\n')[1]
                mem_parts = free_out.split()
                ram_usage = f"Total: {mem_parts[1]}MB, Used: {mem_parts[2]}MB, Free: {mem_parts[3]}MB"
            except:
                ram_usage = "取得エラー（Linux推奨）"
                
            # 4. Bot Latency
            latency = round(bot.latency * 1000)
            
            status_msg = f"""**【ZWEI サーバー稼働状況レポート】**

📊 **Ping (Discordとの通信速度)**
{latency} ms

⏱️ **Uptime & Load Average (サーバーの起動時間と負荷)**
`{uptime_out}`

🧠 **メモリ使用状況 (RAM)**
`{ram_usage}`

💾 **ディスク使用状況 (Storage)**
`{disk_usage}`

✅ ZWEIシステムは現在、正常に常駐・稼働しております。
"""
            await ctx.author.send(status_msg)
        except Exception as e:
            await ctx.author.send(f"申し訳ありません、サーバー情報の取得中にエラーが発生しました。\n`{e}`")

@bot.command()
async def notice(ctx, subcmd: str = None, time_str: str = None):
    """Manage daily brief (e.g. !notice time 14:00, or !notice now)"""
    if not await bot.is_owner(ctx.author):
        return
        
    if subcmd == "now":
        await ctx.send("先生、直ちに本日の定期報告（仮）を作成いたします。少しお待ちください...")
        async with ctx.typing():
            await send_daily_brief()
        return
        
    if subcmd != "time" or not time_str:
        await ctx.send("用途:\n時間を変更する場合: `!notice time 14:00`\n今すぐ報告を聞く場合: `!notice now`")
        return

    try:
        hour, minute = map(int, time_str.split(':'))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            scheduler.reschedule_job('daily_brief', trigger='cron', hour=hour, minute=minute)
            config["daily_brief_hour"] = hour
            config["daily_brief_minute"] = minute
            save_config(config)
            await ctx.send(f"先生、毎日の報告時間を {hour:02d}:{minute:02d} に変更し、設定を保存しました。")
        else:
            await ctx.send("先生、時間の形式が正しくないようです。HH:MM（例：14:00）でお願いします。")
    except Exception as e:
        await ctx.send("先生、時間の形式が正しくないようです。HH:MM（例：14:00）でお願いします。")

@bot.command(aliases=['diary'])
async def journal(ctx):
    """Starts the journaling session."""
    if not await bot.is_owner(ctx.author):
        return
        
    await ctx.send("先生、今日もお疲れ様でした！今日はどんな研究・作業を進めましたか？愚痴や思いつきでも構いませんので、何でも教えてください！\n（※キャンセルする場合は「やめる」と送ってください）")
    
    def check(m):
        return m.author == ctx.author and m.channel == ctx.channel
        
    try:
        msg = await bot.wait_for('message', check=check, timeout=1800.0)
    except asyncio.TimeoutError:
        await ctx.send("お忙しいようですね。研究記録はまたの機会にいたしましょう！")
        return
        
    if msg.content.strip() == "やめる":
        await ctx.send("日記の作成をキャンセルしました。お疲れ様でした！")
        return
        
    await ctx.send("なるほど...少しお待ちください。お話いただいた内容をAIで分析・整理して、研究日記にまとめますね！")
    
    async with ctx.typing():
        # Extract data via AI
        journal_data = await asyncio.to_thread(ai_service.extract_journal_data, msg.content)
        
        # Write to Google Sheet
        try:
            import json
            with open('config.json', 'r') as f:
                cfg = json.load(f)
                target_alias = cfg.get("daily_target", "iamas")
        except:
            target_alias = "iamas"
            
        result = await asyncio.to_thread(google_service.append_to_journal_sheet, target_alias, journal_data)
        feedback = journal_data.get('feedback', '記録しました。お疲れ様でした！')
        
        await ctx.send(f"【ZWEIから】\n{feedback}\n\n本日の記録をこちらのスプレッドシートログに追記しました！\n{result}")

@bot.command()
async def alias(ctx, *, content: str = None):
    """Manage command aliases (e.g., !alias !notice to !not)"""
    if not await bot.is_owner(ctx.author): return
    
    aliases = load_aliases()
    
    if not content or content == "list":
        if not aliases:
            await ctx.send("先生、現在登録されているショートカットはありません。")
        else:
            msg = "【現在のショートカット一覧】\n"
            for short_cmd, original_cmd in aliases.items():
                msg += f"・ `{short_cmd}` ➔ `{original_cmd}`\n"
            await ctx.send(msg)
        return
        
    if content.startswith("delete "):
        short_cmd = content[7:].strip()
        if short_cmd in aliases:
            del aliases[short_cmd]
            save_aliases(aliases)
            await ctx.send(f"ショートカット `{short_cmd}` を削除しました。")
        else:
            await ctx.send("指定されたショートカットは見つかりませんでした。")
        return
        
    if " to " in content:
        parts = content.split(" to ")
        if len(parts) == 2:
            original_cmd = parts[0].strip()
            short_cmd = parts[1].strip()
            
            aliases[short_cmd] = original_cmd
            save_aliases(aliases)
            await ctx.send(f"先生、ショートカットを登録しました！これからは `{short_cmd}` と打つだけで `{original_cmd}` として動作いたします。")
            return
            
    await ctx.send("形式が正しくありません。\n追加: `!alias [元のコマンド] to [短いコマンド]`\n削除: `!alias delete [短いコマンド]`\n確認: `!alias list`")

@bot.command()
async def todo(ctx, action: str = None, *, content: str = None):
    """Manage tasks (e.g., !todo add レポート提出, !todo list, !todo done 1)"""
    if not await bot.is_owner(ctx.author):
        return
        
    tasks = load_tasks()
    
    if not action or action == "list":
        if not tasks:
            await ctx.send("先生、現在残っているタスクはありません。")
        else:
            msg = "【現在のタスク一覧】\n"
            for i, t in enumerate(tasks):
                msg += f"{i+1}. {t}\n"
            await ctx.send(msg)
    elif action == "add" and content:
        tasks.append(content)
        save_tasks(tasks)
        await ctx.send(f"先生、タスク「{content}」を新規登録しました。毎日の報告で私がリマインドいたします。")
    elif action == "done" and content:
        try:
            idx = int(content) - 1
            if 0 <= idx < len(tasks):
                removed = tasks.pop(idx)
                save_tasks(tasks)
                await ctx.send(f"先生、タスク「{removed}」を完了としてリストから削除しました。お疲れ様でした！")
            else:
                await ctx.send("指定された番号のタスクが見つかりませんでした。")
        except ValueError:
            found = -1
            for i, t in enumerate(tasks):
                if content in t:
                    found = i
                    break
            if found != -1:
                removed = tasks.pop(found)
                save_tasks(tasks)
                await ctx.send(f"先生、タスク「{removed}」を完了としてリストから削除しました。お疲れ様でした！")
            else:
                await ctx.send("指定されたキーワードを含むタスクが見つかりませんでした。")
    else:
        await ctx.send("形式が正しくありません。\n追加: `!todo add [内容]`\n完了: `!todo done [番号/内容]`\n確認: `!todo list`")

@bot.command(name="def")
async def set_default_account(ctx, alias: str):
    """Sets the default target account for daily briefs (e.g. !def tusq_26@iamas.ac.jp)"""
    if not await bot.is_owner(ctx.author):
        return

    config["daily_target"] = alias
    save_config(config)
    await ctx.send(f"先生、毎日の定期報告の対象アカウントを `{alias}` に設定・保存しました。")

import datetime

@bot.command()
async def mail(ctx, target: str = "iamas", date_str: str = None):
    """Fetch today's emails or a specific date's/week's/month's (e.g. !mail iamas 2026/4)"""
    if not await bot.is_owner(ctx.author):
        return

    import pytz
    jst = pytz.timezone('Asia/Tokyo')
    today = datetime.datetime.now(jst)

    if date_str:
        if date_str == "tw":
            start_of_week = today - datetime.timedelta(days=today.weekday())
            after = start_of_week.strftime('%Y/%m/%d')
            before = (start_of_week + datetime.timedelta(days=7)).strftime('%Y/%m/%d')
            query_str = f"after:{after} before:{before}"
            msg_date = "今週"
            fetch_limit = 50
        elif date_str == "lw":
            start_of_last_week = today - datetime.timedelta(days=today.weekday() + 7)
            after = start_of_last_week.strftime('%Y/%m/%d')
            before = (start_of_last_week + datetime.timedelta(days=7)).strftime('%Y/%m/%d')
            query_str = f"after:{after} before:{before}"
            msg_date = "先週"
            fetch_limit = 50
        else:
            try:
                dt = datetime.datetime.strptime(date_str.replace('-', '/'), '%Y/%m/%d')
                after = dt.strftime('%Y/%m/%d')
                before = (dt + datetime.timedelta(days=1)).strftime('%Y/%m/%d')
                query_str = f"after:{after} before:{before}"
                msg_date = f"{date_str}（日指定）"
            except ValueError:
                try:
                    dt = datetime.datetime.strptime(date_str.replace('-', '/'), '%Y/%m')
                    after = dt.strftime('%Y/%m/01')
                    if dt.month == 12:
                        next_month = dt.replace(year=dt.year+1, month=1)
                    else:
                        next_month = dt.replace(month=dt.month+1)
                    before = next_month.strftime('%Y/%m/01')
                    query_str = f"after:{after} before:{before}"
                    msg_date = f"{date_str}（月指定）"
                    fetch_limit = 100
                except ValueError:
                    await ctx.send("日付の形式が誤っているようです。`YYYY/M/D`、`YYYY/M`、`tw`（今週）、`lw`（先週）でもう一度試してください。")
                    return
        await ctx.send(f"承知いたしました。「{target}」宛の {msg_date} に届いたメールを取得・要約します。")
    else:
        query_str = 'newer_than:1d'
        await ctx.send(f"承知いたしました。「{target}」の今日届いたメールを取得・要約します。")

    async with ctx.typing():
        # Get emails regardless of read state using the custom query
        emails = google_service.get_recent_emails(max_results=fetch_limit, target_alias=target, unread_only=False, query_str=query_str)
        email_summary = ai_service.classify_and_summarize_emails(emails)
        
        for chunk in [email_summary[i:i+1900] for i in range(0, len(email_summary), 1900)]:
            await ctx.send(chunk)

@bot.command()
async def sche(ctx, target: str = "iamas", date_str: str = "tw"):
    """Fetch schedule from Google Calendar and Emails (e.g. !sche iamas tw)"""
    import pytz
    jst = pytz.timezone('Asia/Tokyo')
    today = datetime.datetime.now(jst)
    
    if date_str == "tw":
        start_of_week = today - datetime.timedelta(days=today.weekday())
        end_of_week = start_of_week + datetime.timedelta(days=6)
        time_min_dt = start_of_week.replace(hour=0, minute=0, second=0)
        time_max_dt = end_of_week.replace(hour=23, minute=59, second=59)

        after = time_min_dt.strftime('%Y/%m/%d')
        before = (time_max_dt + datetime.timedelta(days=1)).strftime('%Y/%m/%d')
        query_str = f"after:{after} before:{before}"
        period_name = "今週"
        fetch_limit = 100
        
    elif date_str == "nw":
        start_of_next_week = today + datetime.timedelta(days=(7 - today.weekday()))
        end_of_next_week = start_of_next_week + datetime.timedelta(days=6)
        time_min_dt = start_of_next_week.replace(hour=0, minute=0, second=0)
        time_max_dt = end_of_next_week.replace(hour=23, minute=59, second=59)
        
        after = time_min_dt.strftime('%Y/%m/%d')
        before = (time_max_dt + datetime.timedelta(days=1)).strftime('%Y/%m/%d')
        query_str = f"after:{after} before:{before}"
        period_name = "来週"
        fetch_limit = 100
        
    else:
        try:
            dt = datetime.datetime.strptime(date_str.replace('-', '/'), '%Y/%m/%d')
            time_min_dt = dt.replace(hour=0, minute=0, second=0)
            time_max_dt = dt.replace(hour=23, minute=59, second=59)
            
            after = dt.strftime('%Y/%m/%d')
            before = (dt + datetime.timedelta(days=1)).strftime('%Y/%m/%d')
            query_str = f"after:{after} before:{before}"
            period_name = f"{date_str}（日指定）"
            fetch_limit = 30
        except ValueError:
            try:
                dt = datetime.datetime.strptime(date_str.replace('-', '/'), '%Y/%m')
                time_min_dt = dt.replace(day=1, hour=0, minute=0, second=0)
                if dt.month == 12:
                    next_month = dt.replace(year=dt.year+1, month=1, day=1)
                else:
                    next_month = dt.replace(month=dt.month+1, day=1)
                time_max_dt = next_month - datetime.timedelta(seconds=1)
                
                after = time_min_dt.strftime('%Y/%m/%d')
                before = next_month.strftime('%Y/%m/%d')
                query_str = f"after:{after} before:{before}"
                period_name = f"{date_str}（月指定）"
                fetch_limit = 100
            except ValueError:
                await ctx.send("日付の形式が誤っているようです。`YYYY/M/D`、`YYYY/M`、`tw`（今週）、`nw`（来週）のいずれかを指定してください。")
                return

    await ctx.send(f"承知いたしました。「{target}」の{period_name}の予定とメールを確認してスケジュールを整理します。少々お待ちください。")
    async with ctx.typing():
        # 1. Fetch Calendar
        calendar_text = google_service.get_calendar_events(time_min_dt, time_max_dt, target_alias=target)
        
        # 2. Fetch Emails (up to fetch_limit, bounded by date)
        emails = google_service.get_recent_emails(max_results=fetch_limit, target_alias=target, unread_only=False, query_str=query_str)
        
        # 3. Summarize Schedule
        response_text = ai_service.generate_schedule_summary(calendar_text, emails, period_name)
        
        for chunk in [response_text[i:i+1900] for i in range(0, len(response_text), 1900)]:
            await ctx.send(chunk)

@bot.command()
async def add_sche(ctx, target: str, *, text: str):
    """Add a calendar event via natural language (e.g. !add_sche iamas 明日14時にゼミ)"""
    if not await bot.is_owner(ctx.author):
        return
        
    await ctx.send("承知いたしました。予定の内容を解析してカレンダーに登録します...")
    
    async with ctx.typing():
        import pytz
        jst = pytz.timezone('Asia/Tokyo')
        current_time_str = datetime.datetime.now(jst).strftime('%Y年%m月%d日 %H時%M分')
        # Run parsing in thread if we expect it to be slow, but it's okay for now since we're using typing context
        event_data = ai_service.parse_schedule_intent(text, current_time_str)
        
        if event_data and 'summary' in event_data and 'start_dt' in event_data and 'end_dt' in event_data:
            summary = event_data['summary']
            start_dt = event_data['start_dt']
            end_dt = event_data['end_dt']
            
            # Formats output for Discord
            try:
                s_dt = datetime.datetime.strptime(start_dt, '%Y-%m-%dT%H:%M:%S')
                e_dt = datetime.datetime.strptime(end_dt, '%Y-%m-%dT%H:%M:%S')
                time_display = f"{s_dt.strftime('%m/%d %H:%M')} 〜 {e_dt.strftime('%H:%M')}"
            except:
                time_display = f"{start_dt} 〜 {end_dt}"

            success, msg = google_service.add_calendar_event(target, summary, start_dt, end_dt)
            if success:
                await ctx.send(f"先生、`{target}` のカレンダーに以下の予定を登録しました。\n**{summary}** ({time_display})")
            else:
                await ctx.send(msg)
        else:
            await ctx.send("申し訳ありません、予定の日時などを正確に読み取ることができませんでした。もう少し詳細に教えていただけますか？")

@bot.command()
async def remind(ctx, *, text: str):
    """Set a timer/reminder (e.g. !remind 30分後にカップ麺)"""
    if not await bot.is_owner(ctx.author):
        return
        
    await ctx.send("承知いたしました。内容を解析してアラームを設定します...")
    
    async with ctx.typing():
        import pytz
        jst = pytz.timezone('Asia/Tokyo')
        current_time_str = datetime.datetime.now(jst).strftime('%Y年%m月%d日 %H時%M分')
        event_data = ai_service.parse_reminder_intent(text, current_time_str)
        
        if event_data and 'message' in event_data and 'run_at' in event_data:
            message = event_data['message']
            run_at_str = event_data['run_at']
            
            try:
                dt = datetime.datetime.strptime(run_at_str, '%Y-%m-%dT%H:%M:%S')
                import pytz
                jst = pytz.timezone('Asia/Tokyo')
                dt = jst.localize(dt)
                
                # Check if it's in the past
                now = datetime.datetime.now(jst)
                if dt <= now:
                     await ctx.send(f"解析結果が過去の時間 ({dt.strftime('%m/%d %H:%M')}) になってしまいました。もう一度、別の言い方で指定していただけますか？")
                     return
                     
                import uuid
                rem_id = str(uuid.uuid4())
                
                # Save
                rems = load_reminders()
                rems[rem_id] = {'message': message, 'run_at': run_at_str}
                save_reminders(rems)
                
                # Schedule
                scheduler.add_job(trigger_reminder, 'date', run_date=dt, args=[rem_id, message], id=f'rem_{rem_id}')
                
                time_display = dt.strftime('%m/%d %H:%M')
                await ctx.send(f"先生、タイマーをセットいたしました！\n⏰ **{time_display}** に「{message}」とお知らせします。")
                
            except Exception as e:
                print(f"Reminder Scheduling Error: {e}")
                await ctx.send("日時の設定中にエラーが発生しました。")
        else:
            await ctx.send("申し訳ありません、日時の指定が正しく読み取れませんでした。")

@bot.command()
async def read(ctx, url: str):
    """Read a URL and save it to ZWEI's memory (e.g. !read https://example.com)"""
    if not await bot.is_owner(ctx.author):
        return
        
    await ctx.send(f"承知いたしました。URL `{url}` のページにアクセスし、内容を学習します...")
    async with ctx.typing():
        response = await asyncio.to_thread(ai_service.process_url, url)
        await ctx.send(response)

@bot.command()
async def forget(ctx):
    """Wipe the persistent memory (knowledge.txt) and short-term chat history."""
    if not await bot.is_owner(ctx.author):
        return
        
    # Clear knowledge.txt
    knowledge_file = os.path.join(os.path.dirname(__file__), 'knowledge.txt')
    if os.path.exists(knowledge_file):
        os.remove(knowledge_file)
        
    # Clear short term chat history
    if hasattr(ai_service, 'chat_history'):
        ai_service.chat_history = []
        
    await ctx.send("先生、承知いたしました。不要になった過去の長期記憶（knowledge.txt）と直近の会話データをすべて白紙に戻しました。また一から、まっさらな気持ちでよろしくお願いいたします。")

@bot.command()
async def dl(ctx, filename: str):
    """Download a system file (e.g. !dl soul.md)"""
    if not await bot.is_owner(ctx.author):
        return
        
    # Security: only allow downloading specific configuration files
    allowed_files = ['soul.md', 'knowledge.txt', 'config.json']
    if filename not in allowed_files:
        await ctx.send("先生、そのファイルへのアクセスは許可されていません。（`soul.md`, `knowledge.txt`, `config.json` のみ取得可能です）")
        return
        
    file_path = os.path.join(os.path.dirname(__file__), filename)
    if os.path.exists(file_path):
        await ctx.send(f"承知いたしました。現在の「{filename}」をお渡しいたします。", file=discord.File(file_path))
    else:
        await ctx.send(f"申し訳ありません。「{filename}」はまだ作成されていないか、存在しません。")

@bot.command()
async def reboot(ctx):
    """Reboot the ZWEI system (requires auto-restart daemon)"""
    if not await bot.is_owner(ctx.author):
        return
        
    await ctx.send("システムの再起動シーケンスを開始します。数秒後にお会いしましょう、先生。")
    import sys
    sys.exit(0)

@bot.command()
async def add_account(ctx, alias: str):
    """Adds a new Google account to ZWEI. (Owner only)"""
    if not await bot.is_owner(ctx.author):
        return
        
    await ctx.send(f"Macの画面（ブラウザ）にGoogleの認証画面が開きます。そちらから「{alias}」用のアカウントを選んで、予定書き込みの権限を『許可』してください。")
    
    def run_auth():
        return google_service.add_account(alias)
        
    try:
        success = await asyncio.to_thread(run_auth)
        if success:
            await ctx.send(f"アカウント '{alias}' の再認証と権限の更新が完了いたしました！")
    except Exception as e:
        await ctx.send(f"申し訳ありません、アカウントの追加中にエラーが発生しました: {e}")

@bot.event
async def on_message(message):
    if message.author == bot.user:
        return
        
    # Check for aliases
    if message.content.startswith('!'):
        first_word = message.content.split(' ')[0]
        aliases = load_aliases()
        if first_word in aliases:
            message.content = message.content.replace(first_word, aliases[first_word], 1)

    await bot.process_commands(message)
    
    if message.content.startswith(bot.command_prefix):
        return

    app_info = await bot.application_info()
    if message.guild is not None or message.author != app_info.owner:
        return

    if message.attachments:
        for attachment in message.attachments:
            if attachment.filename in ['main.py', 'ai_service.py', 'google_service.py']:
                file_path = os.path.join(os.path.dirname(__file__), attachment.filename)
                await attachment.save(file_path)
                await message.channel.send(f"先生、システム中枢ファイル「{attachment.filename}」を受け取り、プログラムを上書きいたしました。反映させるには `!reboot` コマンドで再起動を行ってください。")
                continue
                
            if attachment.filename.startswith('token_') and attachment.filename.endswith('.json'):
                file_path = os.path.join(os.path.dirname(__file__), attachment.filename)
                await attachment.save(file_path)
                # Reload google service internally
                google_service.load_all_accounts()
                await message.channel.send(f"先生、認証トークン「{attachment.filename}」を受け取り、権限を更新いたしました！")
                continue
                
            if attachment.filename == 'soul.md':
                file_path = os.path.join(os.path.dirname(__file__), 'soul.md')
                await attachment.save(file_path)
                await message.channel.send("先生、新しい人格設定ファイル「soul.md」を受け取りました。これより新しい設定で動作いたします。")
                continue
                
            if attachment.filename == 'knowledge.txt':
                file_path = os.path.join(os.path.dirname(__file__), 'knowledge.txt')
                await attachment.save(file_path)
                await message.channel.send("先生、長期記憶ファイル「knowledge.txt」を受け取り、過去の記憶データを上書き保存いたしました。")
                continue
                
            if attachment.filename.endswith('.pdf'):
                await message.channel.send("先生、資料を受け取りました。文字情報を読み込みつつ、原本をGoogle Driveの保管庫へ転送いたしますね...")
                
                file_path = os.path.join(os.path.dirname(__file__), attachment.filename)
                await attachment.save(file_path)
                
                # 1. Internal knowledge extraction
                response = ai_service.process_pdf(file_path, attachment.filename)
                
                # 2. Upload to Google Drive (ZWEI_Storage)
                try:
                    import json
                    with open('config.json', 'r') as f:
                        cfg = json.load(f)
                        target_alias = cfg.get("daily_target", "iamas")
                except:
                    target_alias = "iamas"
                    
                drive_res = await asyncio.to_thread(google_service.upload_file_to_drive, file_path, attachment.filename, target_alias)
                
                await message.channel.send(response + "\n\n" + drive_res)
                
                # Clean up local file since it's safely in Drive
                if os.path.exists(file_path):
                    os.remove(file_path)
        return

    async with message.channel.typing():
        import re
        url_match = re.search(r'(https?://[^\s]+)', message.content)
        if url_match:
            url = url_match.group(1)
            summary_res = await asyncio.to_thread(ai_service.process_url, url)
            await message.channel.send(summary_res)
            
        bot_response = ai_service.chat(message.content)
        for chunk in [bot_response[i:i+1900] for i in range(0, len(bot_response), 1900)]:
            await message.channel.send(chunk)

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        print("Error: DISCORD_TOKEN not found in .env")
    else:
        bot.run(DISCORD_TOKEN)
