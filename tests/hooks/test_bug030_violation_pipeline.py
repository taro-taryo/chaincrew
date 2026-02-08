#!/usr/bin/env python3
"""
BUG-030: 違反検知-是正パイプライン接続 テスト

テスト対象:
1. compliance_checker.py の write_to_violation_history()
2. inject_context.py の read_pending_violations() と _mark_violations_corrected()
3. パイプラインの結合テスト（write -> read -> corrected）
4. Phase 2: [PROHIBITED]違反記録、是正条件付きcorrected、エスカレーション

テストケース:
- TestWriteToViolationHistory (6件)
- TestReadPendingViolations (5件)
- TestPipelineIntegration (2件)
- TestProhibitedViolationRecord (2件) - Phase 2 修正A
- TestConditionalCorrected (3件) - Phase 2 修正B
- TestEscalation (4件) - Phase 2 修正C
"""

import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

# テスト対象モジュールのパス設定
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "chaincrew" / "hooks"))


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def temp_history(tmp_path, monkeypatch):
    """一時ディレクトリにhistory.jsonパスを向ける（compliance_checker用）"""
    history_file = tmp_path / "violations" / "history.json"
    history_file.parent.mkdir(parents=True)
    monkeypatch.setattr(
        "chaincrew.hooks.compliance_checker.VIOLATIONS_HISTORY_FILE",
        history_file,
    )
    return history_file


@pytest.fixture
def temp_history_ic(tmp_path, monkeypatch):
    """一時ディレクトリにhistory.jsonパスを向ける（inject_context用）"""
    history_file = tmp_path / "violations" / "history.json"
    history_file.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        "chaincrew.hooks.inject_context.VIOLATIONS_HISTORY_FILE",
        history_file,
    )
    # キャッシュをリセット
    monkeypatch.setattr(
        "chaincrew.hooks.inject_context._violation_cache_mtime", 0.0
    )
    monkeypatch.setattr(
        "chaincrew.hooks.inject_context._violation_cache_data", None
    )
    return history_file


@pytest.fixture
def temp_history_both(tmp_path, monkeypatch):
    """両モジュールで同じhistory.jsonパスを共有するfixture（結合テスト用）"""
    history_file = tmp_path / "violations" / "history.json"
    history_file.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        "chaincrew.hooks.compliance_checker.VIOLATIONS_HISTORY_FILE",
        history_file,
    )
    monkeypatch.setattr(
        "chaincrew.hooks.inject_context.VIOLATIONS_HISTORY_FILE",
        history_file,
    )
    # キャッシュをリセット
    monkeypatch.setattr(
        "chaincrew.hooks.inject_context._violation_cache_mtime", 0.0
    )
    monkeypatch.setattr(
        "chaincrew.hooks.inject_context._violation_cache_data", None
    )
    return history_file


def _make_violation(pattern_id="flow_skip", severity="high", category="flow",
                    description="テスト違反", matched="テストマッチ"):
    """テスト用の違反辞書を生成するヘルパー"""
    return {
        "pattern_id": pattern_id,
        "severity": severity,
        "category": category,
        "description": description,
        "matched": matched,
    }


# =============================================================================
# TestWriteToViolationHistory
# =============================================================================

