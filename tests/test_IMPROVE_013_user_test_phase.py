#!/usr/bin/env python3
"""
IMPROVE-013 Phase 5: User Test Phase のテスト

テスト対象:
- check_user_test_requirement() - ユーザーテスト必須判定
- generate_user_test_input() - テスト入力ファイル自動生成
- 無限ループ防止 - カウンター機構
- 設定ファイルのバリデーション
"""

import json
import sys
import tempfile
from pathlib import Path
from typing import Dict, Any
import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime, timedelta

# テスト対象モジュール
sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "chaincrew" / "hooks"))

try:
    from flow_orchestrator import (
        check_user_test_requirement,
        generate_user_test_input,
        output_auto_continue_directive,
        _get_auto_continue_counter,
        _increment_auto_continue_counter,
        reset_auto_continue_counter,
        load_phase_requirements,
    )
except ImportError as e:
    print(f"Warning: Could not import flow_orchestrator: {e}")


# ========================================
# テスト1: check_user_test_requirement() のテスト
# ========================================

class TestCheckUserTestRequirement:
    """ユーザーテスト必須判定のテスト"""

    def setup_method(self):
        """各テスト前に実行"""
        self.phase_requirements = {
            "user_test_requirements": {
                "enabled": True,
                "required_task_types": [
                    "feature",
                    "bugfix",
                    "refactor",
                    "security",
                    "performance",
                ],
                "granularity_thresholds": {
                    "feature": 3,
                    "bugfix": 3,
                    "refactor": 4,
                    "security": 2,
                    "performance": 3,
                    "documentation": 5,
                    "research": 5,
                    "infrastructure": 4,
                },
                "default_granularity_threshold": 4,
                "skip_conditions": {
                    "documentation_only": True,
                    "test_only": True,
                    "config_only": True,
                    "explicit_skip": True,
                },
            }
        }

    @patch("flow_orchestrator.load_phase_requirements")
    def test_feature_required_with_sufficient_granularity(self, mock_load):
        """機能追加は粒度3以上で必須"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="feature",
            granularity=3
        )

        assert required is True
        assert "feature" in reason
        assert "3" in reason

    @patch("flow_orchestrator.load_phase_requirements")
    def test_feature_not_required_with_low_granularity(self, mock_load):
        """機能追加は粒度2以下では不要"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="feature",
            granularity=2
        )

        assert required is False
        assert "threshold" in reason

    @patch("flow_orchestrator.load_phase_requirements")
    def test_bugfix_required_with_sufficient_granularity(self, mock_load):
        """バグ修正は粒度3以上で必須"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="bugfix",
            granularity=3
        )

        assert required is True

    @patch("flow_orchestrator.load_phase_requirements")
    def test_security_required_with_lower_threshold(self, mock_load):
        """セキュリティは粒度2以上で必須（より厳格）"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="security",
            granularity=2
        )

        assert required is True

    @patch("flow_orchestrator.load_phase_requirements")
    def test_documentation_not_required_below_max_granularity(self, mock_load):
        """ドキュメントは粒度5未満では不要"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="documentation",
            granularity=4
        )

        assert required is False

    @patch("flow_orchestrator.load_phase_requirements")
    def test_unsupported_task_type(self, mock_load):
        """サポートされていないタスク種別は不要"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="unknown_type",
            granularity=5
        )

        assert required is False
        assert "not in required_task_types" in reason

    @patch("flow_orchestrator.load_phase_requirements")
    def test_skip_documentation_only(self, mock_load):
        """ドキュメントのみの変更はスキップ可能"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="feature",
            granularity=5,
            skip_flags=["documentation_only"]
        )

        assert required is False
        assert "documentation_only" in reason

    @patch("flow_orchestrator.load_phase_requirements")
    def test_skip_test_only(self, mock_load):
        """テストコードのみの変更はスキップ可能"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="feature",
            granularity=5,
            skip_flags=["test_only"]
        )

        assert required is False
        assert "test_only" in reason

    @patch("flow_orchestrator.load_phase_requirements")
    def test_skip_config_only(self, mock_load):
        """設定ファイルのみの変更はスキップ可能"""
        mock_load.return_value = self.phase_requirements

        required, reason = check_user_test_requirement(
            task_type="feature",
            granularity=5,
            skip_flags=["config_only"]
        )

        assert required is False
        assert "config_only" in reason

    @patch("flow_orchestrator.load_phase_requirements")
    def test_disabled_user_test(self, mock_load):
        """user_test_requirementsが無効な場合は不要"""
        requirements = self.phase_requirements.copy()
        requirements["user_test_requirements"]["enabled"] = False
        mock_load.return_value = requirements

        required, reason = check_user_test_requirement(
            task_type="feature",
            granularity=5
        )

        assert required is False
        assert "enabled = false" in reason


