#!/bin/bash
#
# start.sh - ChainCrew無限稼働システム起動スクリプト
#
# 使用方法:
#   ./scripts/start.sh                    # 基本起動（8時まで稼働）
#   ./scripts/start.sh --stop-hour 10     # 10時まで稼働
#   ./scripts/start.sh --no-monitor       # モニターなしで起動
#   ./scripts/start.sh --skip-research    # 調査スキップ（デバッグ用）
#

set -e

# スクリプトのディレクトリを取得
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(dirname "$SCRIPT_DIR")"

# 出力ディレクトリ
OUTPUT_DIR="$BASE_DIR/outputs/chaincrew_workers"
LOG_DIR="$OUTPUT_DIR/logs"

# ログディレクトリ作成
mkdir -p "$LOG_DIR"

# 起動時刻
START_TIME=$(date '+%Y-%m-%d %H:%M:%S')
LOG_FILE="$LOG_DIR/startup_$(date '+%Y%m%d_%H%M%S').log"

echo "============================================================"
echo "ChainCrew 無限稼働システム"
echo "============================================================"
echo "起動時刻: $START_TIME"
echo "出力先: $OUTPUT_DIR"
echo "ログ: $LOG_FILE"
echo "============================================================"

# Pythonスクリプトを実行
cd "$BASE_DIR"
python3 "$SCRIPT_DIR/infinite_chaincrew_workers.py" "$@" 2>&1 | tee "$LOG_FILE"

# 終了時刻
END_TIME=$(date '+%Y-%m-%d %H:%M:%S')
echo ""
echo "============================================================"
echo "終了時刻: $END_TIME"
echo "============================================================"
