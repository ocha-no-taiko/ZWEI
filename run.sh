#!/bin/bash

# ZWEI Auto-Restart Daemon
# サーバーで実行する時は以下のコマンドで起動してください:
# nohup bash run.sh &

while true; do
    echo "ZWEIを起動します..."
    python3 main.py
    echo "ZWEIが停止・または再起動（!reboot）されました。5秒後に自動復旧します..."
    sleep 5
done
