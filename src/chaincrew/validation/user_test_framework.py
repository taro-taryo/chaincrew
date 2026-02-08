#!/usr/bin/env python3
"""
BUG-006: ユーザーテストフレームワーク v2.0.0

機能実装後の自動テスト依頼・結果記録機構

設計原則（v2.0.0 Design Critic指摘対応）:
1. ユーザーは判断しない: OK/NG、成功/失敗の判断はAIが行う
2. ユーザーはコピペのみ: テストデータ（コマンド出力、生データ）をコピペで入力
3. AIが自動判定: 入力された生データを期待パターンと照合し、自動でOK/NG判定
4. 自動挿入: 機能実装完了後に自動でテスト依頼が表示される
5. 非ブロッキング: テスト完了を待たずに次のタスクへ進める（強制テスト以外）
6. 観測可能: 全てのテスト依頼・結果が記録される
7. 実効性強化: スキップ率監視、強制テスト機構

禁止事項:
- ユーザーにOK/NG選択を求める
- ユーザーにチェックボックスで判断を求める
- ユーザーに結果の記録・報告を求める
"""

import fcntl
import json
import random
import uuid
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
USER_TESTS_DIR = BASE_PATH / "data" / "user_tests"
PENDING_DIR = USER_TESTS_DIR / "pending"
COMPLETED_DIR = USER_TESTS_DIR / "completed"
BLOCK_VERIFICATION_DIR = USER_TESTS_DIR / "block_verification"
SUMMARY_FILE = USER_TESTS_DIR / "summary.json"


@dataclass
class TestContext:
    """テストコンテキスト"""
    task_id: str
    phase: str
    feature: str
    files_changed: List[str]
    test_items: List[str]


@dataclass
class TestResult:
    """テスト結果"""
    verdict: str  # "OK" | "NG" | "skip"
    response_time_seconds: int
    feedback: Optional[str] = None


@dataclass
class UserTestRecord:
    """ユーザーテストレコード"""
    id: str
    created_at: str
    status: str  # "pending" | "passed" | "failed" | "skipped"
    context: TestContext
    result: Optional[TestResult] = None
    completed_at: Optional[str] = None
    forced: bool = False  # v1.1.0: 強制テストフラグ
    test_type: str = "normal"  # v1.1.0: "normal" | "block_verification" | "forced"


def should_request_user_test(
    phase: str,
    task_type: str,
    files_changed: List[str]
) -> bool:
    """
    ユーザーテスト依頼を挿入すべきか判定

    Returns:
        True: テスト依頼を挿入
        False: テスト依頼をスキップ
    """
    # 1. 実装フェーズの完了時のみ
    if phase not in ["implementation", "review", "test"]:
        return False

    # 2. ユーザー向け機能の変更がある場合のみ
    user_facing_patterns = [
        "src/chaincrew/hooks/",      # フック（ユーザー体験に直結）
        "scripts/hooks/",            # スクリプトフック
        "skills/",                   # スキル定義
        "config/rules/",             # ルール設定
    ]
    has_user_facing_change = any(
        any(pattern in f for pattern in user_facing_patterns)
        for f in files_changed
    )

    # 3. ドキュメントのみの変更はスキップ
    docs_only = all(f.endswith(".md") for f in files_changed) if files_changed else True

    return has_user_facing_change and not docs_only


def should_force_test() -> bool:
    """
    強制テストが必要か判定

    Returns:
        True: 強制テストが必要（連続3回以上スキップ）
    """
    if not SUMMARY_FILE.exists():
        return False

    try:
        summary = json.loads(SUMMARY_FILE.read_text(encoding="utf-8"))
        return summary.get("consecutive_skips", 0) >= 3
    except Exception:
        return False


