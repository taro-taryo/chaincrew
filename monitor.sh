#!/bin/bash
#
# monitor.sh - セッションリアルタイム監視
#
# 使い方:
#   ./monitor.sh                    # 現在セッションを監視
#   ./monitor.sh --list             # セッション一覧
#   ./monitor.sh --priority HIGH    # 優先度フィルタ
#   ./monitor.sh --session-id XXX   # 特定セッション指定
#

cd "$(dirname "$0")"
python3 scripts/monitor_reader.py --follow "$@"
