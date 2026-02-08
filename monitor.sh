#!/bin/bash
#
# monitor.sh - セッションリアルタイム監視
#
# 使い方:
#   ./monitor.sh                # リアルタイム監視 (デフォルト)
#   ./monitor.sh -v             # 詳細表示 (AI指示・ノイズ含む)
#   ./monitor.sh --debug        # 全エントリ (抑制なし)
#   ./monitor.sh -q             # エラーとステータスのみ
#   ./monitor.sh --list         # セッション一覧
#   ./monitor.sh --count 20     # 最新20件
#   ./monitor.sh --session-id X # 特定セッション指定
#

cd "$(dirname "$0")"
python3 scripts/monitor_reader.py --follow "$@"
