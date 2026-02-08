# 通常キュー実行

**状況:** 中断タスクなし、進行中タスクあり

**行動指示:**
1. current.mdの進行中タスク（🟡）を確認
2. 割り込みなしで継続実行
3. 完了したらcompleted.mdに記録

**確認コマンド:**
```
python3 scripts/task_stack_manager.py status
```

**禁止:**
- 新規タスクへの着手（current完了まで）
- 進行中タスクを無視して別作業
- 途中で放棄

**完了時:**
1. TaskStackManagerでpop
2. completed.mdに記録
3. queue.mdから次タスク選択

進行中タスクを最後まで完了させよ。
