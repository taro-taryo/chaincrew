# 新規タスクを選択せよ

**状況:** 現在進行中のタスクなし、中断タスクなし

**行動指示:**
1. queue.mdを確認
2. P0/P1タスクから次のタスクを選択
3. 選択したタスクをcurrent.mdに移動
4. TaskStackManagerにpush

**タスク選択コマンド:**
```
python3 scripts/claude_org.py --task "[タスク内容]" --flow [quick/content/feasibility]
```

**優先順位:**
- P0-Critical: 最優先で着手
- P0: Critical完了後に着手
- P1: P0完了後に着手
- P2以降: 基盤整備後のみ

**禁止:**
- P0が残っているのにP2以降に着手
- queue.mdを確認せずに作業開始
- 優先順位を無視した作業

queue.mdの最上位から順番に処理せよ。
