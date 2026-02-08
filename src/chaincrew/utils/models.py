"""
ChainCrew v3.3 - データモデル定義
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Callable


@dataclass
class CompletionCondition:
    """完了条件"""
    description: str          # 完了条件の説明
    check_type: str           # "file_exists", "content_contains", "no_table", "word_count", "custom"
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CompletionResult:
    """完了チェック結果"""
    all_passed: bool
    passed_conditions: List[str] = field(default_factory=list)
    failed_conditions: List[str] = field(default_factory=list)


@dataclass
class QAValidationResult:
    """QA検証結果"""
    passed: bool
    feedback: str = ""
    violations: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)


@dataclass
class RetryDecision:
    """リトライ判断結果"""
    action: str  # "retry", "decompose", "fail"
    reason: str
    modified_task: Optional[str] = None


@dataclass
class SubTask:
    """分解されたサブタスク"""
    task: str
    agent: str
    completion_conditions: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    estimated_minutes: int = 10


@dataclass
class TaskConfig:
    """タスク設定"""
    task_id: str                                       # UUID
    task: str                                          # タスク内容
    flow_name: str                                     # フロー名
    completion_conditions: List[CompletionCondition] = field(default_factory=list)
    decomposition_level: int = 2                       # 分解度数 1-5
    max_retries: int = 3                               # 最大リトライ回数
    parent_task_id: Optional[str] = None               # 親タスクID（分解時）


@dataclass
class TaskResult:
    """タスク実行結果"""
    success: bool
    output: str = ""
    agent_outputs: Dict[str, Dict[str, str]] = field(default_factory=dict)
    retry_count: int = 0
    error: Optional[str] = None
    needs_decomposition: bool = False
    qa_feedback: Optional[str] = None
    task_id: str = ""
    duration_seconds: float = 0
    human_work_required: bool = False  # v3.8: 人間作業が必要かどうか


@dataclass
class FlowResult:
    """フロー実行結果（v3.2互換）"""
    success: bool
    output: str
    agent_outputs: Dict[str, str] = field(default_factory=dict)
    qa_feedback: List[str] = field(default_factory=list)
    retry_count: int = 0
    violations_detected: List[str] = field(default_factory=list)
    reminder: str = ""
    duration_seconds: float = 0
    flow_name: str = ""
    task: str = ""


# v3.17: 2インスタンス掛け合いモデル
@dataclass
class DualInstanceRound:
    """掛け合い1ラウンドの結果"""
    round_number: int
    producer_output: str
    reviewer_feedback: str
    is_converged: bool = False
    convergence_reason: str = ""
    duration_seconds: float = 0.0


@dataclass
class DualInstanceConfig:
    """掛け合い設定"""
    producer_agent: str = "copywriter"
    reviewer_agent: str = "qa-lead"
    max_rounds: int = 5
    enable_dual_instance: bool = False  # 掛け合いモード有効化フラグ