class TestWriteToViolationHistory:
    """compliance_checker.write_to_violation_history() のテスト"""

    def test_write_basic(self, temp_history):
        """1. 基本的な書き込みテスト: 1件の違反がhistory.jsonに正しく保存される"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history

        violations = [_make_violation()]
        result = write_to_violation_history(violations, agent_id="test-agent", session_id="sess-001")

        assert result is True
        assert temp_history.exists()

        data = json.loads(temp_history.read_text(encoding="utf-8"))
        assert "violations" in data
        assert len(data["violations"]) == 1

        record = data["violations"][0]
        assert record["pattern_id"] == "flow_skip"
        assert record["severity"] == "high"
        assert record["category"] == "flow"
        assert record["agent_id"] == "test-agent"
        assert record["session_id"] == "sess-001"
        assert record["corrected"] is False
        assert record["repeat_count"] == 1
        assert "date" in record

    def test_write_empty_violations(self, temp_history):
        """2. 空の違反リストでは何もしない（Trueを返しファイルは作成されない）"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history

        result = write_to_violation_history([], agent_id="test-agent")

        assert result is True
        assert not temp_history.exists()

    def test_write_max_limit(self, temp_history):
        """3. 50件超で古いレコードが削除される"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history

        # まず50件書き込む（1件ずつ書くと遅いので、既存データを直接構築）
        initial_data = {
            "version": "1.0",
            "violations": [
                {
                    "date": "2026-01-01",
                    "severity": "medium",
                    "description": f"old-violation-{i}",
                    "action": "[COMPLY] test",
                    "repeat_count": 1,
                    "pattern_id": f"old_{i}",
                    "category": "flow",
                    "agent_id": "old-agent",
                    "session_id": "old-sess",
                    "corrected": True,
                }
                for i in range(50)
            ],
            "injection_rules": {},
        }
        temp_history.write_text(json.dumps(initial_data, ensure_ascii=False), encoding="utf-8")

        # 追加で2件書き込む → 合計52件 → 50件に切り詰め
        new_violations = [
            _make_violation(pattern_id="new_1"),
            _make_violation(pattern_id="new_2"),
        ]
        result = write_to_violation_history(new_violations, agent_id="new-agent")

        assert result is True
        data = json.loads(temp_history.read_text(encoding="utf-8"))
        assert len(data["violations"]) == 50

        # 最新2件は末尾に残っている
        assert data["violations"][-1]["pattern_id"] == "new_2"
        assert data["violations"][-2]["pattern_id"] == "new_1"

        # 最も古い2件（old_0, old_1）が削除されている
        pattern_ids = [v["pattern_id"] for v in data["violations"]]
        assert "old_0" not in pattern_ids
        assert "old_1" not in pattern_ids

    def test_write_repeat_count(self, temp_history):
        """4. 同一pattern_idのrepeat_countが正しくインクリメントされる"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history

        # 同じpattern_idで3回書き込む
        v = _make_violation(pattern_id="repeated_pattern")
        write_to_violation_history([v], agent_id="a1")
        write_to_violation_history([v], agent_id="a1")
        write_to_violation_history([v], agent_id="a1")

        data = json.loads(temp_history.read_text(encoding="utf-8"))
        assert len(data["violations"]) == 3
        assert data["violations"][0]["repeat_count"] == 1
        assert data["violations"][1]["repeat_count"] == 2
        assert data["violations"][2]["repeat_count"] == 3

    def test_write_creates_file(self, temp_history):
        """5. history.jsonが存在しない場合にファイルが作成される"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history

        # temp_historyフィクスチャはディレクトリだけ作り、ファイルは作らない
        assert not temp_history.exists()

        result = write_to_violation_history(
            [_make_violation()], agent_id="creator"
        )

        assert result is True
        assert temp_history.exists()

        data = json.loads(temp_history.read_text(encoding="utf-8"))
        assert data["version"] == "1.0"
        assert len(data["violations"]) == 1

    def test_write_failsafe(self, temp_history):
        """6. JSONが壊れている場合にクラッシュせずFalseを返す"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history

        # 壊れたJSONを書き込む
        temp_history.write_text("{broken json!!!", encoding="utf-8")

        result = write_to_violation_history(
            [_make_violation()], agent_id="failsafe-agent"
        )

        # json.loadsで失敗 → except → False
        assert result is False


# =============================================================================
# TestReadPendingViolations
# =============================================================================

