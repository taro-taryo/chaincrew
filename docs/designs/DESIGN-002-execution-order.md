# DESIGN-002: タスク分解時の実行順序自動決定

## 問題

`scripts/task_decomp.py`で分解されたタスクに実行順序が付与されていない。
分解後にユーザーに実行順序を尋ねる必要があり、非効率。

## あるべき姿

分解と同時に依存関係グラフからトポロジカルソートで実行順序を自動決定。
P0→P1→P2の優先度順に、依存関係を考慮して実行順序を決定。

---

## 1. 依存関係モデル

### 1.1 拡張タスク構造

```json
{
  "id": "H-001",
  "task": "タスク内容",
  "priority": "P0",
  "rationale": "理由",
  "source": "horizontal",
  "dependencies": ["H-002", "V-001"],   // NEW: 依存先タスクID
  "execution_order": 1                   // NEW: 実行順序（1から開始）
}
```

### 1.2 依存関係の種類

| 種類 | 説明 | 例 |
|------|------|-----|
| `blocks` | このタスクが完了するまで他が開始できない | 設計→実装 |
| `requires` | このタスクを開始するには他の完了が必要 | テスト→実装完了 |

**注:** 内部的には`dependencies`（requires）のみを使用。`blocks`は逆引きで導出。

---

## 2. プロンプト拡張

### 2.1 水平展開プロンプト（追加部分）

```
【出力形式】
JSON形式で出力してください:
{
  "axes": [
    {
      "discoveries": [
        {
          "id": "H-001",
          "task": "発見したタスク",
          "priority": "P0/P1/P2",
          "dependencies": ["H-002", "V-001"],  // 依存先ID（なければ空配列）
          "rationale": "なぜ見落とされがちか"
        }
      ]
    }
  ]
}

【依存関係の記述ルール】
- 他のタスクの完了が必要な場合、そのタスクIDを dependencies に記載
- 依存がない場合は空配列 []
- 循環依存は避けること
```

### 2.2 垂直展開プロンプト（追加部分）

同様に`dependencies`フィールドを追加。

---

## 3. トポロジカルソートアルゴリズム

### 3.1 Kahn's Algorithm

```python
def topological_sort(tasks: List[Dict]) -> List[Dict]:
    """
    Kahn's Algorithm によるトポロジカルソート

    Args:
        tasks: 依存関係を含むタスクリスト

    Returns:
        実行順序でソートされたタスクリスト

    Raises:
        ValueError: 循環依存が検出された場合
    """
    # タスクIDからタスクへのマップ
    task_map = {t["id"]: t for t in tasks}

    # 入次数（依存されている数）を計算
    in_degree = {t["id"]: 0 for t in tasks}
    for task in tasks:
        for dep_id in task.get("dependencies", []):
            if dep_id in in_degree:
                in_degree[task["id"]] += 1  # この行は間違い、修正必要

    # 入次数0のタスクをキューに追加
    queue = [tid for tid, deg in in_degree.items() if deg == 0]
    result = []

    while queue:
        # 優先度でソートして取り出し（P0 > P1 > P2）
        queue.sort(key=lambda tid: priority_order(task_map[tid]["priority"]))
        current_id = queue.pop(0)
        result.append(task_map[current_id])

        # このタスクに依存しているタスクの入次数を減らす
        for task in tasks:
            if current_id in task.get("dependencies", []):
                in_degree[task["id"]] -= 1
                if in_degree[task["id"]] == 0:
                    queue.append(task["id"])

    # 循環依存チェック
    if len(result) != len(tasks):
        raise ValueError("循環依存が検出されました")

    return result


def priority_order(priority: str) -> int:
    """優先度を数値に変換（小さいほど高優先度）"""
    return {"P0": 0, "P1": 1, "P2": 2}.get(priority, 3)
```

### 3.2 実行順序の付与

```python
def assign_execution_order(tasks: List[Dict]) -> List[Dict]:
    """
    トポロジカルソート後、実行順序を付与
    """
    sorted_tasks = topological_sort(tasks)

    for i, task in enumerate(sorted_tasks, start=1):
        task["execution_order"] = i

    return sorted_tasks
```

---

## 4. 実行順序決定ルール

### 4.1 優先度ルール

1. **P0（緊急）** が最優先
2. **P1（高優先度）** が次
3. **P2（通常）** が最後

### 4.2 同一優先度内ルール

同じ優先度の場合、依存関係グラフに従う:
1. 依存がないタスクが先
2. 依存があるタスクは依存先完了後

### 4.3 循環依存のフォールバック

循環依存が検出された場合:
1. 警告メッセージを出力
2. 循環グループを特定
3. 循環グループ内はIDの昇順で強制的に順序付け
4. ユーザーに確認を促す（手動解決が望ましい）

---

## 5. register_to_queue 拡張

### 5.1 順序情報の追加

```markdown
### タスク内容
- **理由:** rationale
- **登録日:** 2026-02-05 12:00
- **登録元:** task_decomp.py
- **実行順序:** 1/5           # NEW
- **依存:** H-002, V-001       # NEW
```

### 5.2 ソート済み登録

`register_to_queue()`は`execution_order`順にタスクを登録。
各優先度ファイル（p0.md, p1.md, p2.md）内でも順序を維持。

---

## 6. 実装計画

### Phase 1: プロンプト修正
- [ ] `build_horizontal_prompt()` に dependencies 記述ルールを追加
- [ ] `build_vertical_prompt()` に dependencies 記述ルールを追加

### Phase 2: 抽出ロジック修正
- [ ] `extract_tasks_from_horizontal()` で dependencies を抽出
- [ ] `extract_tasks_from_vertical()` で dependencies を抽出

### Phase 3: ソート実装
- [ ] `topological_sort()` 関数を実装
- [ ] `assign_execution_order()` 関数を実装
- [ ] 循環依存検出とフォールバック実装

### Phase 4: 登録処理修正
- [ ] `register_to_queue()` で順序情報を出力
- [ ] 優先度ファイル内の順序維持

### Phase 5: テスト
- [ ] 単体テスト: topological_sort
- [ ] 単体テスト: 循環依存検出
- [ ] 統合テスト: task_decomp.py end-to-end

---

## 7. テストケース

### 7.1 正常系

```python
# 入力
tasks = [
    {"id": "A", "priority": "P1", "dependencies": []},
    {"id": "B", "priority": "P0", "dependencies": ["A"]},
    {"id": "C", "priority": "P2", "dependencies": ["B"]},
]

# 期待結果
# A (P1, 依存なし) → B (P0, A依存) → C (P2, B依存)
# ただし優先度考慮で: A → B → C
```

### 7.2 循環依存

```python
# 入力
tasks = [
    {"id": "A", "dependencies": ["B"]},
    {"id": "B", "dependencies": ["A"]},
]

# 期待結果: ValueError または 警告 + フォールバック順序
```

### 7.3 複数独立グラフ

```python
# 入力
tasks = [
    {"id": "A", "priority": "P0", "dependencies": []},
    {"id": "B", "priority": "P0", "dependencies": []},
    {"id": "C", "priority": "P1", "dependencies": ["A"]},
]

# 期待結果: A, B (同時実行可能、ID順) → C
```

---

## 8. 完了条件

- [ ] 分解結果に `dependencies` と `execution_order` が含まれる
- [ ] P0 → P1 → P2 の優先度順が守られる
- [ ] 同一優先度内で依存関係順が守られる
- [ ] 循環依存が検出・報告される
- [ ] queue.md に順序情報が記録される
- [ ] 既存テストが通過する

---

*Created: 2026-02-05*
*Status: DESIGN PHASE*
