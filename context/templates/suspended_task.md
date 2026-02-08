# 中断タスクがある - 最優先で再開せよ

**状況:** TaskStackManagerに中断(suspended)タスクが存在

**行動指示:**
1. 中断タスクを確認（get_pending_summary()で表示済み）
2. 他の作業に着手するな
3. 即座にresumeコマンドで再開

**再開コマンド:**
```
python3 scripts/claude_org.py --resume [task_id]
```

**禁止:**
- 新規タスクの着手
- 中断タスクを無視して別の作業をすること
- 「後でやる」という判断

中断されたタスクは中途半端な状態。再開して完了させよ。