# ========================================
# テスト2: generate_user_test_input() のテスト
# ========================================

class TestGenerateUserTestInput:
    """テスト入力ファイル自動生成のテスト"""

    def setup_method(self):
        """各テスト前に実行"""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_path = Path(self.temp_dir.name)

        self.phase_requirements = {
            "test_input_generation": {
                "output_directory": str(self.base_path / "user-tests"),
                "filename_pattern": "{task_id}-test-input.txt",
                "generate_readme": True,
                "readme_pattern": "{task_id}-README.md",
                "templates": {
                    "feature": {
                        "sections": [
                            {
                                "name": "機能概要",
                                "description": "新機能の概要と目的"
                            },
                            {
                                "name": "テスト手順",
                                "description": "段階的なテスト手順"
                            }
                        ]
                    },
                    "bugfix": {
                        "sections": [
                            {
                                "name": "バグ再現手順",
                                "description": "修正前のバグ再現手順"
                            }
                        ]
                    },
                    "default": {
                        "sections": [
                            {
                                "name": "変更概要",
                                "description": "変更内容の概要"
                            }
                        ]
                    }
                }
            }
        }

    def teardown_method(self):
        """各テスト後に実行"""
        self.temp_dir.cleanup()

    def test_generate_test_input_file(self):
        """テスト入力ファイルが正しく生成される"""
        # パスを直接修正して実行
        temp_output_dir = self.base_path / "user-tests"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        with patch("flow_orchestrator.BASE_PATH", self.base_path):
            with patch("flow_orchestrator.load_phase_requirements", return_value=self.phase_requirements):
                success, file_path = generate_user_test_input(
                    task_id="TASK-20260205-001",
                    task_type="feature",
                    task_title="New User Authentication Feature"
                )

                assert success is True
                assert "test-input.txt" in file_path

                # ファイルが実際に作成されているか確認
                created_file = Path(file_path)
                assert created_file.exists()

                content = created_file.read_text(encoding="utf-8")
                assert "TASK-20260205-001" in content
                assert "feature" in content
                assert "新機能の概要" in content

    def test_generate_readme_file(self):
        """READMEファイルが生成される"""
        temp_output_dir = self.base_path / "user-tests"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        with patch("flow_orchestrator.BASE_PATH", self.base_path):
            with patch("flow_orchestrator.load_phase_requirements", return_value=self.phase_requirements):
                success, file_path = generate_user_test_input(
                    task_id="TASK-20260205-001",
                    task_type="feature",
                    task_title="New Feature"
                )

                assert success is True

                # README が作成されているか確認
                readme_path = Path(file_path).parent / "TASK-20260205-001-README.md"
                assert readme_path.exists()

                readme_content = readme_path.read_text(encoding="utf-8")
                assert "ユーザーテスト" in readme_content
                assert "TASK-20260205-001" in readme_content

    def test_bugfix_template(self):
        """バグ修正テンプレートが正しく適用される"""
        temp_output_dir = self.base_path / "user-tests"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        with patch("flow_orchestrator.BASE_PATH", self.base_path):
            with patch("flow_orchestrator.load_phase_requirements", return_value=self.phase_requirements):
                success, file_path = generate_user_test_input(
                    task_id="TASK-20260205-002",
                    task_type="bugfix",
                    task_title="Fix login bug"
                )

                assert success is True
                content = Path(file_path).read_text(encoding="utf-8")
                assert "バグ再現手順" in content

    def test_default_template_for_unknown_type(self):
        """未知のタイプはデフォルトテンプレートを使用"""
        temp_output_dir = self.base_path / "user-tests"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        with patch("flow_orchestrator.BASE_PATH", self.base_path):
            with patch("flow_orchestrator.load_phase_requirements", return_value=self.phase_requirements):
                success, file_path = generate_user_test_input(
                    task_id="TASK-20260205-003",
                    task_type="custom_type",
                    task_title="Custom task"
                )

                assert success is True
                content = Path(file_path).read_text(encoding="utf-8")
                assert "変更概要" in content

    def test_implementation_summary_included(self):
        """実装サマリーが含まれる"""
        temp_output_dir = self.base_path / "user-tests"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        with patch("flow_orchestrator.BASE_PATH", self.base_path):
            with patch("flow_orchestrator.load_phase_requirements", return_value=self.phase_requirements):
                impl_summary = "Added authentication module with JWT support"
                success, file_path = generate_user_test_input(
                    task_id="TASK-20260205-004",
                    task_type="feature",
                    task_title="Test",
                    implementation_summary=impl_summary
                )

                assert success is True
                content = Path(file_path).read_text(encoding="utf-8")
                assert "実装サマリー" in content
                assert impl_summary in content

    def test_test_results_summary_included(self):
        """テスト結果サマリーが含まれる"""
        temp_output_dir = self.base_path / "user-tests"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        with patch("flow_orchestrator.BASE_PATH", self.base_path):
            with patch("flow_orchestrator.load_phase_requirements", return_value=self.phase_requirements):
                test_summary = "All unit tests passed with 95% coverage"
                success, file_path = generate_user_test_input(
                    task_id="TASK-20260205-005",
                    task_type="feature",
                    task_title="Test",
                    test_results_summary=test_summary
                )

                assert success is True
                content = Path(file_path).read_text(encoding="utf-8")
                assert "自動テスト結果" in content
                assert test_summary in content


