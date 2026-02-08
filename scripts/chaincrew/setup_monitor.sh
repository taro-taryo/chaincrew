#!/bin/bash
# ChainCrew Monitor ネイティブアプリ セットアップスクリプト
#
# 使用方法:
#   chmod +x scripts/chaincrew/setup_monitor.sh
#   ./scripts/chaincrew/setup_monitor.sh

echo "=== ChainCrew Monitor セットアップ ==="

# pywebviewインストール
echo "pywebviewをインストール中..."
pip install pywebview

# macOSの場合、追加依存をインストール
if [[ "$OSTYPE" == "darwin"* ]]; then
    echo "macOS検出: 追加依存をインストール中..."
    pip install pyobjc-framework-Cocoa pyobjc-framework-WebKit
fi

echo ""
echo "=== セットアップ完了 ==="
echo ""
echo "使用方法:"
echo "  1. ChainCrew実行時に自動でネイティブウィンドウが開く"
echo "  2. 手動起動: python -m scripts.chaincrew.monitor_app"
echo ""
