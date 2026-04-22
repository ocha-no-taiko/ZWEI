import os
import glob
import datetime
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import dateutil.parser

# Google API Scopes required for ZWEI
SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/drive'
]

class GoogleService:
    def __init__(self, credentials_path='credentials.json'):
        self.credentials_path = credentials_path
        self.accounts = {} # Dictionary mapping alias to Credentials Object
        self.load_all_accounts()

    def load_all_accounts(self):
        """Loads all existing token files into memory."""
        self.accounts.clear()
        
        # Base token.json (default account)
        if os.path.exists('token.json'):
            try:
                creds = Credentials.from_authorized_user_file('token.json', SCOPES)
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    with open('token.json', 'w') as token:
                        token.write(creds.to_json())
                if creds.valid:
                    self.accounts['default'] = creds
            except Exception as e:
                print(f"Skipping token.json due to error (might need re-auth for new scopes): {e}")

        # other tokens: token_{alias}.json
        for token_file in glob.glob('token_*.json'):
            alias = token_file.replace('token_', '').replace('.json', '')
            try:
                creds = Credentials.from_authorized_user_file(token_file, SCOPES)
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    with open(token_file, 'w') as token:
                        token.write(creds.to_json())
                if creds.valid:
                    self.accounts[alias] = creds
            except Exception as e:
                print(f"Skipping {token_file} due to error (might need re-auth for new scopes): {e}")

    def add_account(self, alias: str):
        """Authenticates a new account and saves its token."""
        if not os.path.exists(self.credentials_path):
            raise FileNotFoundError(f"{self.credentials_path} not found.")
            
        token_path = f"token_{alias}.json" if alias != "default" else "token.json"
        
        # Starts the blocking OAuth flow
        flow = InstalledAppFlow.from_client_secrets_file(self.credentials_path, SCOPES)
        creds = flow.run_local_server(port=0)
        
        with open(token_path, 'w') as token:
            token.write(creds.to_json())
            
        self.accounts[alias] = creds
        return True

    def get_calendar_events(self, start_dt: datetime.datetime, end_dt: datetime.datetime, target_alias: str = None):
        """Fetch events for a specific date range from all subscribed Google Calendars."""
        if not self.accounts:
            return "連携されているGoogleアカウントがありません。"
            
        accounts_to_check = self.accounts
        if target_alias:
            if target_alias in self.accounts:
                accounts_to_check = {target_alias: self.accounts[target_alias]}
            else:
                return f"「{target_alias}」というアカウントは見つかりませんでした。"
            
        all_events_text = []
        time_min = start_dt.isoformat() + 'Z'
        time_max = end_dt.isoformat() + 'Z'
        
        for alias, creds in accounts_to_check.items():
            account_label = f"[{alias}] " if len(self.accounts) > 1 else ""
            try:
                service = build('calendar', 'v3', credentials=creds)
                
                # Retrieve list of all calendars
                calendar_list = service.calendarList().list().execute()
                calendars = calendar_list.get('items', [])
                
                all_raw_events = []

                for calendar in calendars:
                    calendar_name = calendar.get('summary', 'カレンダー')
                    try:
                        events_result = service.events().list(
                            calendarId=calendar['id'], timeMin=time_min, timeMax=time_max, 
                            singleEvents=True, orderBy='startTime').execute()
                        events = events_result.get('items', [])
                        
                        for event in events:
                            event['_calendar_name'] = calendar_name
                            all_raw_events.append(event)
                    except Exception as e:
                        print(f"Calendar Fetch Error ({calendar['id']}): {e}")

                # Sort combined events chronologically
                def get_start_time(event):
                    start_str = event['start'].get('dateTime', event['start'].get('date'))
                    try:
                        return start_str 
                    except:
                        return "9999-12-31"

                all_raw_events.sort(key=get_start_time)

                for event in all_raw_events:
                    start = event['start'].get('dateTime', event['start'].get('date'))
                    try:
                        dt = dateutil.parser.isoparse(start)
                        if dt.tzinfo is None:
                            jst_offset = datetime.timezone(datetime.timedelta(hours=9))
                            dt = dt.replace(tzinfo=datetime.timezone.utc).astimezone(jst_offset)
                        else:
                            jst_offset = datetime.timezone(datetime.timedelta(hours=9))
                            dt = dt.astimezone(jst_offset)
                        time_str = dt.strftime('%Y/%m/%d %H:%M')
                    except:
                        time_str = "終日"

                    calendar_prefix = f"【{event['_calendar_name']}】 "
                    all_events_text.append(f"・{account_label}{calendar_prefix}{event.get('summary', '予定なし')} ({time_str})")
                    
            except Exception as e:
                print(f"Calendar API Error ({alias}): {e}")
                
        if not all_events_text:
            return "予定は特にありません。"
            
        return "\n".join(all_events_text)

    def get_todays_schedule(self, target_alias: str = None):
        """Wrapper for today's events."""
        import pytz
        import datetime
        jst = pytz.timezone('Asia/Tokyo')
        now = datetime.datetime.now(jst)
        start_of_day = jst.localize(datetime.datetime(now.year, now.month, now.day, 0, 0, 0))
        end_of_day = jst.localize(datetime.datetime(now.year, now.month, now.day, 23, 59, 59))
        return self.get_calendar_events(start_of_day, end_of_day, target_alias)

    def get_recent_emails(self, max_results=10, target_alias: str = None, unread_only: bool = True, query_str: str = 'newer_than:1d'):
        """Fetch emails from registered Gmail accounts."""
        if not self.accounts:
            return []
            
        accounts_to_check = self.accounts
        if target_alias:
            if target_alias in self.accounts:
                accounts_to_check = {target_alias: self.accounts[target_alias]}
            else:
                return []
            
        all_email_data = []
        
        for alias, creds in accounts_to_check.items():
            account_label = f"[{alias}] " if len(self.accounts) > 1 else ""
            try:
                service = build('gmail', 'v1', credentials=creds)
                label_ids = ['INBOX', 'UNREAD'] if unread_only else ['INBOX']
                results = service.users().messages().list(userId='me', q=query_str, labelIds=label_ids, maxResults=max_results).execute()
                messages = results.get('messages', [])
                
                for message in messages:
                    msg = service.users().messages().get(userId='me', id=message['id'], format='metadata', metadataHeaders=['Subject', 'From']).execute()
                    
                    headers = msg['payload']['headers']
                    subject = next((header['value'] for header in headers if header['name'] == 'Subject'), "No Subject")
                    sender = next((header['value'] for header in headers if header['name'] == 'From'), "Unknown Sender")
                    snippet = msg.get('snippet', '')
                    
                    all_email_data.append({
                        "subject": f"{account_label} {subject}",
                        "sender": sender,
                        "snippet": snippet
                    })
            except Exception as e:
                print(f"Gmail API Error ({alias}): {e}")
                
        return all_email_data

    def add_calendar_event(self, target_alias: str, summary: str, start_dt: str, end_dt: str):
        """Adds a calendar event to the primary calendar."""
        if target_alias not in self.accounts:
            return False, f"「{target_alias}」というアカウントは見つかりませんでした。"
            
        creds = self.accounts[target_alias]
        try:
            service = build('calendar', 'v3', credentials=creds)
            event = {
                'summary': summary,
                'start': {
                    'dateTime': start_dt,
                    'timeZone': 'Asia/Tokyo',
                },
                'end': {
                    'dateTime': end_dt,
                    'timeZone': 'Asia/Tokyo',
                },
            }
            event = service.events().insert(calendarId='primary', body=event).execute()
            return True, f"「{event.get('summary')}」という予定をカレンダーに登録しました！"
        except Exception as e:
            return False, f"カレンダーの書き込みでエラーが発生しました: {e}"

    def upload_file_to_drive(self, file_path: str, filename: str, target_alias: str) -> str:
        """Uploads a file to a specific folder in Google Drive."""
        if target_alias not in self.accounts:
            return "連携エラー：指定されたアカウントが見つかりません"
            
        creds = self.accounts[target_alias]
        try:
            from googleapiclient.http import MediaFileUpload
            service = build('drive', 'v3', credentials=creds)
            
            # Find or create ZWEI_Storage folder
            folder_name = "ZWEI_Storage"
            query = f"mimeType='application/vnd.google-apps.folder' and name='{folder_name}' and trashed=false"
            results = service.files().list(q=query, spaces='drive', fields='files(id, name)').execute()
            items = results.get('files', [])
            
            if not items:
                folder_metadata = {
                    'name': folder_name,
                    'mimeType': 'application/vnd.google-apps.folder'
                }
                folder = service.files().create(body=folder_metadata, fields='id').execute()
                folder_id = folder.get('id')
            else:
                folder_id = items[0].get('id')
                
            file_metadata = {
                'name': filename,
                'parents': [folder_id]
            }
            media = MediaFileUpload(file_path, resumable=True)
            
            file = service.files().create(body=file_metadata, media_body=media, fields='id').execute()
            return f"原本PDFのGoogle Driveの「ZWEI_Storage」フォルダへの保管が完了しました。"
        except Exception as e:
            return f"Google Driveへの保存に失敗しました: {e}"

    def append_to_journal_sheet(self, target_alias: str, journal_data: dict) -> str:
        """Appends a new row to the ZWEI_Research_Journal Google Sheet."""
        if target_alias not in self.accounts:
            return "連携エラー：指定されたアカウントが見つかりません"
            
        creds = self.accounts[target_alias]
        try:
            drive_service = build('drive', 'v3', credentials=creds)
            sheets_service = build('sheets', 'v4', credentials=creds)
            
            # Find the sheet
            sheet_name = "ZWEI_Research_Journal"
            query = f"mimeType='application/vnd.google-apps.spreadsheet' and name='{sheet_name}' and trashed=false"
            results = drive_service.files().list(q=query, spaces='drive', fields='files(id, name)').execute()
            items = results.get('files', [])
            
            if not items:
                # Create sheet
                spreadsheet_metadata = {'properties': {'title': sheet_name}}
                spreadsheet = sheets_service.spreadsheets().create(body=spreadsheet_metadata, fields='spreadsheetId').execute()
                sheet_id = spreadsheet.get('spreadsheetId')
                
                # Add headers
                headers = [['日付', 'やったこと（要約）', 'メンタル・所感', '明日の課題・目標', 'ZWEIからのフィードバック']]
                body = {'values': headers}
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=sheet_id, range='A1:E1',
                    valueInputOption='USER_ENTERED', body=body).execute()
            else:
                sheet_id = items[0].get('id')
                
            # Append row
            import datetime
            # JST Time
            jst_offset = datetime.timezone(datetime.timedelta(hours=9))
            now_dt = datetime.datetime.now(jst_offset)
            now_str = now_dt.strftime('%Y/%m/%d %H:%M')
            
            row = [[
                now_str, 
                journal_data.get('summary', ''), 
                journal_data.get('emotion', ''), 
                journal_data.get('goal', ''), 
                journal_data.get('feedback', '')
            ]]
            body = {'values': row}
            sheets_service.spreadsheets().values().append(
                spreadsheetId=sheet_id, range='A:E',
                valueInputOption='USER_ENTERED', insertDataOption='INSERT_ROWS', body=body).execute()
                
            return f"https://docs.google.com/spreadsheets/d/{sheet_id}/"
        except Exception as e:
            return f"Google Sheetsへの書き込みに失敗しました（Google Cloud ConsoleでSheets APIが有効になっているか確認してください）: {e}"
