import os
from google_service import GoogleService

# 既存のトークンを安全に避難させる（削除する）
# こうしないと、ブラウザが開かずに古い権限のまま通ってしまいます
target_token = "token_iamas.json"
if os.path.exists(target_token):
    os.remove(target_token)
    print(f"古い {target_token} を削除しました。")

# GoogleServiceを呼び出して、新しく認証画面を開かせる
print("ブラウザを開き、Google認証を開始します...")
g = GoogleService()
g.add_account("iamas")

print(f"\n✅ 完了しました！ 新しい {target_token} が生成されました。")
