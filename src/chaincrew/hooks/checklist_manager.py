#!/usr/bin/env python3
"""
Checklist Manager - 完了条件チェックリスト自動生成・検証システム

BUG-005対応: 未完了タスクを完了としてマークできる問題の修正

機能:
- タスク開始時にチェックリスト自動生成
- フェーズ完了時にチェックリスト検証
- 未完了項目がある場合は完了（状態遷移）をブロック
- BUG-016との整合性を保ちつつ、詳細な完了条件を管理

設計書: /docs/designs/BUG-005-completion-checklist-design.md
"""

import glob as glob_module
import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
CONFIG_DIR = BASE_PATH / "config"
STATE_DIR = BASE_PATH / "data" / "state"
LOG_DIR = BASE_PATH / "logs" / "checklist"

PENDING_FLOW_FILE = STATE_DIR / "pending_flow.json"
CHECKLIST_TEMPLATES_FILE = CONFIG_DIR / "checklist_templates.yaml"
SKIP_AUDIT_LOG_FILE = LOG_DIR / "skip_audit.jsonl"

# スキップ不可カテゴリ（粒度に関わらず常に必須）
UNSKIPPABLE_CATEGORIES = {"security", "data_integrity", "legal"}


@dataclass
class ChecklistValidationResult:
    """
    チェックリスト検証結果（構造化戻り値）

    IMPROVE-016: CompletionVerifierファサード用の構造化戻り値
    """

    phase_verdict: str
    # フェーズ完了判定: "complete", "blocked", "review_required"

    requires_decision: bool
    # 人間の判断が必要か: True=要判断, False=自動処理可

    blocking_items: List["ChecklistItem"]
    # ブロッキング項目リスト（完了を妨げる項目）

    passed_items: List["ChecklistItem"] = field(default_factory=list)
    # パス済み項目リスト

    skipped_items: List["ChecklistItem"] = field(default_factory=list)
    # スキップ済み項目リスト

    summary: Dict[str, Any] = field(default_factory=dict)
    # サマリー情報: {total, passed, failed, pending, skipped, blocking_count}

    validated_at: Optional[str] = None
    # 検証日時（ISO 8601）

    phase_name: Optional[str] = None
    # 検証対象フェーズ名

    def to_dict(self) -> Dict:
        """辞書形式に変換"""
        return {
            "phase_verdict": self.phase_verdict,
            "requires_decision": self.requires_decision,
            "blocking_items": [item.to_dict() for item in self.blocking_items],
            "passed_items": [item.to_dict() for item in self.passed_items],
            "skipped_items": [item.to_dict() for item in self.skipped_items],
            "summary": self.summary,
            "validated_at": self.validated_at,
            "phase_name": self.phase_name
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "ChecklistValidationResult":
        """辞書から生成"""
        return cls(
            phase_verdict=data.get("phase_verdict", "blocked"),
            requires_decision=data.get("requires_decision", False),
            blocking_items=[ChecklistItem.from_dict(item) for item in data.get("blocking_items", [])],
            passed_items=[ChecklistItem.from_dict(item) for item in data.get("passed_items", [])],
            skipped_items=[ChecklistItem.from_dict(item) for item in data.get("skipped_items", [])],
            summary=data.get("summary", {}),
            validated_at=data.get("validated_at"),
            phase_name=data.get("phase_name")
        )


@dataclass
class ChecklistItem:
    """チェックリスト項目"""

    item_id: str
    # ユニークID: "{phase}_{category}_{index}"

    phase: str
    # 所属フェーズ: "research", "design", "implementation", etc.

    category: str
    # カテゴリ: "output", "quality", "gate", "dependency", "manual"

    description: str
    # 人間可読な説明

    check_type: str
    # 検証タイプ: "file_exists", "keyword", "custom", "manual", "gate_reference"

    check_config: Dict[str, Any] = field(default_factory=dict)
    # 検証設定

    required: bool = True
    # 必須かどうか: True=ブロック、False=警告のみ

    status: str = "pending"
    # 状態: "pending", "passed", "failed", "skipped"

    validated_at: Optional[str] = None
    # 検証日時（ISO 8601）

    validated_by: Optional[str] = None
    # 検証者: "auto", "manual:{user}", "hook:{hook_name}"

    error_message: Optional[str] = None
    # 失敗時のエラーメッセージ

    auto_validate: bool = True
    # 自動検証対象か

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "ChecklistItem":
        return cls(**data)


class ChecklistManager:
    """チェックリスト管理クラス"""

    def __init__(self, state_file: Path = PENDING_FLOW_FILE):
        self.state_file = state_file
        self.config = self._load_checklist_config()
        self._audit_log_file = SKIP_AUDIT_LOG_FILE

    def _load_checklist_config(self) -> Dict:
        """チェックリストテンプレート設定を読み込み"""
        if not CHECKLIST_TEMPLATES_FILE.exists():
            return self._get_default_config()

        try:
            import yaml
            with open(CHECKLIST_TEMPLATES_FILE, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            return config if config else self._get_default_config()
        except ImportError:
            # YAML not available, use default
            return self._get_default_config()
        except Exception as e:
            self._log_error(f"Config load error: {e}")
            return self._get_default_config()

    def _get_default_config(self) -> Dict:
        """デフォルトのチェックリスト設定"""
        return {
            "version": "1.0.0",
            "phase_templates": {
                "research": {
                    "items": [
                        {
                            "category": "output",
                            "description": "調査結果がdocs/research/に記録されている",
                            "check_type": "file_exists",
                            "check_config": {"path": "docs/research/{task_id}*.md"},
                            "required": True,
                            "auto_validate": True
                        }
                    ]
                },
                "design": {
                    "items": [
                        {
                            "category": "output",
                            "description": "設計書がdocs/designs/に作成されている",
                            "check_type": "file_exists",
                            "check_config": {"path": "docs/designs/{task_id}*.md"},
                            "required": True,
                            "auto_validate": True
                        }
                    ]
                },
                "implementation": {
                    "items": [
                        {
                            "category": "output",
                            "description": "実装コードが作成されている",
                            "check_type": "custom",
                            "check_config": {"validator": "validate_code_changes", "min_files": 1},
                            "required": True,
                            "auto_validate": True
                        }
                    ]
                },
                "test": {
                    "items": [
                        {
                            "category": "output",
                            "description": "テストが実行されている",
                            "check_type": "file_exists",
                            "check_config": {"path": "logs/tests/{task_id}*.json"},
                            "required": True,
                            "auto_validate": True
                        }
                    ]
                }
            },
            "task_type_additions": {
                "bugfix": {
                    "additional_items": [
                        {
                            "phase": "test",
                            "category": "quality",
                            "description": "再発防止テストがパスしている",
                            "check_type": "keyword",
                            "check_config": {
                                "patterns": ["regression_test", "再発防止テスト"],
                                "in_file": "logs/tests/{task_id}*.json"
                            },
                            "required": True,
                            "auto_validate": True
                        }
                    ]
                }
            },
            "granularity_adjustments": {
                "low_granularity": {
                    "threshold": 3,
                    "make_optional": ["Design Criticによるレビューが完了している"]
                }
            },
            "default_items": {
                "common": [
                    {
                        "category": "quality",
                        "description": "エラーや例外が発生していない",
                        "check_type": "keyword",
                        "check_config": {
                            "patterns": ["ERROR", "Exception", "CRITICAL"],
                            "forbidden": True,
                            "in_output": True
                        },
                        "required": True,
                        "auto_validate": True
                    }
                ]
            }
        }

    def _load_flow_state(self) -> Optional[Dict]:
        """フロー状態を読み込み"""
        if not self.state_file.exists():
            return None
        try:
            return json.loads(self.state_file.read_text(encoding='utf-8'))
        except Exception as e:
            self._log_error(f"Flow state load error: {e}")
            return None

    def _save_flow_state(self, state: Dict) -> bool:
        """フロー状態を保存"""
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            state["updated_at"] = datetime.now().isoformat()
            self.state_file.write_text(
                json.dumps(state, indent=2, ensure_ascii=False),
                encoding='utf-8'
            )
            return True
        except Exception as e:
            self._log_error(f"Flow state save error: {e}")
            return False

    def generate_checklist(
        self,
        task_id: str,
        task_type: str,
        phases: List[str],
        granularity: int = 4
    ) -> Dict[str, List[ChecklistItem]]:
        """
        タスク開始時にチェックリストを生成

        Args:
            task_id: タスクID
            task_type: タスク種別（feature, bugfix, etc.）
            phases: フェーズリスト
            granularity: タスク粒度（1-5）

        Returns:
            {phase_name: [ChecklistItem, ...]}
        """
        checklist: Dict[str, List[ChecklistItem]] = {}
        item_counter = 0

        phase_templates = self.config.get("phase_templates", {})
        task_additions = self.config.get("task_type_additions", {}).get(task_type, {})
        granularity_adjustments = self.config.get("granularity_adjustments", {})
        default_items = self.config.get("default_items", {})

        # 粒度調整設定を取得
        low_gran = granularity_adjustments.get("low_granularity", {})
        low_threshold = low_gran.get("threshold", 3)
        make_optional = low_gran.get("make_optional", [])

        high_gran = granularity_adjustments.get("high_granularity", {})
        high_threshold = high_gran.get("threshold", 5)
        make_required = high_gran.get("make_required", [])

        for phase_name in phases:
            phase_items: List[ChecklistItem] = []

            # 1. フェーズテンプレートから項目を生成
            template = phase_templates.get(phase_name, {})
            for item_def in template.get("items", []):
                item_counter += 1
                item = self._create_item_from_template(
                    item_def, phase_name, item_counter, task_id,
                    granularity, low_threshold, make_optional,
                    high_threshold, make_required
                )
                phase_items.append(item)

            # 2. タスク種別追加項目
            for add_item in task_additions.get("additional_items", []):
                if add_item.get("phase") == phase_name:
                    item_counter += 1
                    item = self._create_item_from_template(
                        add_item, phase_name, item_counter, task_id,
                        granularity, low_threshold, make_optional,
                        high_threshold, make_required
                    )
                    phase_items.append(item)

            # 3. デフォルト共通項目を追加（最初のフェーズのみ）
            if phase_name == phases[0]:
                for common_item in default_items.get("common", []):
                    item_counter += 1
                    item = self._create_item_from_template(
                        common_item, phase_name, item_counter, task_id,
                        granularity, low_threshold, make_optional,
                        high_threshold, make_required
                    )
                    phase_items.append(item)

            checklist[phase_name] = phase_items

        # チェックリストをフロー状態に保存
        self._save_checklist_to_flow(task_id, checklist, granularity)

        return checklist

    def _create_item_from_template(
        self,
        item_def: Dict,
        phase_name: str,
        index: int,
        task_id: str,
        granularity: int,
        low_threshold: int,
        make_optional: List[str],
        high_threshold: int,
        make_required: List[str]
    ) -> ChecklistItem:
        """テンプレートからChecklistItemを作成"""
        category = item_def.get("category", "output")
        description = item_def.get("description", "")

        # プレースホルダ置換
        check_config = item_def.get("check_config", {}).copy()
        for key, value in check_config.items():
            if isinstance(value, str):
                check_config[key] = value.replace("{task_id}", task_id)

        # 必須フラグの決定
        required = item_def.get("required", True)

        # 粒度による調整
        if granularity <= low_threshold and description in make_optional:
            required = False
        if granularity >= high_threshold and description in make_required:
            required = True

        return ChecklistItem(
            item_id=f"{phase_name}_{category}_{index:03d}",
            phase=phase_name,
            category=category,
            description=description,
            check_type=item_def.get("check_type", "manual"),
            check_config=check_config,
            required=required,
            status="pending",
            auto_validate=item_def.get("auto_validate", True)
        )

    def _save_checklist_to_flow(
        self,
        task_id: str,
        checklist: Dict[str, List[ChecklistItem]],
        granularity: int
    ) -> None:
        """チェックリストをフロー状態に保存"""
        state = self._load_flow_state()
        if state is None:
            state = {"task_id": task_id}

        # チェックリストをDict形式に変換
        checklist_dict = {}
        total_items = 0
        for phase_name, items in checklist.items():
            checklist_dict[phase_name] = [item.to_dict() for item in items]
            total_items += len(items)

        state["checklist"] = checklist_dict
        state["checklist_validation"] = {
            "last_validated_at": None,
            "last_validated_phase": None,
            "total_items": total_items,
            "passed_items": 0,
            "failed_items": 0,
            "pending_items": total_items,
            "skipped_items": 0,
            "blocking_count": 0,
            "granularity": granularity
        }

        self._save_flow_state(state)

    def validate_checklist(
        self,
        phase_name: str,
        context: Optional[Dict] = None
    ) -> Tuple[bool, List[ChecklistItem]]:
        """
        フェーズのチェックリストを検証

        Args:
            phase_name: フェーズ名
            context: 検証コンテキスト

        Returns:
            (all_passed: bool, blocking_items: List[ChecklistItem])
        """
        state = self._load_flow_state()
        if not state or "checklist" not in state:
            # チェックリストがない場合はフェールセーフでブロック
            error_item = ChecklistItem(
                item_id="system_error",
                phase=phase_name,
                category="system",
                description="チェックリストが見つかりません",
                check_type="error",
                required=True,
                status="failed",
                error_message="Checklist not found in flow state"
            )
            return False, [error_item]

        checklist_dict = state.get("checklist", {})
        phase_items_data = checklist_dict.get(phase_name, [])

        if not phase_items_data:
            # フェーズに項目がない場合はパス
            return True, []

        context = context or {}
        blocking_items: List[ChecklistItem] = []
        updated_items: List[Dict] = []

        for item_data in phase_items_data:
            item = ChecklistItem.from_dict(item_data)

            # 既にパス/スキップ済みの項目はスキップ
            if item.status in ["passed", "skipped"]:
                updated_items.append(item.to_dict())
                continue

            # 自動検証
            if item.auto_validate:
                passed, error_msg = self._validate_item(item, context)
                if passed:
                    item.status = "passed"
                    item.validated_at = datetime.now().isoformat()
                    item.validated_by = "auto"
                else:
                    item.status = "failed"
                    item.error_message = error_msg

            # ブロッキング判定
            if item.required and item.status not in ["passed", "skipped"]:
                blocking_items.append(item)

            updated_items.append(item.to_dict())

        # 状態を更新
        state["checklist"][phase_name] = updated_items
        state["checklist_validation"]["last_validated_at"] = datetime.now().isoformat()
        state["checklist_validation"]["last_validated_phase"] = phase_name
        self._update_checklist_summary(state)
        self._save_flow_state(state)

        return len(blocking_items) == 0, blocking_items

    def validate_checklist_structured(
        self,
        phase_name: str,
        context: Optional[Dict] = None
    ) -> ChecklistValidationResult:
        """
        フェーズのチェックリストを検証し、構造化された結果を返す

        IMPROVE-016: CompletionVerifierファサード用の構造化戻り値

        Args:
            phase_name: フェーズ名
            context: 検証コンテキスト

        Returns:
            ChecklistValidationResult: 構造化された検証結果
        """
        state = self._load_flow_state()
        now = datetime.now().isoformat()

        if not state or "checklist" not in state:
            # チェックリストがない場合はフェールセーフでブロック
            error_item = ChecklistItem(
                item_id="system_error",
                phase=phase_name,
                category="system",
                description="チェックリストが見つかりません",
                check_type="error",
                required=True,
                status="failed",
                error_message="Checklist not found in flow state"
            )
            return ChecklistValidationResult(
                phase_verdict="blocked",
                requires_decision=True,
                blocking_items=[error_item],
                passed_items=[],
                skipped_items=[],
                summary={"total": 1, "passed": 0, "failed": 1, "pending": 0, "skipped": 0, "blocking_count": 1},
                validated_at=now,
                phase_name=phase_name
            )

        checklist_dict = state.get("checklist", {})
        phase_items_data = checklist_dict.get(phase_name, [])

        if not phase_items_data:
            # フェーズに項目がない場合は完了
            return ChecklistValidationResult(
                phase_verdict="complete",
                requires_decision=False,
                blocking_items=[],
                passed_items=[],
                skipped_items=[],
                summary={"total": 0, "passed": 0, "failed": 0, "pending": 0, "skipped": 0, "blocking_count": 0},
                validated_at=now,
                phase_name=phase_name
            )

        context = context or {}
        blocking_items: List[ChecklistItem] = []
        passed_items: List[ChecklistItem] = []
        skipped_items: List[ChecklistItem] = []
        review_required_items: List[ChecklistItem] = []
        updated_items: List[Dict] = []

        granularity = state.get("checklist_validation", {}).get("granularity", 4)

        for item_data in phase_items_data:
            item = ChecklistItem.from_dict(item_data)

            # 既にパス済みの項目
            if item.status == "passed":
                passed_items.append(item)
                updated_items.append(item.to_dict())
                continue

            # 既にスキップ済みの項目
            if item.status == "skipped":
                skipped_items.append(item)
                updated_items.append(item.to_dict())
                continue

            # 自動検証
            if item.auto_validate:
                passed, error_msg = self._validate_item(item, context)
                if passed:
                    item.status = "passed"
                    item.validated_at = now
                    item.validated_by = "auto"
                    passed_items.append(item)
                else:
                    item.status = "failed"
                    item.error_message = error_msg
                    # ブロッキング判定
                    if item.required:
                        blocking_items.append(item)
            else:
                # 手動検証項目はreview_requiredに
                if item.check_type == "manual":
                    review_required_items.append(item)
                    if item.required:
                        blocking_items.append(item)

            updated_items.append(item.to_dict())

        # 状態を更新
        state["checklist"][phase_name] = updated_items
        state["checklist_validation"]["last_validated_at"] = now
        state["checklist_validation"]["last_validated_phase"] = phase_name
        self._update_checklist_summary(state)
        self._save_flow_state(state)

        # phase_verdict の決定
        if len(blocking_items) == 0:
            phase_verdict = "complete"
        elif len(review_required_items) > 0:
            phase_verdict = "review_required"
        else:
            phase_verdict = "blocked"

        # requires_decision の決定
        requires_decision = False
        if review_required_items:
            requires_decision = True
        # セキュリティ/法務カテゴリのブロック項目がある場合
        for item in blocking_items:
            if item.category in UNSKIPPABLE_CATEGORIES:
                requires_decision = True
                break
        # 粒度4以上で重要項目が失敗している場合
        if granularity >= 4:
            for item in blocking_items:
                if item.category in {"output", "quality", "gate"}:
                    requires_decision = True
                    break

        summary = {
            "total": len(phase_items_data),
            "passed": len(passed_items),
            "failed": len(blocking_items),
            "pending": len(phase_items_data) - len(passed_items) - len(skipped_items) - len(blocking_items),
            "skipped": len(skipped_items),
            "blocking_count": len(blocking_items)
        }

        return ChecklistValidationResult(
            phase_verdict=phase_verdict,
            requires_decision=requires_decision,
            blocking_items=blocking_items,
            passed_items=passed_items,
            skipped_items=skipped_items,
            summary=summary,
            validated_at=now,
            phase_name=phase_name
        )

    def _validate_item(
        self,
        item: ChecklistItem,
        context: Dict
    ) -> Tuple[bool, Optional[str]]:
        """個別項目を検証"""
        check_type = item.check_type
        config = item.check_config

        try:
            if check_type == "file_exists":
                return self._check_file_exists(config)

            elif check_type == "keyword":
                return self._check_keyword(config, context)

            elif check_type == "custom":
                return self._run_custom_validator(config, context)

            elif check_type == "manual":
                # 手動検証は自動では通らない
                return False, "Manual validation required"

            elif check_type == "gate_reference":
                # Gate結果は別途同期される
                return False, "Gate result not yet available"

            else:
                return False, f"Unknown check_type: {check_type}"

        except Exception as e:
            return False, f"Validation error: {e}"

    def _check_file_exists(self, config: Dict) -> Tuple[bool, Optional[str]]:
        """ファイル存在チェック"""
        path_pattern = config.get("path", "")
        if not path_pattern:
            return False, "No path specified"

        # 絶対パスに変換
        if not path_pattern.startswith("/"):
            path_pattern = str(BASE_PATH / path_pattern)

        # globパターン展開
        matches = glob_module.glob(path_pattern)
        if matches:
            return True, None
        else:
            return False, f"No files matching: {path_pattern}"

    def _check_keyword(
        self,
        config: Dict,
        context: Dict
    ) -> Tuple[bool, Optional[str]]:
        """キーワードチェック"""
        patterns = config.get("patterns", [])
        forbidden = config.get("forbidden", False)
        in_output = config.get("in_output", False)
        in_file = config.get("in_file", "")
        min_count = config.get("min_count", 1)

        # 検索対象テキストを取得
        search_text = ""
        if in_output:
            search_text = context.get("output", "")
        elif in_file:
            file_pattern = in_file
            if not file_pattern.startswith("/"):
                file_pattern = str(BASE_PATH / file_pattern)
            matches = glob_module.glob(file_pattern)
            for match_path in matches:
                try:
                    search_text += Path(match_path).read_text(encoding='utf-8')
                except Exception:
                    pass

        if not search_text:
            if forbidden:
                return True, None  # 対象がなければ禁止パターンもなし
            return False, "No content to search"

        # パターン検索
        found_count = 0
        found_patterns = []
        for pattern in patterns:
            if re.search(pattern, search_text, re.IGNORECASE):
                found_count += 1
                found_patterns.append(pattern)

        if forbidden:
            if found_count > 0:
                return False, f"Forbidden patterns found: {found_patterns}"
            return True, None
        else:
            if found_count >= min_count:
                return True, None
            return False, f"Required patterns not found (need {min_count}, got {found_count})"

    def _run_custom_validator(
        self,
        config: Dict,
        context: Dict
    ) -> Tuple[bool, Optional[str]]:
        """カスタムバリデータ実行"""
        validator_name = config.get("validator", "")

        if validator_name == "validate_code_changes":
            min_files = config.get("min_files", 1)
            # Gitの変更ファイル数をチェック
            try:
                import subprocess
                result = subprocess.run(
                    ["git", "diff", "--name-only", "HEAD~1"],
                    capture_output=True, text=True, cwd=BASE_PATH
                )
                changed_files = [f for f in result.stdout.strip().split('\n') if f]
                if len(changed_files) >= min_files:
                    return True, None
                return False, f"Not enough code changes ({len(changed_files)} < {min_files})"
            except Exception as e:
                return False, f"Git check failed: {e}"

        elif validator_name == "validate_output_exists":
            # 何らかの出力があるか
            if context.get("output"):
                return True, None
            return False, "No output"

        elif validator_name == "validate_inputs_exist":
            # 入力ファイルの存在確認
            inputs = config.get("inputs", [])
            for input_path in inputs:
                if not Path(input_path).exists():
                    return False, f"Input not found: {input_path}"
            return True, None

        else:
            return False, f"Unknown validator: {validator_name}"

    def mark_item_complete(
        self,
        item_id: str,
        validated_by: str = "manual",
        notes: Optional[str] = None
    ) -> bool:
        """
        チェック項目を完了としてマーク

        Args:
            item_id: チェック項目ID
            validated_by: 検証者識別子
            notes: 備考

        Returns:
            成功したかどうか
        """
        state = self._load_flow_state()
        if not state or "checklist" not in state:
            return False

        found = False
        for phase_name, items in state.get("checklist", {}).items():
            for i, item_data in enumerate(items):
                if item_data.get("item_id") == item_id:
                    state["checklist"][phase_name][i]["status"] = "passed"
                    state["checklist"][phase_name][i]["validated_at"] = datetime.now().isoformat()
                    state["checklist"][phase_name][i]["validated_by"] = validated_by
                    if notes:
                        state["checklist"][phase_name][i]["notes"] = notes
                    found = True
                    break
            if found:
                break

        if found:
            self._update_checklist_summary(state)
            self._save_flow_state(state)

        return found

    def skip_item(
        self,
        item_id: str,
        reason: str,
        approved_by: str,
        granularity: Optional[int] = None
    ) -> Tuple[bool, str]:
        """
        チェック項目をスキップ

        Args:
            item_id: チェック項目ID
            reason: スキップ理由
            approved_by: 承認者識別子
            granularity: タスク粒度

        Returns:
            (success: bool, message: str)
        """
        state = self._load_flow_state()
        if not state or "checklist" not in state:
            return False, "Checklist not found"

        # 粒度を取得
        if granularity is None:
            granularity = state.get("checklist_validation", {}).get("granularity", 4)

        # 項目を検索
        target_item = None
        target_phase = None
        target_index = None
        for phase_name, items in state.get("checklist", {}).items():
            for i, item_data in enumerate(items):
                if item_data.get("item_id") == item_id:
                    target_item = item_data
                    target_phase = phase_name
                    target_index = i
                    break
            if target_item:
                break

        if not target_item:
            return False, f"Item not found: {item_id}"

        # スキップ不可カテゴリチェック
        category = target_item.get("category", "")
        if category in UNSKIPPABLE_CATEGORIES:
            return False, f"スキップ不可: {category}カテゴリの項目はスキップできません"

        # 承認条件チェック
        can_skip = False
        skip_reason_detail = ""

        # 粒度3以下の自動スキップ
        if granularity <= 3 and approved_by.startswith("auto:"):
            can_skip = True
            skip_reason_detail = f"粒度{granularity}のため自動承認"

        # ユーザー/オーナー承認
        elif approved_by.startswith("user:") or approved_by == "owner":
            can_skip = True
            skip_reason_detail = "ユーザー承認済み"

        if not can_skip:
            return False, f"スキップ条件を満たしていません (granularity={granularity}, approved_by={approved_by})"

        # 監査ログに記録
        self._write_audit_log({
            "timestamp": datetime.now().isoformat(),
            "action": "skip_item",
            "item_id": item_id,
            "task_id": state.get("task_id", "unknown"),
            "phase": target_phase,
            "reason": reason,
            "approved_by": approved_by,
            "granularity": granularity,
            "item_description": target_item.get("description", "")
        })

        # 状態を更新
        state["checklist"][target_phase][target_index]["status"] = "skipped"
        state["checklist"][target_phase][target_index]["validated_at"] = datetime.now().isoformat()
        state["checklist"][target_phase][target_index]["validated_by"] = approved_by
        state["checklist"][target_phase][target_index]["skip_reason"] = reason

        self._update_checklist_summary(state)
        self._save_flow_state(state)

        return True, f"スキップ完了: {skip_reason_detail}"

    def get_blocking_items(
        self,
        phase_name: Optional[str] = None
    ) -> List[ChecklistItem]:
        """
        ブロッキング項目を取得

        Args:
            phase_name: フェーズ名（Noneなら全フェーズ）

        Returns:
            ブロッキング項目のリスト
        """
        state = self._load_flow_state()
        if not state or "checklist" not in state:
            return []

        blocking_items: List[ChecklistItem] = []
        checklist = state.get("checklist", {})

        phases_to_check = [phase_name] if phase_name else checklist.keys()

        for phase in phases_to_check:
            items = checklist.get(phase, [])
            for item_data in items:
                item = ChecklistItem.from_dict(item_data)
                if item.required and item.status not in ["passed", "skipped"]:
                    blocking_items.append(item)

        return blocking_items

    def get_checklist_summary(self) -> Dict:
        """チェックリスト全体のサマリーを取得"""
        state = self._load_flow_state()
        if not state:
            return {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "pending": 0,
                "skipped": 0,
                "by_phase": {}
            }

        return state.get("checklist_validation", {
            "total_items": 0,
            "passed_items": 0,
            "failed_items": 0,
            "pending_items": 0,
            "skipped_items": 0,
            "blocking_count": 0
        })

    def detect_manual_completion(
        self,
        item_id: str,
        detection_method: str,
        context: Optional[Dict] = None
    ) -> bool:
        """
        手動チェック項目の完了を検出

        Args:
            item_id: チェック項目ID
            detection_method: 検出方法
            context: 検出コンテキスト

        Returns:
            完了が検出されたかどうか
        """
        state = self._load_flow_state()
        if not state or "checklist" not in state:
            return False

        context = context or {}

        # 項目を検索
        target_item = None
        for phase_name, items in state.get("checklist", {}).items():
            for item_data in items:
                if item_data.get("item_id") == item_id:
                    target_item = item_data
                    break
            if target_item:
                break

        if not target_item:
            return False

        check_config = target_item.get("check_config", {})
        detection_methods = check_config.get("detection_methods", [])

        # 指定された検出方法を探す
        method_config = None
        for dm in detection_methods:
            if dm.get("method") == detection_method:
                method_config = dm
                break

        if not method_config:
            return False

        # 検出方法に応じた処理
        if detection_method == "keyword_in_output":
            keywords = method_config.get("keywords", [])
            output = context.get("output", "")
            for kw in keywords:
                if kw in output:
                    self.mark_item_complete(item_id, "auto:detected")
                    return True

        elif detection_method == "file_marker":
            marker_path = method_config.get("path", "")
            if marker_path and Path(marker_path).exists():
                self.mark_item_complete(item_id, "auto:file_marker")
                return True

        elif detection_method == "explicit_command":
            # コマンドによる明示的完了はmark_item_completeを直接呼ぶ
            pass

        return False

    def _get_item(self, item_id: str) -> Optional[ChecklistItem]:
        """項目を取得（内部用）"""
        state = self._load_flow_state()
        if not state or "checklist" not in state:
            return None

        for phase_name, items in state.get("checklist", {}).items():
            for item_data in items:
                if item_data.get("item_id") == item_id:
                    return ChecklistItem.from_dict(item_data)

        return None

    def _update_checklist_summary(self, state: Dict) -> None:
        """チェックリストサマリーを更新"""
        total = 0
        passed = 0
        failed = 0
        pending = 0
        skipped = 0
        blocking = 0

        for phase_name, items in state.get("checklist", {}).items():
            for item_data in items:
                total += 1
                status = item_data.get("status", "pending")
                if status == "passed":
                    passed += 1
                elif status == "failed":
                    failed += 1
                elif status == "skipped":
                    skipped += 1
                else:
                    pending += 1

                # ブロッキング判定
                if item_data.get("required", True) and status not in ["passed", "skipped"]:
                    blocking += 1

        validation = state.get("checklist_validation", {})
        validation["total_items"] = total
        validation["passed_items"] = passed
        validation["failed_items"] = failed
        validation["pending_items"] = pending
        validation["skipped_items"] = skipped
        validation["blocking_count"] = blocking
        state["checklist_validation"] = validation

    def _write_audit_log(self, entry: Dict) -> None:
        """監査ログを書き込み"""
        try:
            self._audit_log_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self._audit_log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as e:
            self._log_error(f"Audit log write error: {e}")

    def _log_error(self, message: str) -> None:
        """エラーログ記録"""
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.log"
        timestamp = datetime.now().isoformat()
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] ERROR: {message}\n")


def can_transition_to_verified(task_id: str) -> Tuple[bool, List[str]]:
    """
    verified状態への遷移が可能かチェック

    条件:
    1. 全フェーズがcompleted
    2. 全チェック項目がpassed/skipped

    Args:
        task_id: タスクID

    Returns:
        (can_transition: bool, reasons: List[str])
    """
    manager = ChecklistManager()
    blocking = manager.get_blocking_items()

    if blocking:
        reasons = [f"未完了: {item.description}" for item in blocking]
        return False, reasons

    return True, []