# ========================================
# テスト3: 無限ループ防止のテスト
# ========================================

class TestLoopPrevention:
    """無限ループ防止機構のテスト"""

    def setup_method(self):
        """各テスト前に実行"""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.counter_file = Path(self.temp_dir.name) / "counter.json"

    def teardown_method(self):
        """各テスト後に実行"""
        self.temp_dir.cleanup()

    def test_counter_increments(self):
        """カウンターが正しくインクリメントされる"""
        with patch("flow_orchestrator.AUTO_CONTINUE_COUNTER_FILE", self.counter_file):
            with patch("flow_orchestrator.load_phase_requirements", return_value={
                "auto_continue": {
                    "loop_prevention": {
                        "max_auto_continues": 3,
                        "reset_interval_minutes": 30
                    }
                }
            }):
                # 最初のカウンターは0
                initial = _get_auto_continue_counter("test_phase")
                assert initial == 0

                # インクリメント
                _increment_auto_continue_counter("test_phase")
                count_1 = _get_auto_continue_counter("test_phase")
                assert count_1 == 1

                # 再度インクリメント
                _increment_auto_continue_counter("test_phase")
                count_2 = _get_auto_continue_counter("test_phase")
                assert count_2 == 2

    def test_counter_reset(self):
        """カウンターがリセットできる"""
        with patch("flow_orchestrator.AUTO_CONTINUE_COUNTER_FILE", self.counter_file):
            with patch("flow_orchestrator.load_phase_requirements", return_value={
                "auto_continue": {
                    "loop_prevention": {
                        "max_auto_continues": 3,
                        "reset_interval_minutes": 30
                    }
                }
            }):
                # カウンター作成
                _increment_auto_continue_counter("test_phase")
                _increment_auto_continue_counter("test_phase")

                # リセット
                reset_auto_continue_counter("test_phase")
                count = _get_auto_continue_counter("test_phase")
                assert count == 0

    def test_auto_continue_directive_blocks_at_max(self):
        """最大回数でブロックされる"""
        with patch("flow_orchestrator.AUTO_CONTINUE_COUNTER_FILE", self.counter_file):
            with patch("flow_orchestrator.load_phase_requirements", return_value={
                "auto_continue": {
                    "enabled": True,
                    "tags": {
                        "directive": "[DIRECTIVE]",
                        "auto_execute": "[AUTO-EXECUTE]"
                    },
                    "loop_prevention": {
                        "max_auto_continues": 2,
                        "reset_interval_minutes": 30
                    }
                }
            }):
                # カウンターを最大値に設定（2回）
                _increment_auto_continue_counter("test_phase")
                _increment_auto_continue_counter("test_phase")

                # 3回目は上限到達でブロック
                output = output_auto_continue_directive(
                    phase_name="test_phase",
                    condition_met=True
                )

                assert "[LOOP-PREVENTION]" in output
                assert "[ESCALATION REQUIRED]" in output

    @patch("flow_orchestrator.AUTO_CONTINUE_COUNTER_FILE")
    @patch("flow_orchestrator.load_phase_requirements")
    def test_reset_interval_behavior(self, mock_load, mock_counter_file):
        """リセット間隔を経過したカウンターはリセットされる"""
        mock_counter_file.return_value = self.counter_file
        mock_counter_file.__str__ = lambda x: str(self.counter_file)
        mock_load.return_value = {
            "auto_continue": {
                "loop_prevention": {
                    "max_auto_continues": 3,
                    "reset_interval_minutes": 0  # 即座にリセット
                }
            }
        }

        # ファイルを作成して古い日時を設定
        counter_data = {
            "counters": {
                "test_phase": {
                    "count": 2,
                    "last_updated": (datetime.now() - timedelta(minutes=1)).isoformat()
                }
            }
        }
        self.counter_file.parent.mkdir(parents=True, exist_ok=True)
        self.counter_file.write_text(json.dumps(counter_data, ensure_ascii=False))

        # リセット間隔チェック: 古いカウンターは0として扱われる
        count = _get_auto_continue_counter("test_phase")
        assert count == 0