class TestReadPendingViolations:
    """inject_context.read_pending_violations() のテスト"""

    def test_read_uncorrected(self, temp_history_ic):
        """7. corrected=falseのレコードが[COMPLY]形式で返る"""
        from chaincrew.hooks.inject_context import read_pending_violations

        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [
                {
                    "date": today,
                    "severity": "critical",
                    "description": "テスト: critical違反",
                    "action": "[COMPLY] 是正してください",
                    "repeat_count": 1,
                    "pattern_id": "test_critical",
                    "category": "compliance",
                    "agent_id": "agent-1",
                    "session_id": "sess-1",
                    "corrected": False,
                }
            ],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        lines = read_pending_violations()

        assert len(lines) > 0
        full_text = "\n".join(lines)
        assert "[COMPLY]" in full_text
        assert "テスト: critical違反" in full_text

    def test_read_all_corrected(self, temp_history_ic):
        """8. corrected=trueのレコードのみの場合は空リストが返る"""
        from chaincrew.hooks.inject_context import read_pending_violations

        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [
                {
                    "date": today,
                    "severity": "high",
                    "description": "既に是正済み",
                    "action": "[COMPLY] test",
                    "repeat_count": 1,
                    "pattern_id": "corrected_one",
                    "category": "flow",
                    "agent_id": "a1",
                    "session_id": "s1",
                    "corrected": True,
                }
            ],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        lines = read_pending_violations()
        assert lines == []

    def test_read_no_file(self, temp_history_ic):
        """9. history.jsonが存在しない場合は空リストが返る"""
        from chaincrew.hooks.inject_context import read_pending_violations

        # ファイルが存在しないことを確認
        assert not temp_history_ic.exists()

        lines = read_pending_violations()
        assert lines == []

    def test_read_injection_rules(self, temp_history_ic):
        """10. injection_rules（critical:max 3, high:max 2, medium:max 1）に従って件数制限される"""
        from chaincrew.hooks.inject_context import read_pending_violations

        today = datetime.now().strftime("%Y-%m-%d")

        # critical 5件, high 5件, medium 5件 = 15件を用意
        violations = []
        for i in range(5):
            violations.append({
                "date": today,
                "severity": "critical",
                "description": f"critical違反{i}",
                "action": "[COMPLY] critical action",
                "repeat_count": 1,
                "pattern_id": f"crit_{i}",
                "category": "compliance",
                "agent_id": "a1",
                "session_id": f"s_crit_{i}",
                "corrected": False,
            })
        for i in range(5):
            violations.append({
                "date": today,
                "severity": "high",
                "description": f"high違反{i}",
                "action": "[COMPLY] high action",
                "repeat_count": 1,
                "pattern_id": f"high_{i}",
                "category": "flow",
                "agent_id": "a1",
                "session_id": f"s_high_{i}",
                "corrected": False,
            })
        for i in range(5):
            violations.append({
                "date": today,
                "severity": "medium",
                "description": f"medium違反{i}",
                "action": "[COMPLY] medium action",
                "repeat_count": 1,
                "pattern_id": f"med_{i}",
                "category": "team",
                "agent_id": "a1",
                "session_id": f"s_med_{i}",
                "corrected": False,
            })

        data = {
            "version": "1.0",
            "violations": violations,
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        lines = read_pending_violations()
        full_text = "\n".join(lines)

        # 注入件数を確認: critical最大3 + high最大2 + medium最大1 = 最大6件
        # ヘッダー行に件数が含まれる
        assert "[COMPLY]" in full_text

        # 各severity の出現回数をカウント
        critical_count = full_text.count("[CRITICAL]")
        high_count = full_text.count("[HIGH]")
        medium_count = full_text.count("[MEDIUM]")

        assert critical_count <= 3
        assert high_count <= 2
        assert medium_count <= 1
        # 合計は最大6件
        assert critical_count + high_count + medium_count <= 6

    def test_read_marks_corrected(self, temp_history_ic):
        """11. 注入後にcorrectedフラグがtrueに更新される"""
        from chaincrew.hooks.inject_context import read_pending_violations

        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [
                {
                    "date": today,
                    "severity": "critical",
                    "description": "要是正",
                    "action": "[COMPLY] 是正アクション",
                    "repeat_count": 1,
                    "pattern_id": "mark_test",
                    "category": "compliance",
                    "agent_id": "a1",
                    "session_id": "s1",
                    "corrected": False,
                }
            ],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        # read_pending_violationsを呼ぶと内部で_mark_violations_correctedが実行される
        lines = read_pending_violations()
        assert len(lines) > 0  # 何か返された

        # ファイルを再読み込みしてcorrectedフラグを確認
        updated_data = json.loads(temp_history_ic.read_text(encoding="utf-8"))
        assert updated_data["violations"][0]["corrected"] is True


# =============================================================================
# TestPipelineIntegration
# =============================================================================

class TestPipelineIntegration:
    """write_to_violation_history -> read_pending_violations の結合テスト"""

    def test_write_then_read(self, temp_history_both):
        """12. write後にreadで[COMPLY]形式の是正指示が返る"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history
        from chaincrew.hooks.inject_context import read_pending_violations

        violations = [
            _make_violation(
                pattern_id="pipeline_test",
                severity="critical",
                category="compliance",
                description="パイプライン接続テスト",
                matched="テストマッチ",
            )
        ]

        # Step 1: write
        result = write_to_violation_history(violations, agent_id="pipe-agent", session_id="pipe-sess")
        assert result is True

        # Step 2: read
        lines = read_pending_violations()
        full_text = "\n".join(lines)

        assert "[COMPLY]" in full_text
        assert "パイプライン接続テスト" in full_text

    def test_read_twice(self, temp_history_both):
        """13. 2回目のreadではcorrected=trueのため空が返る"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history
        from chaincrew.hooks.inject_context import read_pending_violations

        violations = [
            _make_violation(
                pattern_id="twice_test",
                severity="critical",
                category="compliance",
                description="2回読みテスト",
                matched="テストマッチ2",
            )
        ]

        write_to_violation_history(violations, agent_id="twice-agent", session_id="twice-sess")

        # 1回目のread: 是正指示が返る
        lines1 = read_pending_violations()
        assert len(lines1) > 0
        assert "[COMPLY]" in "\n".join(lines1)

        # 2回目のread: corrected=trueなので空
        lines2 = read_pending_violations()
        assert lines2 == []


# =============================================================================
# Phase 2: TestProhibitedViolationRecord (修正A)
# =============================================================================

class TestProhibitedViolationRecord:
    """修正A: [PROHIBITED]発行時のviolation記録テスト"""

    def test_write_violation_available(self):
        """14. _WRITE_VIOLATION_AVAILABLEフラグがTrueであること"""
        from chaincrew.hooks.inject_context import _WRITE_VIOLATION_AVAILABLE
        assert _WRITE_VIOLATION_AVAILABLE is True

    def test_prohibited_records_to_history(self, temp_history_both):
        """15. [PROHIBITED]発行相当の違反がhistory.jsonに記録される"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history
        from chaincrew.hooks.inject_context import read_pending_violations

        # [PROHIBITED]発行時と同じ形式のviolation記録
        violations = [{
            "pattern_id": "prohibited_action_warned",
            "matched": "[PROHIBITED] issued for task TEST-001 (granularity=4)",
            "severity": "high",
            "category": "flow",
            "description": "[PROHIBITED]警告発行: タスクTEST-001の/assign未実行",
        }]
        result = write_to_violation_history(violations, agent_id="", session_id="test-sess")
        assert result is True

        # history.jsonにレコードが存在する
        data = json.loads(temp_history_both.read_text(encoding="utf-8"))
        assert len(data["violations"]) == 1
        record = data["violations"][0]
        assert record["pattern_id"] == "prohibited_action_warned"
        assert record["corrected"] is False


# =============================================================================
# Phase 2: TestConditionalCorrected (修正B)
# =============================================================================

class TestConditionalCorrected:
    """修正B: prohibited_action_warnedの是正条件付きcorrectedテスト"""

    def test_prohibited_stays_uncorrected_with_pending(self, temp_history_ic, monkeypatch):
        """16. pending_assign未解消時、prohibited_action_warnedはcorrected=falseのまま"""
        from chaincrew.hooks.inject_context import read_pending_violations

        # pending_assignが存在する（未解消）状態をモック
        monkeypatch.setattr(
            "chaincrew.hooks.inject_context.check_pending_assign",
            lambda: {"id": "TEST-001", "assign_executed": False}
        )

        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [{
                "date": today,
                "severity": "high",
                "description": "[PROHIBITED]警告発行: タスクTEST-001の/assign未実行",
                "action": "[COMPLY] /assignを実行してください",
                "repeat_count": 1,
                "pattern_id": "prohibited_action_warned",
                "category": "flow",
                "agent_id": "",
                "session_id": "test-sess",
                "corrected": False,
            }],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        # 1回目のread: [COMPLY]が返る
        lines1 = read_pending_violations()
        assert len(lines1) > 0

        # correctedはfalseのまま（pending_assign未解消）
        updated = json.loads(temp_history_ic.read_text(encoding="utf-8"))
        assert updated["violations"][0]["corrected"] is False

        # キャッシュリセット
        monkeypatch.setattr("chaincrew.hooks.inject_context._violation_cache_mtime", 0.0)
        monkeypatch.setattr("chaincrew.hooks.inject_context._violation_cache_data", None)

        # 2回目のread: まだcorrectedでないので再度[COMPLY]が返る
        lines2 = read_pending_violations()
        assert len(lines2) > 0

    def test_prohibited_corrected_when_resolved(self, temp_history_ic, monkeypatch):
        """17. pending_assign解消後、prohibited_action_warnedがcorrected=trueになる"""
        from chaincrew.hooks.inject_context import read_pending_violations

        # pending_assignが解消された状態（assign_executed=true）をモック
        monkeypatch.setattr(
            "chaincrew.hooks.inject_context.check_pending_assign",
            lambda: {"id": "TEST-001", "assign_executed": True}
        )

        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [{
                "date": today,
                "severity": "high",
                "description": "[PROHIBITED]警告発行: タスクTEST-001の/assign未実行",
                "action": "[COMPLY] /assignを実行してください",
                "repeat_count": 1,
                "pattern_id": "prohibited_action_warned",
                "category": "flow",
                "agent_id": "",
                "session_id": "test-sess",
                "corrected": False,
            }],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        # read: [COMPLY]が返り、correctedがtrueになる
        lines = read_pending_violations()
        assert len(lines) > 0

        updated = json.loads(temp_history_ic.read_text(encoding="utf-8"))
        assert updated["violations"][0]["corrected"] is True

    def test_prohibited_corrected_when_no_pending(self, temp_history_ic, monkeypatch):
        """18. pending_assignが存在しない場合、prohibited_action_warnedがcorrected=trueになる"""
        from chaincrew.hooks.inject_context import read_pending_violations

        # pending_assignが存在しない
        monkeypatch.setattr(
            "chaincrew.hooks.inject_context.check_pending_assign",
            lambda: None
        )

        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [{
                "date": today,
                "severity": "high",
                "description": "[PROHIBITED]警告発行: タスクTEST-001の/assign未実行",
                "action": "[COMPLY] /assignを実行してください",
                "repeat_count": 1,
                "pattern_id": "prohibited_action_warned",
                "category": "flow",
                "agent_id": "",
                "session_id": "test-sess",
                "corrected": False,
            }],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        lines = read_pending_violations()
        assert len(lines) > 0

        updated = json.loads(temp_history_ic.read_text(encoding="utf-8"))
        assert updated["violations"][0]["corrected"] is True


# =============================================================================
# Phase 2: TestEscalation (修正C)
# =============================================================================

class TestEscalation:
    """修正C: エスカレーション機構テスト"""

    def _make_history_with_repeat(self, temp_file, repeat_count):
        """指定repeat_countのhistory.jsonを生成するヘルパー"""
        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [{
                "date": today,
                "severity": "high",
                "description": "繰り返し違反テスト",
                "action": "[COMPLY] 是正してください",
                "repeat_count": repeat_count,
                "pattern_id": "escalation_test",
                "category": "flow",
                "agent_id": "a1",
                "session_id": "s1",
                "corrected": False,
            }],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_level_1_comply(self, temp_history_ic):
        """19. repeat_count=1: [COMPLY]タグで通常メッセージ"""
        from chaincrew.hooks.inject_context import read_pending_violations

        self._make_history_with_repeat(temp_history_ic, 1)
        lines = read_pending_violations()
        full_text = "\n".join(lines)

        assert "[COMPLY]" in full_text
        assert "[ESCALATION]" not in full_text
        assert "[OWNER-ALERT]" not in full_text

    def test_level_3_escalation(self, temp_history_ic):
        """20. repeat_count=3: [ESCALATION]タグで強い警告"""
        from chaincrew.hooks.inject_context import read_pending_violations

        self._make_history_with_repeat(temp_history_ic, 3)
        lines = read_pending_violations()
        full_text = "\n".join(lines)

        assert "[ESCALATION]" in full_text
        # ヘッダー行に[COMPLY]がないことを確認（action内の[COMPLY]は除外）
        header_lines = [l for l in lines if not l.strip().startswith("->")]
        header_text = "\n".join(header_lines)
        assert "[COMPLY] 未是正の違反が" not in header_text
        assert "[OWNER-ALERT]" not in full_text

    def test_level_5_owner_alert(self, temp_history_ic):
        """21. repeat_count=5: [OWNER-ALERT]タグで報告推奨"""
        from chaincrew.hooks.inject_context import read_pending_violations

        self._make_history_with_repeat(temp_history_ic, 5)
        lines = read_pending_violations()
        full_text = "\n".join(lines)

        assert "[OWNER-ALERT]" in full_text
        header_lines = [l for l in lines if not l.strip().startswith("->")]
        header_text = "\n".join(header_lines)
        assert "[COMPLY] 未是正の違反が" not in header_text
        assert "[ESCALATION]" not in full_text

    def test_max_repeat_determines_level(self, temp_history_ic):
        """22. 複数違反の場合、最大repeat_countでレベルが決まる"""
        from chaincrew.hooks.inject_context import read_pending_violations

        today = datetime.now().strftime("%Y-%m-%d")
        data = {
            "version": "1.0",
            "violations": [
                {
                    "date": today,
                    "severity": "critical",
                    "description": "違反1",
                    "action": "[COMPLY] action1",
                    "repeat_count": 1,
                    "pattern_id": "esc_multi_1",
                    "category": "compliance",
                    "agent_id": "a1",
                    "session_id": "s1",
                    "corrected": False,
                },
                {
                    "date": today,
                    "severity": "high",
                    "description": "違反2（5回繰り返し）",
                    "action": "[COMPLY] action2",
                    "repeat_count": 5,
                    "pattern_id": "esc_multi_2",
                    "category": "flow",
                    "agent_id": "a1",
                    "session_id": "s2",
                    "corrected": False,
                },
            ],
            "injection_rules": {
                "critical": {"max_count": 3},
                "high": {"max_count": 2, "days_threshold": 7},
                "medium": {"max_count": 1, "days_threshold": 3},
            },
        }
        temp_history_ic.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        lines = read_pending_violations()
        full_text = "\n".join(lines)

        # 最大repeat_count=5なので[OWNER-ALERT]
        assert "[OWNER-ALERT]" in full_text


# =============================================================================
# IMPROVE-014: TestArchiveViolations
# =============================================================================

class TestArchiveViolations:
    """IMPROVE-014: 違反履歴の自動分割テスト"""

    @pytest.fixture
    def temp_archive_env(self, tmp_path, monkeypatch):
        """アーカイブテスト用: history.jsonとarchiveディレクトリのパスを一時ディレクトリに向ける"""
        history_file = tmp_path / "violations" / "history.json"
        archive_dir = tmp_path / "violations" / "archive"
        history_file.parent.mkdir(parents=True)
        monkeypatch.setattr(
            "chaincrew.hooks.compliance_checker.VIOLATIONS_HISTORY_FILE",
            history_file,
        )
        monkeypatch.setattr(
            "chaincrew.hooks.compliance_checker.VIOLATIONS_ARCHIVE_DIR",
            archive_dir,
        )
        return history_file, archive_dir

    def _make_violations(self, count, prefix="v"):
        """指定件数のviolationレコードを生成するヘルパー"""
        return [
            {
                "date": "2026-01-01",
                "severity": "medium",
                "description": f"{prefix}-violation-{i}",
                "action": "[COMPLY] test",
                "repeat_count": 1,
                "pattern_id": f"{prefix}_{i}",
                "category": "flow",
                "agent_id": "test-agent",
                "session_id": "test-sess",
                "corrected": True,
            }
            for i in range(count)
        ]

    def test_no_archive_under_threshold(self, temp_archive_env):
        """23. 500件以下ではアーカイブが実行されない"""
        from chaincrew.hooks.compliance_checker import _archive_violations
        history_file, archive_dir = temp_archive_env

        violations = self._make_violations(500)
        result = _archive_violations(violations)

        assert len(result) == 500
        assert not archive_dir.exists()

    def test_archive_over_threshold(self, temp_archive_env):
        """24. 501件でアーカイブが実行され、最新100件が残る"""
        from chaincrew.hooks.compliance_checker import _archive_violations
        history_file, archive_dir = temp_archive_env

        violations = self._make_violations(501)
        result = _archive_violations(violations)

        # 最新100件が残る
        assert len(result) == 100
        # 最新のエントリが残っている（末尾のもの）
        assert result[-1]["pattern_id"] == "v_500"
        assert result[0]["pattern_id"] == "v_401"

        # アーカイブファイルが作成される
        assert archive_dir.exists()
        archive_files = list(archive_dir.glob("history_*.json"))
        assert len(archive_files) == 1

        # アーカイブの内容を確認
        archive_data = json.loads(archive_files[0].read_text(encoding="utf-8"))
        assert archive_data["count"] == 401
        assert len(archive_data["violations"]) == 401

    def test_archive_merge_same_day(self, temp_archive_env):
        """25. 同日に複数回アーカイブされた場合、既存アーカイブにマージされる"""
        from chaincrew.hooks.compliance_checker import _archive_violations
        history_file, archive_dir = temp_archive_env

        # 1回目のアーカイブ
        violations1 = self._make_violations(600, prefix="batch1")
        result1 = _archive_violations(violations1)
        assert len(result1) == 100

        # 2回目のアーカイブ（別のバッチ）
        violations2 = self._make_violations(600, prefix="batch2")
        result2 = _archive_violations(violations2)
        assert len(result2) == 100

        # アーカイブファイルは1つのまま（同日マージ）
        archive_files = list(archive_dir.glob("history_*.json"))
        assert len(archive_files) == 1

        # マージされたアーカイブの件数: 500 + 500 = 1000
        archive_data = json.loads(archive_files[0].read_text(encoding="utf-8"))
        assert archive_data["count"] == 1000
        assert len(archive_data["violations"]) == 1000

    def test_archive_via_write_to_violation_history(self, temp_archive_env):
        """26. write_to_violation_history経由でアーカイブが正しく動作する"""
        from chaincrew.hooks.compliance_checker import write_to_violation_history
        history_file, archive_dir = temp_archive_env

        # 先に500件のデータを直接書き込む
        initial_data = {
            "version": "1.0",
            "violations": self._make_violations(500),
            "injection_rules": {},
        }
        history_file.write_text(json.dumps(initial_data, ensure_ascii=False), encoding="utf-8")

        # 新しい違反を2件追加 → 合計502件 → アーカイブ発動
        new_violations = [
            _make_violation(pattern_id="trigger_1"),
            _make_violation(pattern_id="trigger_2"),
        ]
        result = write_to_violation_history(new_violations, agent_id="test-agent")
        assert result is True

        # history.jsonは50件以下（MAX_VIOLATION_HISTORYのフォールバック）
        data = json.loads(history_file.read_text(encoding="utf-8"))
        assert len(data["violations"]) <= 100

        # アーカイブファイルが作成されている
        archive_files = list(archive_dir.glob("history_*.json"))
        assert len(archive_files) == 1

        # 最新の2件（trigger_1, trigger_2）はhistory.jsonに残っている
        pattern_ids = [v["pattern_id"] for v in data["violations"]]
        assert "trigger_1" in pattern_ids
        assert "trigger_2" in pattern_ids

    def test_archive_failsafe(self, temp_archive_env, monkeypatch):
        """27. アーカイブ失敗時もデータが失われない（フェールセーフ）"""
        from chaincrew.hooks.compliance_checker import _archive_violations
        history_file, archive_dir = temp_archive_env

        # mkdir を例外にしてアーカイブを失敗させる
        def failing_mkdir(*args, **kwargs):
            raise OSError("Simulated failure")

        monkeypatch.setattr(
            "chaincrew.hooks.compliance_checker.VIOLATIONS_ARCHIVE_DIR",
            type('FakePath', (), {'mkdir': failing_mkdir, 'exists': lambda self: False})(),
        )

        violations = self._make_violations(600)
        result = _archive_violations(violations)

        # 元の配列がそのまま返される（データ喪失なし）
        assert len(result) == 600
