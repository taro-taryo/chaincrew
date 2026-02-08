#!/usr/bin/env python3
"""
Flow Orchestrator - フロー強制誘導システム

Claude Codeフック経由で呼び出され、フローの状態管理と強制誘導を行う。

【設計原則】
- フック内からTask（サブエージェント）は呼び出せない
- Flow Managerの判断はファイルベースの非同期方式
- 強制誘導 = コンテキスト注入 + ツールブロック（exit_code=2）

【トリガーポイント】
- --trigger=prompt_check: UserPromptSubmit時、コンテキスト注入・ツールブロック判定
- --trigger=task_result_check: PostToolUse(Task)後、結果を状態ファイルに記録
- --trigger=task_update: PostToolUse(TaskUpdate)後、失敗検出・状態更新
- --trigger=decision_parse: Flow Manager判断結果の解析・状態更新

仕様書: docs/specs/SPEC-002-mandatory-flow.md
"""

import argparse
import fcntl
import json
import os
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict, fields
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
import uuid

# フェールセーフモジュール
HOOK_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOK_SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False

# BUG-005: チェックリストマネージャー
CHECKLIST_MANAGER_AVAILABLE = False
try:
    from checklist_manager import ChecklistManager
    CHECKLIST_MANAGER_AVAILABLE = True
except ImportError:
    pass

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
STATE_DIR = BASE_PATH / "data" / "state"
ALLOCATIONS_DIR = BASE_PATH / "config" / "allocations"
LOG_DIR = BASE_PATH / "logs" / "flow_orchestrator"
USER_TEST_DIR = BASE_PATH / "tmp" / "user-tests"
PHASE_REQUIREMENTS_FILE = BASE_PATH / "config" / "phase_requirements.yaml"

# 状態ファイルパス
PENDING_FLOW_FILE = STATE_DIR / "pending_flow.json"
FLOW_MANAGER_REQUEST_FILE = STATE_DIR / "flow_manager_request.json"
FLOW_MANAGER_RESPONSE_FILE = STATE_DIR / "flow_manager_response.json"
LOCK_FILE = STATE_DIR / ".flow_orchestrator.lock"

# IMPROVE-013: 自動継続カウンター（無限ループ防止）
AUTO_CONTINUE_COUNTER_FILE = STATE_DIR / "auto_continue_counter.json"


@contextmanager
def file_lock(lock_file: Path, timeout: float = 5.0):
    """ファイルロックのコンテキストマネージャ

    競合状態を防止するため、状態ファイル操作時に使用。

    Args:
        lock_file: ロックファイルのパス
        timeout: ロック取得のタイムアウト（秒）
    """
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = None
    try:
        lock_fd = open(lock_file, 'w')
        fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError:
        # ロック取得失敗時はリトライ
        import time
        start = time.time()
        while time.time() - start < timeout:
            try:
                if lock_fd:
                    fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    yield
                    return
            except BlockingIOError:
                time.sleep(0.1)
        raise TimeoutError(f"ファイルロック取得タイムアウト: {lock_file}")
    finally:
        if lock_fd:
            try:
                fcntl.flock(lock_fd.fileno(), fcntl.LOCK_UN)
                lock_fd.close()
            except Exception:
                pass


class PhaseStatus(Enum):
    """フェーズの状態"""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class OnFailureAction(Enum):
    """失敗時のアクション"""
    RETRY = "retry"
    ROLLBACK = "rollback"
    ESCALATE = "escalate"


@dataclass
class Phase:
    """フェーズ定義"""
    name: str
    agent_role: str
    status: str = "pending"  # PhaseStatus.value
    max_retries: int = 2
    current_retry: int = 0
    on_failure: str = "retry"  # OnFailureAction.value
    depends_on: List[str] = field(default_factory=list)
    outputs: List[str] = field(default_factory=list)
    gate: Optional[str] = None
    rollback_to: Optional[str] = None
    timeout_minutes: int = 60
    required_outputs: List[str] = field(default_factory=list)
    quality_criteria: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "Phase":
        return cls(**data)


@dataclass
class FlowState:
    """フロー状態"""
    flow_id: str
    task_id: str
    allocation_file: str
    current_phase: str
    phases: Dict[str, Dict]  # Phase.to_dict()の辞書
    created_at: str
    updated_at: str
    history: List[Dict] = field(default_factory=list)
    awaiting_decision: bool = False
    next_phase_ready: bool = False
    next_phase: Optional[str] = None
    decision_context: Optional[Dict] = None
    checklist: Optional[Dict] = None
    checklist_validation: Optional[Dict] = None

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "FlowState":
        import inspect
        valid_fields = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


# Gate定義ファイルパス
GATE_MAPPING_FILE = BASE_PATH / "config" / "mappings" / "task-gate-mapping.yaml"


# =========================================
# IMPROVE-013: ユーザーテスト関連関数
# =========================================