# ========================================
# テスト4: 設定ファイルのバリデーション
# ========================================

PHASE_REQUIREMENTS_FILE = Path(__file__).parent.parent / "config" / "phase_requirements.yaml"

@pytest.mark.skipif(
    not PHASE_REQUIREMENTS_FILE.exists(),
    reason="config/phase_requirements.yaml not tracked on clean-main (user-created)"
)
class TestConfigFileValidation:
    """設定ファイルのバリデーション"""

    def test_phase_requirements_file_exists(self):
        """phase_requirements.yamlが存在する"""
        phase_file = Path(__file__).parent.parent / "config" / "phase_requirements.yaml"
        assert phase_file.exists(), f"{phase_file} が見つかりません"

    def test_phase_requirements_yaml_syntax(self):
        """YAML構文エラーがないか"""
        phase_file = Path(__file__).parent.parent / "config" / "phase_requirements.yaml"

        try:
            import yaml
            with open(phase_file, 'r', encoding='utf-8') as f:
                content = yaml.safe_load(f)
            assert content is not None
        except yaml.YAMLError as e:
            pytest.fail(f"YAML構文エラー: {e}")

    def test_phase_requirements_required_fields(self):
        """必須フィールドが揃っているか"""
        phase_file = Path(__file__).parent.parent / "config" / "phase_requirements.yaml"

        try:
            import yaml
            with open(phase_file, 'r', encoding='utf-8') as f:
                content = yaml.safe_load(f)

            # 必須フィールド
            assert "user_test_requirements" in content
            assert "test_input_generation" in content
            assert "auto_continue" in content

            # user_test_requirements の必須フィールド
            user_test_req = content["user_test_requirements"]
            assert "enabled" in user_test_req
            assert "required_task_types" in user_test_req
            assert "granularity_thresholds" in user_test_req

            # test_input_generation の必須フィールド
            test_input_gen = content["test_input_generation"]
            assert "output_directory" in test_input_gen
            assert "filename_pattern" in test_input_gen
            assert "templates" in test_input_gen

            # auto_continue の必須フィールド
            auto_continue = content["auto_continue"]
            assert "enabled" in auto_continue
            assert "loop_prevention" in auto_continue

        except Exception as e:
            pytest.fail(f"設定ファイル検証エラー: {e}")

    def test_allocation_schema_file_exists(self):
        """allocation-schema.yamlが存在する"""
        schema_file = Path(__file__).parent.parent / "config" / "schemas" / "allocation-schema.yaml"
        assert schema_file.exists(), f"{schema_file} が見つかりません"

    def test_allocation_schema_yaml_syntax(self):
        """Allocationスキーマ YAML構文エラーがないか"""
        schema_file = Path(__file__).parent.parent / "config" / "schemas" / "allocation-schema.yaml"

        try:
            import yaml
            with open(schema_file, 'r', encoding='utf-8') as f:
                content = yaml.safe_load(f)
            assert content is not None
        except yaml.YAMLError as e:
            pytest.fail(f"YAML構文エラー: {e}")

    def test_standard_dev_flow_template_exists(self):
        """standard-dev-flow.yamlが存在する"""
        template_file = Path(__file__).parent.parent / "config" / "templates" / "standard-dev-flow.yaml"
        assert template_file.exists(), f"{template_file} が見つかりません"

    def test_standard_dev_flow_yaml_syntax(self):
        """Standard Dev Flow YAML構文エラーがないか"""
        template_file = Path(__file__).parent.parent / "config" / "templates" / "standard-dev-flow.yaml"

        try:
            import yaml
            with open(template_file, 'r', encoding='utf-8') as f:
                content = yaml.safe_load(f)
            assert content is not None
        except yaml.YAMLError as e:
            pytest.fail(f"YAML構文エラー: {e}")

    def test_user_test_phase_in_standard_template(self):
        """standard-dev-flow.yaml に user_test フェーズが含まれているか"""
        template_file = Path(__file__).parent.parent / "config" / "templates" / "standard-dev-flow.yaml"

        try:
            import yaml
            with open(template_file, 'r', encoding='utf-8') as f:
                content = yaml.safe_load(f)

            # user_test が conditional_phases に含まれているか
            conditional_phases = content.get("conditional_phases", [])
            assert "user_test" in conditional_phases

            # phases に user_test が含まれているか
            phases = content.get("phases", {})
            assert "user_test" in phases

            user_test_phase = phases.get("user_test", {})
            assert user_test_phase.get("conditional", {}).get("enabled") is True
            assert user_test_phase.get("conditional", {}).get("requirement_check") == "check_user_test_requirement"

        except Exception as e:
            pytest.fail(f"テンプレート検証エラー: {e}")


