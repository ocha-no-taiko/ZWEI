import os
import sys
from google_service import GoogleService

g = GoogleService()
print(f"Accounts loaded: {g.accounts.keys()}")
