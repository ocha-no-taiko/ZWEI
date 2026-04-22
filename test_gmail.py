import sys
from google_service import GoogleService
from googleapiclient.discovery import build

g = GoogleService()
creds = g.accounts.get('iamas') or g.accounts.get('default') or list(g.accounts.values())[0]
service = build('gmail', 'v1', credentials=creds)

results = service.users().messages().list(userId='me', q='after:2026/04/10 before:2026/04/11', labelIds=['INBOX']).execute()
print("With INBOX:", results)

results2 = service.users().messages().list(userId='me', q='after:2026/04/10 before:2026/04/11').execute()
print("Without INBOX:", results2)