# ========================================
# テスト5: 統合テスト
# ========================================

class TestIntegration:
    """統合テスト"""

    def setup_method(self):
        """各テスト前に実行"""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_path = Path(self.temp_dir.name)

    def teardown_method(self):
        """各テスト後に実行"""
        self.temp_dir.cleanup()

    def test_full_user_test_workflow(self):
        """完全なユーザーテスト ワークフロー"""
        temp_output_dir = self.base_path / "user-tests"
        temp_output_dir.mkdir(parents=True, exist_ok=True)

        # 設定
        phase_requirements = {
            "user_test_requirements": {
                "enabled": True,
                "required_task_types": ["feature", "bugfix"],
                "granularity_thresholds": {
                    "feature": 3,
                    "bugfix": 3,
                },
                "default_granularity_threshold": 4,
                "skip_conditions": {
                    "documentation_only": True,
                },
            },
            "test_input_generation": {
                "output_directory": str(self.base_path / "user-tests"),
                "filename_pattern": "{task_id}-test-input.txt",
                "generate_readme": True,
                "readme_pattern": "{task_id}-README.md",
                "templates": {
                    "feature": {
                        "sections": [
                            {"name": "テスト概要", "description": "概要"}
                        ]
                    },
                    "default": {
                        "sections": [
                            {"name": "変更概要", "description": "概要"}
                        ]
                    }
                }
            },
            "auto_continue": {
                "enabled": True,
                "tags": {
                    "directive": "[DIRECTIVE]",
                    "auto_execute": "[AUTO-EXECUTE]"
                },
                "loop_prevention": {
                    "max_auto_continues": 10,  # 高い値に設定（ループ防止テストと干渉しないように）
                    "reset_interval_minutes": 30
                }
            }
        }

        with patch("flow_orchestrator.BASE_PATH", self.base_path):
            with patch("flow_orchestrator.load_phase_requirements", return_value=phase_requirements):
                # カウンターファイルをリセット（前回テストの状態汚染防止）
                import flow_orchestrator
                with patch("flow_orchestrator.AUTO_CONTINUE_COUNTER_FILE", self.base_path / "data" / "state" / "auto_continue_counter.json"):
                    # ワークフロー実行
                    # 1. ユーザーテスト必須判定
                    required, reason = check_user_test_requirement(
                        task_type="feature",
                        granularity=4
                    )
                    assert required is True

                    # 2. テスト入力ファイル生成
                    success, file_path = generate_user_test_input(
                        task_id="TASK-20260205-100",
                        task_type="feature",
                        task_title="Integration Test Feature"
                    )
                    assert success is True
                    assert Path(file_path).exists()

                    # 3. 自動継続指示
                    directive = output_auto_continue_directive(
                        phase_name="integration_test_unique",
                        condition_met=True
                    )
                    assert "[DIRECTIVE]" in directive
                    assert "[AUTO-EXECUTE]" in directive


# ========================================
# テスト実行メイン
# ========================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