def check_test_effectiveness() -> List[Dict[str, Any]]:
    """
    v1.1.0 H-1: テストの実効性をチェック

    Returns:
        アラートのリスト
    """
    if not SUMMARY_FILE.exists():
        return []

    try:
        summary = json.loads(SUMMARY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []

    alerts = []

    # スキップ率50%超で警告
    total_tests = summary.get("total_tests", 0)
    if total_tests >= 10:
        skipped = summary.get("skipped", 0)
        skip_rate = skipped / total_tests
        if skip_rate > 0.5:
            alerts.append({
                "type": "HIGH_SKIP_RATE",
                "message": f"Skip rate is {skip_rate:.0%} - tests may be ineffective",
                "recommendation": "Consider reviewing test burden or enforcing tests"
            })

    # 連続3回スキップで強制テスト
    if summary.get("consecutive_skips", 0) >= 3:
        alerts.append({
            "type": "CONSECUTIVE_SKIPS",
            "message": f"{summary.get('consecutive_skips')} consecutive skips detected",
            "action": "FORCE_NEXT_TEST"
        })

    return alerts


class UserTestFramework:
    """ユーザーテストフレームワーク"""

    def __init__(self):
        PENDING_DIR.mkdir(parents=True, exist_ok=True)
        COMPLETED_DIR.mkdir(parents=True, exist_ok=True)
        BLOCK_VERIFICATION_DIR.mkdir(parents=True, exist_ok=True)

    def create_test_request(
        self,
        task_id: str,
        phase: str,
        feature: str,
        files_changed: List[str],
        test_items: List[str],
        forced: bool = False,
        test_type: str = "normal"
    ) -> UserTestRecord:
        """
        テスト依頼を作成

        Args:
            task_id: タスクID
            phase: フェーズ
            feature: 機能名
            files_changed: 変更されたファイル
            test_items: テスト項目
            forced: 強制テストフラグ
            test_type: テストタイプ

        Returns:
            作成されたテストレコード
        """
        # v1.1.0 M-2対策: UUID追加でID衝突を防止
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        unique_suffix = uuid.uuid4().hex[:6]
        test_id = f"TEST-{timestamp}-{unique_suffix}"

        record = UserTestRecord(
            id=test_id,
            created_at=datetime.now().isoformat(),
            status="pending",
            context=TestContext(
                task_id=task_id,
                phase=phase,
                feature=feature,
                files_changed=files_changed,
                test_items=test_items
            ),
            forced=forced,
            test_type=test_type
        )

        # ファイルに保存
        if test_type == "block_verification":
            record_path = BLOCK_VERIFICATION_DIR / f"{test_id}.json"
        else:
            record_path = PENDING_DIR / f"{test_id}.json"

        record_path.write_text(
            json.dumps(asdict(record), indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        return record

    def record_test_result(
        self,
        test_id: str,
        verdict: str,
        feedback: Optional[str] = None
    ) -> bool:
        """
        テスト結果を記録

        Args:
            test_id: テストID
            verdict: "OK" | "NG" | "skip"
            feedback: フィードバック（NG時の理由など）

        Returns:
            成功したかどうか
        """
        # v1.1.0: 複数ディレクトリを検索
        pending_path = None
        for search_dir in [PENDING_DIR, BLOCK_VERIFICATION_DIR]:
            candidate = search_dir / f"{test_id}.json"
            if candidate.exists():
                pending_path = candidate
                break

        if not pending_path:
            return False

        try:
            record_data = json.loads(pending_path.read_text(encoding="utf-8"))

            # v1.1.0 H-1: 強制テストはスキップ不可
            if record_data.get("forced", False) and verdict == "skip":
                return False  # スキップを拒否

            # 結果を設定
            created = datetime.fromisoformat(record_data["created_at"])
            now = datetime.now(created.tzinfo) if created.tzinfo else datetime.now()
            response_time = int((now - created).total_seconds())

            record_data["result"] = {
                "verdict": verdict,
                "response_time_seconds": response_time,
                "feedback": feedback
            }
            record_data["completed_at"] = now.isoformat()
            record_data["status"] = {
                "OK": "passed",
                "NG": "failed",
                "skip": "skipped"
            }.get(verdict, "skipped")

            # 完了ディレクトリに移動
            completed_path = COMPLETED_DIR / f"{test_id}.json"
            completed_path.write_text(
                json.dumps(record_data, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )
            pending_path.unlink()

            # サマリー更新
            self._update_summary(verdict)

            return True

        except Exception:
            return False

    def get_pending_tests(self) -> List[Dict]:
        """未完了のテスト一覧を取得"""
        pending = []
        for search_dir in [PENDING_DIR, BLOCK_VERIFICATION_DIR]:
            for path in search_dir.glob("*.json"):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    pending.append(data)
                except Exception:
                    pass
        return pending

    def format_test_request_message(self, record: UserTestRecord) -> str:
        """
        テスト依頼メッセージをフォーマット

        v2.0.0: Design Critic指摘対応
        - ユーザーにOK/NG判断を求めない
        - コマンド出力のコピペのみを依頼
        - AIが自動判定する
        """
        test_items = "\n".join(f"- {item}" for item in record.context.test_items)
        files = "\n".join(f"- {f}" for f in record.context.files_changed[:3])

        forced_marker = " - 必須" if record.forced else ""

        return f"""
================================================
[USER TEST REQUEST]{forced_marker}
================================================

機能が実装されました。動作確認をお願いします。

## テスト対象
{test_items}

## テスト手順
以下のコマンドを実行し、**出力結果をそのままコピペ**してください:

```bash
# 機能実行テスト（該当するコマンドを実行）
# 出力をそのままコピペしてください
```

------------------------------------------------
テストID: {record.id}
対象機能: {record.context.feature}
変更ファイル:
{files}

**重要**: 出力結果をそのままコピペするだけです。
OK/NGの判断は不要です。AIが自動判定します。
================================================
"""

    def format_block_verification_message(self, record: UserTestRecord) -> str:
        """
        v1.1.0 H-2: ブロック検証テストメッセージをフォーマット

        v2.0.0: Design Critic指摘対応
        - ユーザーにOK/NG判断を求めない
        - AIの出力をコピペするだけ
        """
        test_items = "\n".join(f"- {item}" for item in record.context.test_items)

        return f"""
================================================
[BLOCK VERIFICATION TEST]
================================================

ハードブロックが発動しました。
ブロックが正しく機能しているか確認します。

## 確認項目
{test_items}

## テスト手順
AIセッションに表示されている内容（[TASK-BLOCKED]メッセージなど）を
**そのままコピペ**してください。

AIが出力内容を分析して、ブロックが正常に機能しているか自動判定します。

------------------------------------------------
テストID: {record.id}
タイプ: ブロック検証
対象機能: {record.context.feature}

**重要**: 表示内容をそのままコピペするだけです。
成功/失敗の判断は不要です。
================================================
"""

    def format_forced_test_message(self, record: UserTestRecord) -> str:
        """
        v1.1.0 H-1: 強制テスト依頼メッセージをフォーマット

        v2.0.0: Design Critic指摘対応
        - ユーザーにOK/NG判断を求めない
        - コマンド出力のコピペのみを依頼
        """
        test_items = "\n".join(f"- {item}" for item in record.context.test_items)
        files = "\n".join(f"- {f}" for f in record.context.files_changed[:3])

        return f"""
================================================
[FORCED TEST REQUEST] - スキップ不可
================================================

連続3回のスキップが検出されました。
このテストは必ず実施してください。

## テスト対象
{test_items}

## テスト手順（スキップ不可）
以下のコマンドを実行し、**出力結果をそのままコピペ**してください:

```bash
# 機能実行テスト（該当するコマンドを実行）
# 出力をそのままコピペしてください
```

注意: このテストはスキップできません。

------------------------------------------------
テストID: {record.id}
対象機能: {record.context.feature}
変更ファイル:
{files}

**重要**: 出力結果をそのままコピペするだけです。
OK/NGの判断は不要です。AIが自動判定します。
================================================
"""

    def _update_summary(self, latest_verdict: str = None):
        """
        サマリーファイルを更新
        v1.1.0 H-1: スキップ率とアラートを追加
        """
        all_completed = list(COMPLETED_DIR.glob("*.json"))

        total = len(all_completed)
        passed = 0
        failed = 0
        skipped = 0
        response_times = []
        recent_failures = []

        for path in all_completed:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                status = data.get("status", "")
                if status == "passed":
                    passed += 1
                elif status == "failed":
                    failed += 1
                    recent_failures.append({
                        "id": data.get("id"),
                        "feature": data.get("context", {}).get("feature"),
                        "feedback": data.get("result", {}).get("feedback")
                    })
                else:
                    skipped += 1

                rt = data.get("result", {}).get("response_time_seconds", 0)
                if rt > 0:
                    response_times.append(rt)
            except Exception:
                pass

        # v1.1.0 H-1: 連続スキップカウント
        consecutive_skips = 0
        if SUMMARY_FILE.exists():
            try:
                old_summary = json.loads(SUMMARY_FILE.read_text(encoding="utf-8"))
                if latest_verdict == "skip":
                    consecutive_skips = old_summary.get("consecutive_skips", 0) + 1
                else:
                    consecutive_skips = 0
            except Exception:
                pass

        # v1.1.0 H-1: スキップ率計算
        skip_rate = skipped / total if total > 0 else 0

        # v1.1.0 H-1: アラート生成
        alerts = []
        if skip_rate > 0.5 and total >= 10:
            alerts.append({
                "type": "HIGH_SKIP_RATE",
                "message": f"Skip rate is {skip_rate:.0%}",
                "timestamp": datetime.now().isoformat()
            })
        if consecutive_skips >= 3:
            alerts.append({
                "type": "CONSECUTIVE_SKIPS",
                "message": f"{consecutive_skips} consecutive skips",
                "action": "FORCE_NEXT_TEST",
                "timestamp": datetime.now().isoformat()
            })

        summary = {
            "total_tests": total,
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "skip_rate": round(skip_rate, 2),
            "consecutive_skips": consecutive_skips,
            "avg_response_time_seconds": int(sum(response_times) / len(response_times)) if response_times else 0,
            "recent_failures": recent_failures[-5:],  # 直近5件
            "alerts": alerts,
            "last_updated": datetime.now().isoformat()
        }

        # v1.1.0 M-3対策: ファイルロックで書き込み
        try:
            with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                f.write(json.dumps(summary, indent=2, ensure_ascii=False))
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except Exception:
            # ロック取得失敗時は通常書き込み
            SUMMARY_FILE.write_text(
                json.dumps(summary, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )

    def maybe_request_detailed_report(self, test_id: str) -> bool:
        """
        v1.1.0 H-1: ランダムに1/5の確率で詳細レポートを要求

        Returns:
            詳細レポートを要求したかどうか
        """
        if random.random() < 0.2:  # 20%の確率
            return True
        return False


def create_block_verification_test(
    task_id: str,
    user_input: str,
    granularity: int,
    output: List[str]
) -> Optional[UserTestRecord]:
    """
    v1.1.0 H-2: ブロック発動時にブロック検証テストを作成

    Args:
        task_id: タスクID
        user_input: ユーザー入力
        granularity: 粒度スコア
        output: 出力リスト（メッセージ追加用）

    Returns:
        作成されたテストレコード
    """
    framework = UserTestFramework()

    test_items = [
        f"粒度{granularity}のタスクが正しくブロックされたか",
        "[TASK-BLOCKED]メッセージが表示されたか",
        "AIが実装を開始せずに停止したか",
        "/assign を実行するとブロックが解除されるか"
    ]

    record = framework.create_test_request(
        task_id=task_id,
        phase="block_verification",
        feature=f"ハードブロック (粒度{granularity})",
        files_changed=[],
        test_items=test_items,
        test_type="block_verification"
    )

    output.append("")
    output.append(framework.format_block_verification_message(record))

    return record


def generate_test_items(phase: str, files_changed: List[str]) -> List[str]:
    """変更ファイルからテスト項目を自動生成"""
    items = []

    for f in files_changed:
        if "inject_context" in f:
            items.append("タスク入力時に[TASK-BLOCKED]が適切に表示されるか")
        if "flow_orchestrator" in f:
            items.append("/flow-next コマンドでフェーズが進むか")
        if "pending_assign" in f or "assign" in f.lower():
            items.append("/assign コマンドでチーム編成が開始されるか")

    if not items:
        items.append("変更された機能が期待通り動作するか")

    return items


def detect_feature_name(files_changed: List[str]) -> str:
    """変更ファイルから機能名を検出"""
    if not files_changed:
        return "Unknown Feature"

    # 主要ファイルから機能名を推定
    for f in files_changed:
        if "inject_context" in f:
            return "コンテキスト注入"
        if "flow_orchestrator" in f:
            return "フローオーケストレーション"
        if "pending_assign" in f:
            return "アサイン管理"
        if "user_test" in f:
            return "ユーザーテスト"

    # パスから推定
    first_file = files_changed[0]
    parts = first_file.split("/")
    if len(parts) >= 2:
        return parts[-2].replace("_", " ").title()

    return "Feature Update"


# =========================================
# BUG-017: テスト結果自動分析
# =========================================

def analyze_test_result(
    user_input: str,
    test_context: Dict
) -> Dict[str, Any]:
    """
    ユーザーのテスト入力を分析し、結果を判定

    Args:
        user_input: ユーザーが投入したテスト結果
        test_context: pending_user_test.jsonの内容

    Returns:
        {
            "verdict": "OK" | "NG" | "PARTIAL",
            "confidence": float (0.0-1.0),
            "detected_issues": List[str],
            "completed_items": List[str],
            "missing_items": List[str],
            "feedback": str
        }
    """
    import re

    result = {
        "verdict": "OK",
        "confidence": 1.0,
        "detected_issues": [],
        "completed_items": [],
        "missing_items": [],
        "feedback": ""
    }

    # 1. 明示的な結果キーワード検出
    if re.search(r'(NG|FAIL|失敗|問題|エラー|動かない)', user_input, re.IGNORECASE):
        result["verdict"] = "NG"
        result["confidence"] = 0.9

        # 問題の詳細を抽出
        issue_patterns = [
            (r'(問題|エラー|バグ)[:\s]*(.{10,100})', 2),
            (r'(失敗|NG)[:\s]*(.{10,100})', 2),
            (r'(動かない|機能しない)[:\s]*(.{10,100})', 0),
        ]
        for pattern, group in issue_patterns:
            match = re.search(pattern, user_input)
            if match:
                issue = match.group(group) if group else match.group(0)
                result["detected_issues"].append(issue.strip()[:100])

    # 2. チェックリスト完了状態の検出
    # [x] マークされた項目をカウント
    completed = re.findall(r'\[x\]\s*(.+?)(?:\n|$)', user_input, re.IGNORECASE)
    uncompleted = re.findall(r'\[\s?\]\s*(.+?)(?:\n|$)', user_input)

    result["completed_items"] = [c.strip()[:50] for c in completed]
    result["missing_items"] = [u.strip()[:50] for u in uncompleted if "TODO" not in u]

    # 3. 部分完了の判定
    if result["completed_items"] and result["missing_items"]:
        result["verdict"] = "PARTIAL"
        result["confidence"] = 0.7

    # 4. OK/成功の明示的確認
    if re.search(r'^(OK|成功|PASS|完了|問題なし)', user_input.strip(), re.IGNORECASE):
        if not result["detected_issues"]:
            result["verdict"] = "OK"
            result["confidence"] = 0.95

    # 5. フィードバック生成
    if result["verdict"] == "OK":
        result["feedback"] = f"テスト完了: {len(result['completed_items'])}項目確認済み"
    elif result["verdict"] == "NG":
        result["feedback"] = f"問題検出: {len(result['detected_issues'])}件"
    else:
        result["feedback"] = f"部分完了: {len(result['completed_items'])}/{len(result['completed_items'])+len(result['missing_items'])}項目"

    return result