def load_phase_requirements() -> Dict:
    """phase_requirements.yamlを読み込み"""
    if not PHASE_REQUIREMENTS_FILE.exists():
        return {}
    try:
        import yaml
        with open(PHASE_REQUIREMENTS_FILE, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except ImportError:
        # YAML not available, return empty
        return {}
    except Exception:
        return {}


def check_user_test_requirement(
    task_type: str,
    granularity: int,
    skip_flags: Optional[List[str]] = None
) -> Tuple[bool, str]:
    """
    ユーザーテストの必須判定

    Args:
        task_type: タスク種別（feature, bugfix, refactor, etc.）
        granularity: タスク粒度（1-5）
        skip_flags: スキップフラグのリスト

    Returns:
        (required: bool, reason: str)
    """
    requirements = load_phase_requirements()
    user_test_req = requirements.get("user_test_requirements", {})

    # 有効フラグチェック
    if not user_test_req.get("enabled", True):
        return False, "user_test_requirements.enabled = false"

    # スキップ条件チェック
    skip_conditions = user_test_req.get("skip_conditions", {})
    if skip_flags:
        for flag in skip_flags:
            if skip_conditions.get(flag, False):
                return False, f"skip_condition: {flag}"

    # タスク種別チェック
    required_task_types = user_test_req.get("required_task_types", [])
    if task_type not in required_task_types:
        return False, f"task_type '{task_type}' not in required_task_types"

    # 粒度閾値チェック
    thresholds = user_test_req.get("granularity_thresholds", {})
    default_threshold = user_test_req.get("default_granularity_threshold", 4)
    threshold = thresholds.get(task_type, default_threshold)

    if granularity < threshold:
        return False, f"granularity {granularity} < threshold {threshold} for {task_type}"

    return True, f"required: task_type={task_type}, granularity={granularity} >= {threshold}"


def generate_user_test_input(
    task_id: str,
    task_type: str,
    task_title: str,
    implementation_summary: Optional[str] = None,
    test_results_summary: Optional[str] = None
) -> Tuple[bool, str]:
    """
    ユーザーテスト入力ファイルを自動生成

    Args:
        task_id: タスクID
        task_type: タスク種別
        task_title: タスクタイトル
        implementation_summary: 実装サマリー（オプション）
        test_results_summary: テスト結果サマリー（オプション）

    Returns:
        (success: bool, file_path: str)
    """
    requirements = load_phase_requirements()
    generation_config = requirements.get("test_input_generation", {})

    # 出力ディレクトリ作成
    output_dir = BASE_PATH / generation_config.get("output_directory", "tmp/user-tests")
    output_dir.mkdir(parents=True, exist_ok=True)

    # ファイル名生成
    filename_pattern = generation_config.get("filename_pattern", "{task_id}-test-input.txt")
    filename = filename_pattern.format(task_id=task_id)
    file_path = output_dir / filename

    # テンプレート取得
    templates = generation_config.get("templates", {})
    template = templates.get(task_type, templates.get("default", {}))
    sections = template.get("sections", [])

    # テスト入力内容生成
    content_lines = [
        f"# ユーザーテスト入力: {task_id}",
        f"# タスク: {task_title}",
        f"# 種別: {task_type}",
        f"# 生成日時: {datetime.now().isoformat()}",
        "",
        "---",
        ""
    ]

    for section in sections:
        content_lines.append(f"## {section.get('name', 'Section')}")
        content_lines.append(f"<!-- {section.get('description', '')} -->")
        content_lines.append("")
        content_lines.append("[ ] TODO: テスト内容を記入")
        content_lines.append("")

    # 実装サマリーがあれば追加
    if implementation_summary:
        content_lines.append("---")
        content_lines.append("")
        content_lines.append("## 実装サマリー（参考）")
        content_lines.append(implementation_summary)
        content_lines.append("")

    # テスト結果サマリーがあれば追加
    if test_results_summary:
        content_lines.append("---")
        content_lines.append("")
        content_lines.append("## 自動テスト結果（参考）")
        content_lines.append(test_results_summary)
        content_lines.append("")

    # ファイル書き込み
    try:
        file_path.write_text("\n".join(content_lines), encoding="utf-8")

        # README生成（設定で有効な場合）
        if generation_config.get("generate_readme", True):
            readme_pattern = generation_config.get("readme_pattern", "{task_id}-README.md")
            readme_filename = readme_pattern.format(task_id=task_id)
            readme_path = output_dir / readme_filename
            readme_content = f"""# ユーザーテスト: {task_id}

## 概要
- タスク: {task_title}
- 種別: {task_type}
- テスト入力: {filename}

## 使い方
1. `{filename}` を開く
2. 各セクションのTODOを完了
3. テスト結果を `logs/user-tests/{task_id}-user-test-results.json` に出力

## 完了条件
- 全てのテストシナリオが実行済み
- 重大な問題が報告されていない
- ユーザー受け入れ基準を満たしている
"""
            readme_path.write_text(readme_content, encoding="utf-8")

        return True, str(file_path)
    except Exception as e:
        return False, f"Error generating test input: {e}"


def output_auto_continue_directive(
    phase_name: str,
    condition_met: bool,
    next_action: Optional[str] = None
) -> str:
    """
    自動継続指示を出力

    Args:
        phase_name: 現在のフェーズ名
        condition_met: 自動継続条件を満たしているか
        next_action: 次のアクション（指定しない場合は自動判定）

    Returns:
        出力テキスト
    """
    requirements = load_phase_requirements()
    auto_continue_config = requirements.get("auto_continue", {})

    if not auto_continue_config.get("enabled", True):
        return ""

    tags = auto_continue_config.get("tags", {})
    directive_tag = tags.get("directive", "[DIRECTIVE]")
    auto_execute_tag = tags.get("auto_execute", "[AUTO-EXECUTE]")

    # 無限ループ防止チェック
    loop_prevention = auto_continue_config.get("loop_prevention", {})
    max_continues = loop_prevention.get("max_auto_continues", 3)

    counter = _get_auto_continue_counter(phase_name)
    if counter >= max_continues:
        return f"""
[LOOP-PREVENTION] 自動継続回数上限到達 ({counter}/{max_continues})
[ESCALATION REQUIRED] 人間の判断が必要です。
"""

    if not condition_met:
        return ""

    # カウンターをインクリメント
    _increment_auto_continue_counter(phase_name)

    output_lines = [
        "",
        f"{directive_tag} フェーズ '{phase_name}' 完了",
    ]

    if next_action:
        output_lines.append(f"{auto_execute_tag} 次のアクション: {next_action}")
    else:
        output_lines.append(f"{auto_execute_tag} 次フェーズへ自動継続")

    return "\n".join(output_lines)


def _get_auto_continue_counter(phase_name: str) -> int:
    """自動継続カウンターを取得"""
    if not AUTO_CONTINUE_COUNTER_FILE.exists():
        return 0
    try:
        data = json.loads(AUTO_CONTINUE_COUNTER_FILE.read_text(encoding="utf-8"))
        counters = data.get("counters", {})
        phase_data = counters.get(phase_name, {})

        # リセット間隔チェック
        requirements = load_phase_requirements()
        loop_prevention = requirements.get("auto_continue", {}).get("loop_prevention", {})
        reset_interval = loop_prevention.get("reset_interval_minutes", 30)

        last_updated = phase_data.get("last_updated")
        if last_updated:
            from datetime import datetime as dt
            last_dt = dt.fromisoformat(last_updated)
            elapsed_minutes = (dt.now() - last_dt).total_seconds() / 60
            if elapsed_minutes > reset_interval:
                return 0

        return phase_data.get("count", 0)
    except Exception:
        return 0


def _increment_auto_continue_counter(phase_name: str) -> None:
    """自動継続カウンターをインクリメント"""
    AUTO_CONTINUE_COUNTER_FILE.parent.mkdir(parents=True, exist_ok=True)

    try:
        if AUTO_CONTINUE_COUNTER_FILE.exists():
            data = json.loads(AUTO_CONTINUE_COUNTER_FILE.read_text(encoding="utf-8"))
        else:
            data = {"counters": {}}

        counters = data.get("counters", {})
        phase_data = counters.get(phase_name, {"count": 0})
        phase_data["count"] = phase_data.get("count", 0) + 1
        phase_data["last_updated"] = datetime.now().isoformat()
        counters[phase_name] = phase_data
        data["counters"] = counters

        AUTO_CONTINUE_COUNTER_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
    except Exception:
        pass


def reset_auto_continue_counter(phase_name: Optional[str] = None) -> None:
    """自動継続カウンターをリセット"""
    if not AUTO_CONTINUE_COUNTER_FILE.exists():
        return

    try:
        data = json.loads(AUTO_CONTINUE_COUNTER_FILE.read_text(encoding="utf-8"))
        counters = data.get("counters", {})

        if phase_name:
            if phase_name in counters:
                del counters[phase_name]
        else:
            counters = {}

        data["counters"] = counters
        AUTO_CONTINUE_COUNTER_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
    except Exception:
        pass


class GateChecker:
    """Gate要件チェッカー"""

    def __init__(self):
        self.gate_definitions = self._load_gate_definitions()

    def _load_gate_definitions(self) -> Dict:
        """Gate定義ファイルを読み込み"""
        if not GATE_MAPPING_FILE.exists():
            return {}
        try:
            import yaml
            with open(GATE_MAPPING_FILE, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
            return data.get('gate_definitions', {})
        except Exception:
            return {}

    def check_gate(self, phase: Dict, outputs: List[str]) -> Tuple[bool, List[str]]:
        """
        フェーズのGate要件をチェック

        Args:
            phase: フェーズ定義
            outputs: フェーズの出力ファイルリスト

        Returns:
            (passed: bool, missing_requirements: List[str])
        """
        gate_id = phase.get('gate')
        if not gate_id:
            return True, []  # Gateが設定されていなければパス

        gate_key = f"gate_{gate_id}"
        gate_def = self.gate_definitions.get(gate_key, {})
        if not gate_def:
            return True, []  # Gate定義が見つからなければパス

        missing = []
        required_outputs = gate_def.get('required_outputs', [])

        # 必須出力のチェック
        for req in required_outputs:
            # 出力リストに含まれているか、またはファイルとして存在するか
            found = False
            for output in outputs:
                if req in output.lower() or Path(output).exists():
                    found = True
                    break
            if not found:
                missing.append(f"required_output: {req}")

        # Critic必須チェック
        if gate_def.get('critic_required', False):
            # design-criticによるレビューが必要
            # 出力にreview_reportが含まれているかチェック
            has_critic_review = any('critic' in o.lower() or 'review' in o.lower() for o in outputs)
            if not has_critic_review:
                missing.append("critic_review_required")

        return len(missing) == 0, missing


class FlowOrchestrator:
    """フロー実行を強制誘導するオーケストレータ"""

    def __init__(self, state_file: Path = PENDING_FLOW_FILE):
        self.state_file = state_file
        self.state: Optional[FlowState] = None
        self.gate_checker = GateChecker()

    def load_state(self) -> Optional[FlowState]:
        """状態ファイルからフロー状態を読み込み（ファイルロック付き）"""
        if not self.state_file.exists():
            return None
        try:
            with file_lock(LOCK_FILE):
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                self.state = FlowState.from_dict(data)
                return self.state
        except TimeoutError as e:
            self._log_error(f"状態ファイル読み込みロックタイムアウト: {e}")
            return None
        except Exception as e:
            self._log_error(f"状態ファイル読み込みエラー: {e}")
            return None

    def save_state(self) -> bool:
        """状態をファイルに永続化（ファイルロック付き）"""
        if not self.state:
            return False
        try:
            with file_lock(LOCK_FILE):
                STATE_DIR.mkdir(parents=True, exist_ok=True)
                self.state.updated_at = datetime.now().isoformat()
                self.state_file.write_text(
                    json.dumps(self.state.to_dict(), indent=2, ensure_ascii=False),
                    encoding="utf-8"
                )
                return True
        except TimeoutError as e:
            self._log_error(f"状態ファイル保存ロックタイムアウト: {e}")
            return False
        except Exception as e:
            self._log_error(f"状態ファイル保存エラー: {e}")
            return False

    def start_flow(
        self,
        task_id: str,
        allocation_file: str,
        initial_context: Dict
    ) -> Optional[FlowState]:
        """
        新規フローを開始する

        Args:
            task_id: タスクID (例: TASK-20260205-001)
            allocation_file: アロケーションYAMLファイル名
            initial_context: 初期コンテキスト

        Returns:
            作成されたFlowState、失敗時はNone
        """
        # Allocation YAML読み込み
        allocation = self._load_allocation(allocation_file)
        if not allocation:
            self._log_error(f"Allocation読み込み失敗: {allocation_file}")
            return None

        # フェーズ構築
        phases = {}
        for phase_def in allocation.get("phases", []):
            phase = Phase(
                name=phase_def["name"],
                agent_role=phase_def["agent_role"],
                status=PhaseStatus.PENDING.value,
                max_retries=phase_def.get("max_retries", 2),
                on_failure=phase_def.get("on_failure", "retry"),
                depends_on=phase_def.get("depends_on", []),
                gate=phase_def.get("gate"),
                rollback_to=phase_def.get("rollback_to"),
                timeout_minutes=phase_def.get("timeout_minutes", 60),
                required_outputs=phase_def.get("required_outputs", []),
                quality_criteria=phase_def.get("quality_criteria", []),
            )
            phases[phase.name] = phase.to_dict()

        # 最初のフェーズを取得
        first_phase = allocation["phases"][0]["name"] if allocation.get("phases") else None
        if not first_phase:
            self._log_error("フェーズが定義されていません")
            return None

        # FlowState作成
        now = datetime.now().isoformat()
        flow_id = f"FLOW-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

        self.state = FlowState(
            flow_id=flow_id,
            task_id=task_id,
            allocation_file=allocation_file,
            current_phase=first_phase,
            phases=phases,
            created_at=now,
            updated_at=now,
            history=[{
                "timestamp": now,
                "event": "flow_started",
                "phase": first_phase,
                "context": initial_context
            }],
            next_phase_ready=True,
            next_phase=first_phase
        )

        # 最初のフェーズを in_progress に
        self.state.phases[first_phase]["status"] = PhaseStatus.IN_PROGRESS.value

        self.save_state()

        # BUG-005: チェックリスト自動生成
        if CHECKLIST_MANAGER_AVAILABLE:
            try:
                task_type = allocation.get("task_type", "feature")
                granularity = initial_context.get("granularity", 4)
                phase_names = [p["name"] for p in allocation.get("phases", [])]

                checklist_manager = ChecklistManager(state_file=self.state_file)
                checklist = checklist_manager.generate_checklist(
                    task_id=task_id,
                    task_type=task_type,
                    phases=phase_names,
                    granularity=granularity
                )

                # チェックリスト生成結果をログ
                total_items = sum(len(items) for items in checklist.values())
                self._log_info(f"[CHECKLIST:GENERATED] task_id={task_id}, total_items={total_items}")
                print(f"[CHECKLIST:GENERATED] {total_items} items created for {len(checklist)} phases")

            except Exception as e:
                self._log_error(f"[CHECKLIST:ERROR] Checklist generation failed: {e}")
                # フェールセーフ: チェックリスト生成失敗でもフローは続行

        return self.state

    def check_pending_action(self) -> Optional[str]:
        """
        次に必要なアクションを判定し、コンテキスト注入用テキストを返す

        Returns:
            コンテキスト注入テキスト（アクション不要の場合はNone）
        """
        if not self.state:
            self.load_state()
        if not self.state:
            return None

        # 1. Flow Manager判断待ちの場合
        if self.state.awaiting_decision:
            return self._build_flow_manager_prompt()

        # 2. 次フェーズ実行が必要な場合
        if self.state.next_phase_ready and self.state.next_phase:
            phase = self.state.phases.get(self.state.next_phase)
            if phase:
                return self._build_next_phase_prompt(phase)

        # 3. 通常処理（アクション不要）
        return None

    def _build_flow_manager_prompt(self) -> str:
        """Flow Manager判断プロンプトを構築"""
        context = self.state.decision_context or {}
        current = self.state.current_phase
        phase_data = self.state.phases.get(current, {})

        return f"""
[FLOW ORCHESTRATOR - Flow Manager判断要求]

あなたは今、Flow Managerとして判断を行う必要があります。

## 現在のフロー状態
- フローID: {self.state.flow_id}
- タスクID: {self.state.task_id}
- 現在フェーズ: {current}
- フェーズ状態: {phase_data.get('status', 'unknown')}

## 判断要求
- 判断タイプ: {context.get('decision_type', 'phase_complete')}
- コンテキスト: {json.dumps(context.get('details', {}), ensure_ascii=False, indent=2)}

## 回答フォーマット（JSON）
```json
{{
  "decision": "continue" | "retry" | "rollback" | "escalate",
  "phase_evaluated": "{current}",
  "quality_score": 0.0-1.0,
  "reasons": ["理由1", "理由2"],
  "concerns": ["懸念1"],
  "rollback_target": null,
  "escalation_reason": null
}}
```

上記のJSON形式で判断を出力してください。
"""

    def _build_next_phase_prompt(self, phase: Dict) -> str:
        """次フェーズ実行プロンプトを構築"""
        phase_name = phase.get("name", "unknown")
        agent_role = phase.get("agent_role", "unknown")
        depends = phase.get("depends_on", [])
        outputs = phase.get("required_outputs", [])

        deps_status = []
        for dep in depends:
            dep_phase = self.state.phases.get(dep, {})
            deps_status.append(f"  - {dep}: {dep_phase.get('status', 'unknown')}")
        deps_text = "\n".join(deps_status) if deps_status else "  なし"

        outputs_text = "\n".join([f"  - {o}" for o in outputs]) if outputs else "  指定なし"

        return f"""
[FLOW ORCHESTRATOR - 強制誘導]

現在のフロー: {self.state.flow_id}
タスクID: {self.state.task_id}

## 次に実行すべきフェーズ
- フェーズ名: {phase_name}
- 担当エージェント: {agent_role}
- タイムアウト: {phase.get('timeout_minutes', 60)}分

## 依存フェーズ状態
{deps_text}

## 必須出力物
{outputs_text}

## 【必須アクション】
/flow-next {phase_name} を実行してください。
他のツール使用は許可されていません。

---
"""

    def should_block_tool(self, user_prompt: str) -> Tuple[bool, Optional[str]]:
        """
        ツール使用をブロックすべきか判定

        Args:
            user_prompt: ユーザープロンプト

        Returns:
            Tuple[ブロックすべきか, ブロックメッセージ]
        """
        if not self.state:
            self.load_state()
        if not self.state:
            return False, None

        # next_phase_readyの場合、/flow-next以外をブロック
        if self.state.next_phase_ready and self.state.next_phase:
            # /flow-next パターン検出
            if not re.search(r'/flow-next\s+\w+', user_prompt):
                # ただしFlow Manager判断中は除外
                if not self.state.awaiting_decision:
                    phase_name = self.state.next_phase
                    return True, f"[BLOCKED] /flow-next {phase_name} を実行してください"

        return False, None

    def record_task_result(self, task_id: str, result: Dict) -> None:
        """
        Task完了結果を状態ファイルに記録

        Args:
            task_id: タスクID
            result: Task結果（tool_result）
        """
        if not self.state:
            self.load_state()
        if not self.state:
            return

        now = datetime.now().isoformat()
        current = self.state.current_phase

        # 結果の成功/失敗を判定
        success = result.get("success", True)
        output = result.get("output", "")

        # 履歴に記録
        self.state.history.append({
            "timestamp": now,
            "event": "task_result_recorded",
            "phase": current,
            "success": success,
            "output_length": len(output)
        })

        # 成功の場合、フェーズ完了候補としてマーク
        if success:
            self.state.phases[current]["status"] = PhaseStatus.COMPLETED.value
            self.state.phases[current]["outputs"].append(f"task_output_{now}")

            # Flow Manager判断を要求
            self.request_flow_manager_decision(
                decision_type="phase_complete",
                context={
                    "phase": current,
                    "output_summary": output[:500] if output else "No output",
                    "success": success
                }
            )
        else:
            # 失敗の場合
            self._handle_phase_failure(current, {
                "reason": "Task execution failed",
                "output": output[:500] if output else "No output"
            })

        self.save_state()

    def request_flow_manager_decision(
        self,
        decision_type: str,
        context: Dict
    ) -> Dict:
        """
        Flow Managerへの判断依頼（ファイルベース非同期方式）

        Args:
            decision_type: "phase_complete" | "failure_handling" | "escalation"
            context: 判断に必要なコンテキスト

        Returns:
            {"status": "pending", "request_file": str}
        """
        STATE_DIR.mkdir(parents=True, exist_ok=True)

        now = datetime.now().isoformat()
        request_data = {
            "decision_type": decision_type,
            "context": context,
            "flow_id": self.state.flow_id if self.state else None,
            "current_phase": self.state.current_phase if self.state else None,
            "requested_at": now,
            "status": "pending"
        }
        FLOW_MANAGER_REQUEST_FILE.write_text(
            json.dumps(request_data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        # フロー状態を更新
        if self.state:
            self.state.awaiting_decision = True
            self.state.next_phase_ready = False
            self.state.decision_context = {
                "decision_type": decision_type,
                "details": context
            }
            self.state.history.append({
                "timestamp": now,
                "event": "flow_manager_decision_requested",
                "decision_type": decision_type
            })
            self.save_state()

        return {
            "status": "pending",
            "request_file": str(FLOW_MANAGER_REQUEST_FILE),
            "next_action": "UserPromptSubmitでFlow Managerロール注入"
        }

    def handle_flow_manager_response(self, response: Dict) -> None:
        """
        Flow Managerの判断結果を処理

        Args:
            response: Flow Managerの判断結果JSON
        """
        if not self.state:
            self.load_state()
        if not self.state:
            return

        decision = response.get("decision", "continue")
        now = datetime.now().isoformat()

        # 履歴に記録
        self.state.history.append({
            "timestamp": now,
            "event": "flow_manager_decision_received",
            "decision": decision,
            "quality_score": response.get("quality_score"),
            "reasons": response.get("reasons", [])
        })

        # 判断結果に基づいて処理
        if decision == "continue":
            # 次フェーズへ進む
            next_phase = self._get_next_phase()
            if next_phase:
                self.state.next_phase = next_phase
                self.state.next_phase_ready = True
                self.state.phases[next_phase]["status"] = PhaseStatus.IN_PROGRESS.value
            else:
                # 全フェーズ完了
                self.state.history.append({
                    "timestamp": now,
                    "event": "flow_completed"
                })

        elif decision == "retry":
            current = self.state.current_phase
            phase = self.state.phases.get(current, {})
            if phase.get("current_retry", 0) < phase.get("max_retries", 2):
                phase["current_retry"] = phase.get("current_retry", 0) + 1
                phase["status"] = PhaseStatus.IN_PROGRESS.value
                self.state.next_phase = current
                self.state.next_phase_ready = True
            else:
                # リトライ上限到達
                self._escalate("Max retries exceeded")

        elif decision == "rollback":
            target = response.get("rollback_target") or self._get_rollback_target()
            if target:
                self.rollback_to_phase(target)
            else:
                self._escalate("No valid rollback target")

        elif decision == "escalate":
            reason = response.get("escalation_reason", "Flow Manager escalation")
            self._escalate(reason)

        # 判断待ち状態を解除
        self.state.awaiting_decision = False
        self.state.decision_context = None

        # 判断要求ファイルを削除
        if FLOW_MANAGER_REQUEST_FILE.exists():
            FLOW_MANAGER_REQUEST_FILE.unlink()

        self.save_state()

    def advance_phase(self, skip_gate_check: bool = False) -> Optional[Dict]:
        """
        次フェーズへ進む

        Args:
            skip_gate_check: Gateチェックをスキップするか（緊急時のみ）

        Returns:
            新しい現在フェーズ（進行不可の場合はNone）
        """
        if not self.state:
            self.load_state()
        if not self.state:
            return None

        next_phase = self._get_next_phase()
        if not next_phase:
            return None

        now = datetime.now().isoformat()
        current = self.state.current_phase
        current_phase_data = self.state.phases.get(current, {})

        # BUG-005: チェックリスト検証
        if CHECKLIST_MANAGER_AVAILABLE and not skip_gate_check:
            try:
                checklist_manager = ChecklistManager(state_file=self.state_file)
                checklist_passed, blocking_items = checklist_manager.validate_checklist(
                    phase_name=current,
                    context={"output": "", "files": current_phase_data.get('outputs', [])}
                )

                if not checklist_passed:
                    # チェックリスト検証失敗
                    self.state.history.append({
                        "timestamp": now,
                        "event": "checklist_validation_failed",
                        "phase": current,
                        "blocking_count": len(blocking_items)
                    })
                    self.save_state()
                    print(f"[CHECKLIST:BLOCKED] フェーズ '{current}' のチェックリスト未完了")
                    for item in blocking_items[:5]:  # 最大5件表示
                        print(f"  - [{item.category}] {item.description}")
                    if len(blocking_items) > 5:
                        print(f"  ... 他 {len(blocking_items) - 5} 件")
                    print("[CHECKLIST:BLOCKED] 上記の項目を完了してから /flow-next を実行してください")
                    return None
                else:
                    print(f"[CHECKLIST:PASSED] フェーズ '{current}' のチェックリスト検証完了")

            except Exception as e:
                self._log_error(f"[CHECKLIST:ERROR] Checklist validation failed: {e}")
                # フェールセーフ: 検証エラー時はブロック（安全側に倒す）
                print(f"[CHECKLIST:ERROR] チェックリスト検証でエラー発生: {e}")
                print("[CHECKLIST:ERROR] 安全のためフェーズ進行をブロックします")
                return None

        # Gateチェック（skip_gate_checkがFalseの場合のみ）
        if not skip_gate_check:
            outputs = current_phase_data.get('outputs', [])
            gate_passed, missing = self.gate_checker.check_gate(current_phase_data, outputs)
            if not gate_passed:
                # Gateチェック失敗
                self.state.history.append({
                    "timestamp": now,
                    "event": "gate_check_failed",
                    "phase": current,
                    "gate": current_phase_data.get('gate'),
                    "missing_requirements": missing
                })
                self.save_state()
                print(f"[GATE-CHECK-FAILED] フェーズ '{current}' のGate要件が未達成")
                for m in missing:
                    print(f"  - {m}")
                print("[GATE-CHECK-FAILED] Gate要件を満たしてから /flow-next を実行してください")
                return None

        # 現在フェーズを完了に
        self.state.phases[current]["status"] = PhaseStatus.COMPLETED.value

        # 次フェーズを開始
        self.state.current_phase = next_phase
        self.state.phases[next_phase]["status"] = PhaseStatus.IN_PROGRESS.value
        self.state.next_phase = None
        self.state.next_phase_ready = False

        self.state.history.append({
            "timestamp": now,
            "event": "phase_advanced",
            "from_phase": current,
            "to_phase": next_phase,
            "gate_check": "passed" if not skip_gate_check else "skipped"
        })

        # BUG-012: user_test フェーズ開始時にテスト入力を自動生成
        if next_phase == "user_test":
            allocation = self._load_allocation(self.state.allocation_file or "default")
            task_title = allocation.get("task_title", self.state.task_id) if allocation else self.state.task_id
            success, result = self.prepare_user_test_phase(task_title)
            if success:
                self._log_info(f"BUG-012: User test input generated: {result}")
                print(f"[USER_TEST_INPUT] テスト入力ファイル生成: {result}")
            else:
                self._log_error(f"BUG-012: User test preparation failed: {result}")

        self.save_state()
        return self.state.phases[next_phase]

    def rollback_to_phase(self, phase_name: str) -> Optional[Dict]:
        """
        指定フェーズまで差戻し

        Args:
            phase_name: 戻り先フェーズ名

        Returns:
            新しい現在フェーズ
        """
        if not self.state:
            self.load_state()
        if not self.state:
            return None

        if phase_name not in self.state.phases:
            self._log_error(f"無効なフェーズ名: {phase_name}")
            return None

        now = datetime.now().isoformat()

        # 現在フェーズ以降をリセット
        phase_order = list(self.state.phases.keys())
        target_idx = phase_order.index(phase_name)
        current_idx = phase_order.index(self.state.current_phase)

        for i in range(target_idx, len(phase_order)):
            phase = self.state.phases[phase_order[i]]
            if i >= target_idx:
                phase["status"] = PhaseStatus.ROLLED_BACK.value if i > target_idx else PhaseStatus.PENDING.value
                phase["current_retry"] = 0
                phase["outputs"] = []

        # 戻り先フェーズを開始
        self.state.current_phase = phase_name
        self.state.phases[phase_name]["status"] = PhaseStatus.IN_PROGRESS.value
        self.state.next_phase = phase_name
        self.state.next_phase_ready = True

        self.state.history.append({
            "timestamp": now,
            "event": "rollback",
            "from_phase": phase_order[current_idx],
            "to_phase": phase_name
        })

        self.save_state()
        return self.state.phases[phase_name]

    def _get_next_phase(self) -> Optional[str]:
        """
        次のフェーズ名を取得

        BUG-012: conditional フェーズ（user_test等）の判定を追加
        """
        if not self.state:
            return None

        phase_order = list(self.state.phases.keys())
        try:
            current_idx = phase_order.index(self.state.current_phase)

            # BUG-012: conditional フェーズをスキップしながら次フェーズを探す
            while current_idx + 1 < len(phase_order):
                next_phase_name = phase_order[current_idx + 1]
                next_phase = self.state.phases.get(next_phase_name, {})

                # conditional フェーズの判定
                conditional = next_phase.get("conditional", {})
                if conditional.get("enabled", False):
                    requirement_check = conditional.get("requirement_check")

                    if requirement_check == "check_user_test_requirement":
                        # タスク情報を取得して判定
                        allocation = self._load_allocation(
                            self.state.allocation_file or "default"
                        )
                        task_type = allocation.get("task_type", "feature") if allocation else "feature"
                        granularity = self._get_task_granularity()

                        # 要件判定
                        required, reason = self.should_include_user_test(
                            task_type=task_type,
                            granularity=granularity
                        )

                        self._log_info(f"BUG-012: user_test requirement check: {required} ({reason})")

                        if not required:
                            # スキップして次のフェーズを探す
                            current_idx += 1
                            continue

                return next_phase_name

        except ValueError:
            pass
        return None

    def _get_task_granularity(self) -> int:
        """
        BUG-012: 現在のタスクの粒度を取得

        Returns:
            タスク粒度（1-5）、取得失敗時はデフォルト4
        """
        # 1. state の history から取得を試行
        if self.state and self.state.history:
            for entry in self.state.history:
                context = entry.get("context", {})
                if "granularity" in context:
                    return context["granularity"]

        # 2. pending_assign から取得を試行
        pending_file = BASE_PATH / "data" / "state" / "pending_assign.json"
        if pending_file.exists():
            try:
                data = json.loads(pending_file.read_text(encoding="utf-8"))
                if "granularity" in data:
                    return data["granularity"]
            except Exception:
                pass

        # 3. デフォルト値（安全側：user_testを実行する方向）
        return 4

    def _get_rollback_target(self) -> Optional[str]:
        """差戻し先を取得"""
        if not self.state:
            return None

        current = self.state.current_phase
        phase = self.state.phases.get(current, {})

        # rollback_toが指定されていればそれを使用
        if phase.get("rollback_to"):
            return phase["rollback_to"]

        # なければ1つ前のフェーズ
        phase_order = list(self.state.phases.keys())
        try:
            current_idx = phase_order.index(current)
            if current_idx > 0:
                return phase_order[current_idx - 1]
        except ValueError:
            pass
        return None

    def _handle_phase_failure(self, phase_name: str, failure_info: Dict) -> None:
        """フェーズ失敗を処理"""
        if not self.state:
            return

        phase = self.state.phases.get(phase_name, {})
        on_failure = phase.get("on_failure", "retry")

        now = datetime.now().isoformat()
        self.state.history.append({
            "timestamp": now,
            "event": "phase_failed",
            "phase": phase_name,
            "failure_info": failure_info,
            "on_failure_action": on_failure
        })

        # on_failureアクションに基づいて処理
        if on_failure == "retry":
            if phase.get("current_retry", 0) < phase.get("max_retries", 2):
                phase["current_retry"] = phase.get("current_retry", 0) + 1
                phase["status"] = PhaseStatus.IN_PROGRESS.value
                self.state.next_phase = phase_name
                self.state.next_phase_ready = True
            else:
                # リトライ上限 → Flow Manager判断依頼
                self.request_flow_manager_decision(
                    decision_type="failure_handling",
                    context={
                        "phase": phase_name,
                        "failure_info": failure_info,
                        "retries_exhausted": True
                    }
                )

        elif on_failure == "rollback":
            target = self._get_rollback_target()
            if target:
                self.rollback_to_phase(target)
            else:
                self._escalate("No valid rollback target after failure")

        elif on_failure == "escalate":
            self._escalate(f"Phase {phase_name} failed: {failure_info.get('reason', 'unknown')}")

        self.save_state()

    def _escalate(self, reason: str) -> None:
        """人間へのエスカレーション"""
        if not self.state:
            return

        now = datetime.now().isoformat()
        self.state.history.append({
            "timestamp": now,
            "event": "escalation",
            "reason": reason
        })

        # エスカレーション出力
        print(f"""
==========================================
[ESCALATION REQUIRED]
==========================================

Flow: {self.state.flow_id}
Task: {self.state.task_id}
Phase: {self.state.current_phase}
Issue: {reason}

Required action:
  1. Review the flow state at {self.state_file}
  2. Decide: fix and retry, or cancel
  3. Resume with: /flow-resume {self.state.flow_id} [--fix|--cancel]

The flow is PAUSED until human decision.
==========================================
""")

        self.save_state()

    def _load_allocation(self, allocation_file: str) -> Optional[Dict]:
        """Allocation YAMLを読み込み"""
        try:
            # BUG-019: 組み込みフロー用のショートカット
            if allocation_file == "micro":
                return self._get_micro_allocation()
            if allocation_file == "light":
                return self._get_light_allocation()

            # yaml がない場合は json として試行
            yaml_path = ALLOCATIONS_DIR / allocation_file
            if not yaml_path.exists():
                yaml_path = ALLOCATIONS_DIR / f"{allocation_file}.yaml"
            if not yaml_path.exists():
                yaml_path = ALLOCATIONS_DIR / f"{allocation_file}.json"

            if yaml_path.exists():
                content = yaml_path.read_text(encoding="utf-8")
                # YAML or JSON
                try:
                    import yaml as yaml_module
                    return yaml_module.safe_load(content)
                except ImportError:
                    # yaml not available, try json
                    return json.loads(content)

            # デフォルトのallocation（フォールバック）
            return self._get_default_allocation()

        except Exception as e:
            self._log_error(f"Allocation読み込みエラー: {e}")
            return self._get_default_allocation()

    def _get_default_allocation(self) -> Dict:
        """デフォルトのAllocation定義を返す"""
        return {
            "version": "1.0.0",
            "flow_id": "default",
            "task_type": "feature",
            "min_granularity": 4,
            "team": {
                "required_roles": [
                    "requirements-analyst",  # 要件定義ヒアリング専門家
                    "researcher",
                    "software-architect",
                    "component-developer",
                    "code-reviewer",
                    "naming-reviewer",  # IMPROVE-016: 命名・メッセージレビュー
                    "test-engineer",
                    "qa-engineer"  # IMPROVE-013: ユーザーテスト用
                ],
                "critic_required": True
            },
            "phases": [
                # 要件定義フェーズ（最初に実行）
                {
                    "name": "requirements",
                    "agent_role": "requirements-analyst",
                    "depends_on": [],
                    "max_retries": 2,
                    "on_failure": "escalate",
                    "timeout_minutes": 30,
                    "description": "ユーザーへの要件定義ヒアリング（設計・実装レベルの質問は禁止）"
                },
                {
                    "name": "research",
                    "agent_role": "researcher",
                    "depends_on": ["requirements"],
                    "max_retries": 2,
                    "on_failure": "retry",
                    "timeout_minutes": 30
                },
                {
                    "name": "design",
                    "agent_role": "software-architect",
                    "depends_on": ["research"],
                    "max_retries": 2,
                    "on_failure": "rollback",
                    "rollback_to": "research",
                    "timeout_minutes": 45
                },
                {
                    "name": "implementation",
                    "agent_role": "component-developer",
                    "depends_on": ["design"],
                    "max_retries": 3,
                    "on_failure": "rollback",
                    "rollback_to": "design",
                    "timeout_minutes": 120
                },
                {
                    "name": "review",
                    "agent_role": "code-reviewer",
                    "depends_on": ["implementation"],
                    "max_retries": 1,
                    "on_failure": "rollback",
                    "rollback_to": "implementation",
                    "timeout_minutes": 60
                },
                # IMPROVE-016: 命名・メッセージレビューフェーズ
                {
                    "name": "naming_review",
                    "agent_role": "naming-reviewer",
                    "depends_on": ["review"],
                    "max_retries": 1,
                    "on_failure": "rollback",
                    "rollback_to": "implementation",
                    "timeout_minutes": 30
                },
                {
                    "name": "test",
                    "agent_role": "test-engineer",
                    "depends_on": ["naming_review"],
                    "max_retries": 2,
                    "on_failure": "escalate",
                    "timeout_minutes": 90
                },
                # IMPROVE-013: user_testフェーズ（粒度4-5は必須）
                {
                    "name": "user_test",
                    "agent_role": "qa-engineer",
                    "depends_on": ["test"],
                    "max_retries": 1,
                    "on_failure": "escalate",
                    "timeout_minutes": 60
                }
            ]
        }

    # =========================================
    # BUG-019: 粒度別フロー選択
    # =========================================

    def select_flow_by_granularity(self, granularity: int, task_type: str = "feature") -> str:
        """
        粒度に基づいてフローテンプレートを選択

        BUG-019: 全タスクにフロー強制
        - 粒度1-2: Micro Flow（1ステップ）
        - 粒度3:   Light Flow（2ステップ）
        - 粒度4-5: Full Flow（6+ステップ）

        Args:
            granularity: タスク粒度（1-5）
            task_type: タスク種別

        Returns:
            allocation_file: 使用するAllocationファイル名
        """
        if granularity <= 2:
            self._log_info(f"BUG-019: Selecting Micro Flow for granularity {granularity}")
            return "micro"
        elif granularity == 3:
            self._log_info(f"BUG-019: Selecting Light Flow for granularity {granularity}")
            return "light"
        else:
            self._log_info(f"BUG-019: Selecting Full Flow for granularity {granularity}")
            return "default"

    def _get_micro_allocation(self) -> Dict:
        """
        Micro Flow (粒度1-2) のAllocation定義

        BUG-019: 単純タスク用の1ステップフロー
        - 実行と自己確認を同一エージェントが担当
        - QAに完了を通知し、抜き打ちレビュー可能
        - verified状態をスキップ可能（BUG-016例外）
        """
        return {
            "version": "1.0.0",
            "flow_id": "micro",
            "task_type": "simple",
            "min_granularity": 1,
            "max_granularity": 2,
            "skip_verified_state": True,  # BUG-016例外: verified状態スキップ
            "team": {
                "required_roles": ["component-developer"],
                "critic_required": False
            },
            "phases": [
                {
                    "name": "execute_and_verify",
                    "agent_role": "component-developer",
                    "depends_on": [],
                    "max_retries": 1,
                    "on_failure": "escalate",
                    "timeout_minutes": 15,
                    "completion_requires": {
                        "self_check": True,
                        "qa_notification": True
                    }
                },
                # IMPROVE-013: user_testフェーズ（粒度1-2はオプション）
                {
                    "name": "user_test",
                    "agent_role": "qa-engineer",
                    "depends_on": ["execute_and_verify"],
                    "max_retries": 1,
                    "on_failure": "escalate",
                    "timeout_minutes": 30,
                    "conditional": {
                        "enabled": True,
                        "requirement_check": "check_user_test_requirement"
                    }
                }
            ]
        }

    def _get_light_allocation(self) -> Dict:
        """
        Light Flow (粒度3) のAllocation定義

        BUG-019: 中程度タスク用の2ステップフロー
        - 実行とレビューの2フェーズ
        - Code Reviewer不在時はMicro Flowにフォールバック
        """
        return {
            "version": "1.0.0",
            "flow_id": "light",
            "task_type": "moderate",
            "min_granularity": 3,
            "max_granularity": 3,
            "on_role_unavailable": "fallback_to_micro",  # フォールバック設定
            "team": {
                "required_roles": ["component-developer", "code-reviewer", "qa-engineer"],
                "critic_required": False
            },
            "phases": [
                {
                    "name": "execute",
                    "agent_role": "component-developer",
                    "depends_on": [],
                    "max_retries": 2,
                    "on_failure": "retry",
                    "timeout_minutes": 30
                },
                {
                    "name": "verify",
                    "agent_role": "code-reviewer",
                    "depends_on": ["execute"],
                    "max_retries": 1,
                    "on_failure": "escalate",
                    "timeout_minutes": 15
                },
                # IMPROVE-013: user_testフェーズ（粒度3は必須）
                {
                    "name": "user_test",
                    "agent_role": "qa-engineer",
                    "depends_on": ["verify"],
                    "max_retries": 1,
                    "on_failure": "escalate",
                    "timeout_minutes": 60
                }
            ]
        }

    # =========================================
    # IMPROVE-013: ユーザーテスト関連メソッド
    # =========================================

    def should_include_user_test(
        self,
        task_type: str,
        granularity: int,
        skip_flags: Optional[List[str]] = None
    ) -> Tuple[bool, str]:
        """
        user_testフェーズを含めるべきか判定

        Args:
            task_type: タスク種別
            granularity: タスク粒度（1-5）
            skip_flags: スキップフラグのリスト

        Returns:
            (should_include: bool, reason: str)
        """
        return check_user_test_requirement(task_type, granularity, skip_flags)

    def prepare_user_test_phase(self, task_title: str = "") -> Tuple[bool, str]:
        """
        user_testフェーズの準備（テスト入力ファイル生成）

        Args:
            task_title: タスクタイトル

        Returns:
            (success: bool, file_path_or_error: str)
        """
        if not self.state:
            return False, "No active flow state"

        task_id = self.state.task_id
        # task_typeはアロケーションから取得
        allocation = self._load_allocation(self.state.allocation_file)
        task_type = allocation.get("task_type", "feature") if allocation else "feature"

        # 実装サマリーとテスト結果サマリーを取得（履歴から）
        impl_summary = None
        test_summary = None
        for entry in reversed(self.state.history):
            if entry.get("phase") == "implementation" and entry.get("event") == "task_result_recorded":
                impl_summary = entry.get("output_summary", "")
            if entry.get("phase") == "test" and entry.get("event") == "task_result_recorded":
                test_summary = entry.get("output_summary", "")

        return generate_user_test_input(
            task_id=task_id,
            task_type=task_type,
            task_title=task_title,
            implementation_summary=impl_summary,
            test_results_summary=test_summary
        )

    def handle_user_test_completion(
        self,
        passed: bool,
        issues: Optional[List[str]] = None
    ) -> str:
        """
        user_testフェーズ完了を処理

        Args:
            passed: テストがパスしたか
            issues: 発見された問題のリスト

        Returns:
            出力テキスト
        """
        if not self.state:
            return "[ERROR] No active flow state"

        requirements = load_phase_requirements()
        auto_continue_config = requirements.get("auto_continue", {})
        tags = auto_continue_config.get("tags", {})

        now = datetime.now().isoformat()

        if passed:
            # テストパス
            self.state.history.append({
                "timestamp": now,
                "event": "user_test_passed",
                "phase": "user_test"
            })

            # 自動継続条件チェック
            conditions_met = True
            if issues and any("CRITICAL" in i or "BLOCKER" in i for i in issues):
                conditions_met = False

            self.save_state()

            output = f"""
{tags.get('user_test_passed', '[USER-TEST-PASSED]')} ユーザーテスト完了
"""
            if conditions_met:
                output += output_auto_continue_directive(
                    phase_name="user_test",
                    condition_met=True,
                    next_action="フロー完了"
                )

            return output
        else:
            # テスト失敗
            self.state.history.append({
                "timestamp": now,
                "event": "user_test_failed",
                "phase": "user_test",
                "issues": issues or []
            })
            self.save_state()

            issues_text = "\n".join([f"  - {i}" for i in (issues or [])])
            return f"""
{tags.get('user_test_failed', '[USER-TEST-FAILED]')} ユーザーテストで問題発見

発見された問題:
{issues_text}

[ESCALATION REQUIRED] 人間の判断が必要です。
"""

    def _log_error(self, message: str) -> None:
        """エラーログ記録"""
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.log"
        timestamp = datetime.now().isoformat()
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] ERROR: {message}\n")

    def _log_info(self, message: str) -> None:
        """情報ログ記録"""
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.log"
        timestamp = datetime.now().isoformat()
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] INFO: {message}\n")


# =========================================
# フックエントリーポイント
# =========================================

def handle_prompt_check() -> int:
    """
    UserPromptSubmitフックハンドラ

    - フロー状態確認
    - コンテキスト注入
    - ツールブロック判定

    Returns:
        exit_code (0=continue, 2=block)
    """
    orchestrator = FlowOrchestrator()
    orchestrator.load_state()

    if not orchestrator.state:
        # フローなし、通常処理
        return 0

    # ユーザープロンプトを取得（stdinから）
    try:
        hook_input = json.loads(sys.stdin.read())
        user_prompt = hook_input.get("prompt", "")
    except Exception:
        user_prompt = ""

    # ツールブロック判定
    # BUG-009修正: UserPromptSubmitでexit_code=2を使用するとプロンプトが消去される
    # 代わりに警告を出力し、exit_code=0で継続（誘導アプローチ）
    should_block, block_message = orchestrator.should_block_tool(user_prompt)
    if should_block:
        print(f"""
[FLOW-WARNING] フロー違反の可能性を検出しました

{block_message}

現在のフロー状態に従って操作を進めてください。
""")
        # exit_code=0で継続（誘導のみ、ブロックしない）

    # コンテキスト注入
    context_text = orchestrator.check_pending_action()
    if context_text:
        print(context_text)

    # フロー状態サマリ出力
    state = orchestrator.state
    current = state.current_phase
    phase_data = state.phases.get(current, {})

    print(f"""
[FLOW] フローID: {state.flow_id}
[FLOW] タスクID: {state.task_id}
[FLOW] 現在フェーズ: {current} ({phase_data.get('status', 'unknown')})
""")

    return 0


def handle_task_result_check() -> int:
    """
    PostToolUse(Task)フックハンドラ

    - Task結果を状態ファイルに記録
    - Flow Manager判断要求ファイル作成

    Returns:
        exit_code (0=continue)
    """
    orchestrator = FlowOrchestrator()
    orchestrator.load_state()

    if not orchestrator.state:
        return 0

    # Task結果を取得（stdinから）
    try:
        hook_input = json.loads(sys.stdin.read())
        tool_result = hook_input.get("tool_result", {})
        task_id = orchestrator.state.task_id
    except Exception as e:
        orchestrator._log_error(f"Task結果パースエラー: {e}")
        return 0

    # 結果を記録
    orchestrator.record_task_result(task_id, tool_result)

    # フェーズ完了メッセージ
    current = orchestrator.state.current_phase
    print(f"""
[FLOW] フェーズ "{current}" タスク完了
[FLOW] Flow Manager判断待ち
[FLOW-CONTEXT] 次のプロンプトでFlow Managerとして判断してください
""")

    return 0


def handle_task_update() -> int:
    """
    PostToolUse(TaskUpdate)フックハンドラ

    - 失敗検出
    - 状態更新

    Returns:
        exit_code (0=continue)
    """
    orchestrator = FlowOrchestrator()
    orchestrator.load_state()

    if not orchestrator.state:
        return 0

    # TaskUpdate内容を取得（stdinから）
    try:
        hook_input = json.loads(sys.stdin.read())
        tool_input = hook_input.get("tool_input", {})
        status = tool_input.get("status", "")
    except Exception:
        return 0

    # 失敗検出
    if status == "failed":
        current = orchestrator.state.current_phase
        orchestrator._handle_phase_failure(current, {
            "reason": "TaskUpdate marked as failed",
            "tool_input": tool_input
        })
        print(f"""
[FLOW] フェーズ "{current}" 失敗検出
[FLOW] on_failureアクション実行中...
""")

    return 0


def handle_decision_parse() -> int:
    """
    Flow Manager判断結果解析ハンドラ

    - AIの応答からJSON判断を抽出
    - 状態ファイルに反映

    Returns:
        exit_code (0=continue)
    """
    orchestrator = FlowOrchestrator()
    orchestrator.load_state()

    if not orchestrator.state:
        return 0

    # AIの応答を取得（stdinまたは引数から）
    try:
        hook_input = json.loads(sys.stdin.read())
        ai_response = hook_input.get("response", "")
    except Exception:
        ai_response = ""

    if not ai_response:
        return 0

    # JSON形式の判断を抽出
    decision = extract_flow_manager_decision(ai_response)
    if decision:
        orchestrator.handle_flow_manager_response(decision)

        print(f"""
[FLOW] Flow Manager判断受理: {decision.get('decision', 'unknown')}
[FLOW] 品質スコア: {decision.get('quality_score', 'N/A')}
""")

        if decision.get("decision") == "continue":
            next_phase = orchestrator.state.next_phase
            if next_phase:
                print(f"[FLOW] 次フェーズ: {next_phase}")
                print(f"[FLOW-CONTEXT] 次は /flow-next {next_phase} を実行してください")

    return 0


def extract_flow_manager_decision(response: str) -> Optional[Dict]:
    """AIの応答からFlow Manager判断JSONを抽出"""
    # JSONブロックを検索
    json_match = re.search(r'```json\s*([\s\S]*?)\s*```', response)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # 直接JSONを検索
    json_match = re.search(r'\{[^{}]*"decision"[^{}]*\}', response, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(0))
        except json.JSONDecodeError:
            pass

    return None


def main():
    """メインエントリーポイント"""
    parser = argparse.ArgumentParser(description="Flow Orchestrator")
    parser.add_argument(
        "--trigger",
        choices=["prompt_check", "task_result_check", "task_update", "decision_parse"],
        required=True,
        help="トリガータイプ"
    )
    parser.add_argument(
        "--start-flow",
        action="store_true",
        help="新規フローを開始"
    )
    parser.add_argument(
        "--task-id",
        help="タスクID（--start-flow時に使用）"
    )
    parser.add_argument(
        "--allocation",
        default="default",
        help="Allocation YAML（--start-flow時に使用）"
    )

    args = parser.parse_args()

    # 新規フロー開始
    if args.start_flow:
        if not args.task_id:
            print("[ERROR] --task-id is required for --start-flow")
            return 1

        orchestrator = FlowOrchestrator()
        state = orchestrator.start_flow(
            task_id=args.task_id,
            allocation_file=args.allocation,
            initial_context={"started_via": "cli"}
        )

        if state:
            print(f"""
[FLOW STARTED] {state.flow_id}
  Task: {state.task_id}
  Allocation: {state.allocation_file}

  Phases:
""")
            for i, (name, phase) in enumerate(state.phases.items(), 1):
                status_mark = "[→]" if phase["status"] == "in_progress" else "[ ]"
                print(f"    {i}. {status_mark} {name} ({phase['agent_role']})")

            print(f"""
[PHASE 1: {state.current_phase}]
  Agent: {state.phases[state.current_phase]['agent_role']}
  Timeout: {state.phases[state.current_phase].get('timeout_minutes', 60)} minutes

[NEXT ACTION]
  Execute /flow-next {state.current_phase}
""")
            return 0
        else:
            print("[ERROR] Failed to start flow")
            return 1

    # トリガー別処理
    if args.trigger == "prompt_check":
        return handle_prompt_check()
    elif args.trigger == "task_result_check":
        return handle_task_result_check()
    elif args.trigger == "task_update":
        return handle_task_update()
    elif args.trigger == "decision_parse":
        return handle_decision_parse()

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        if FAILSAFE_AVAILABLE:
            log_hook_error("flow_orchestrator", e)
        print(f"[FLOW-ERROR] {e}", file=sys.stderr)
        sys.exit(0)  # フェールオープン
