"""
ChainCrew v3.21 - 組織実行エンジン

101名の組織から必要なエージェントを選出し、タスクを順次処理する。

主要コンポーネント:
- TaskOrchestrator: タスク受付・フロー制御
- ExecutionLoop: 実行ループ制御
- AgentRunner: エージェント実行
- QAValidator: 独立Claude検証
- CompletionChecker: Python完了条件チェック
- RetryHandler: NG時リトライ・分解
- StatusUpdater: current.md/completed.md自動更新
- OutputFileManager: 中間出力ファイル管理
- FlowRouter: 動的フロー決定
- PMOTaskIntegrator: PMO Task連携
- EventEmitter: 進捗イベント発行（v3.7）
- HumanWorkHandler: 人間作業検出・CopyPilot起動（v3.8）
- DualInstanceExecutor: Producer/Reviewer掛け合いシステム（v3.17）
- ConvergenceChecker: 収束判定ロジック（v3.19）
- TripleInstanceExecutor: 3人レビューシステム（v3.21）

使用方法:
    from chaincrew import TaskOrchestrator

    orchestrator = TaskOrchestrator()
    result = await orchestrator.execute(
        task="記事を作成する",
        flow_name="content"
    )

    # v3.17: 掛け合いモード
    result = await orchestrator.execute(
        task="記事を掛け合いで作成する",
        flow_name="dual-instance"
    )

    # v3.21: 3人レビューモード
    from chaincrew import TripleInstanceExecutor
    executor = TripleInstanceExecutor()
    result = await executor.execute(
        task="記事を作成する",
        context="コンテキスト",
        task_id="task-001",
        flow="content"
    )
"""

__version__ = "3.21.0"

# SDK依存チェック
_SDK_AVAILABLE = False
try:
    import claude_agent_sdk
    _SDK_AVAILABLE = True
except ImportError:
    pass

# SDK非依存モジュール（常にインポート可能）
from .models import (
    TaskConfig,
    TaskResult,
    CompletionCondition,
    CompletionResult,
    QAValidationResult,
    RetryDecision,
    SubTask,
)
from .constants import (
    BASE_PATH,
    FLOWS,
    DISALLOWED_TOOLS,
    DUAL_INSTANCE_CONFIG,
    TRIPLE_INSTANCE_CONFIG,
    FLOWS_WITH_TRIPLE_REVIEW,
    SKIP_TRIPLE_REVIEW_PATTERNS,
)
from .event_emitter import EventEmitter, get_emitter

# SDK依存モジュール（循環インポートを避けるため、AgentRunnerを使用しないモジュールのみ）
# AgentRunnerを使用するモジュール（dual_instance_executor等）は遅延インポートが必要
if _SDK_AVAILABLE:
    from .status_updater import StatusUpdater
    from .output_manager import OutputFileManager
    from .qa_validator import QAValidator
    from .retry_handler import RetryHandler
    from .convergence_checker import ConvergenceChecker, get_convergence_checker, ConvergenceResult
    # 以下のモジュールはAgentRunnerに依存するため、遅延インポートが必要
    # from .pmo_integrator import PMOTaskIntegrator
    # from .human_work_handler import HumanWorkHandler
    # from .dual_instance_executor import DualInstanceExecutor, get_dual_instance_executor
    # from .triple_instance_executor import TripleInstanceExecutor, get_triple_instance_executor
    PMOTaskIntegrator = None  # 遅延インポート
    HumanWorkHandler = None  # 遅延インポート
    DualInstanceExecutor = None  # 遅延インポート
    get_dual_instance_executor = None  # 遅延インポート
    TripleInstanceExecutor = None  # 遅延インポート
    get_triple_instance_executor = None  # 遅延インポート
else:
    # SDKがない場合のスタブ（インポートエラー防止）
    StatusUpdater = None
    OutputFileManager = None
    QAValidator = None
    RetryHandler = None
    PMOTaskIntegrator = None
    HumanWorkHandler = None
    DualInstanceExecutor = None
    get_dual_instance_executor = None
    TripleInstanceExecutor = None
    get_triple_instance_executor = None
    ConvergenceChecker = None
    get_convergence_checker = None
    ConvergenceResult = None

# 後方互換性のため、agents/engineモジュールへのプレースホルダーを設定
# 実際のインポートはchaincrew/__init__.pyで行う
AgentRunner = None
FlowRouter = None
CompletionChecker = None
ExecutionLoop = None
TaskOrchestrator = None


def get_pmo_integrator():
    """PMOTaskIntegratorを遅延インポートして返す"""
    from .pmo_integrator import PMOTaskIntegrator
    return PMOTaskIntegrator


def get_human_work_handler():
    """HumanWorkHandlerを遅延インポートして返す"""
    from .human_work_handler import HumanWorkHandler
    return HumanWorkHandler


def get_dual_instance_executor_class():
    """DualInstanceExecutorを遅延インポートして返す"""
    from .dual_instance_executor import DualInstanceExecutor, get_dual_instance_executor
    return DualInstanceExecutor, get_dual_instance_executor


def get_triple_instance_executor_class():
    """TripleInstanceExecutorを遅延インポートして返す"""
    from .triple_instance_executor import TripleInstanceExecutor, get_triple_instance_executor
    return TripleInstanceExecutor, get_triple_instance_executor


def is_sdk_available() -> bool:
    """claude-agent-sdkが利用可能かどうかを返す"""
    return _SDK_AVAILABLE


def require_sdk(func_name: str = "this function"):
    """SDKが必要な機能を使おうとした時のエラーメッセージを生成"""
    if not _SDK_AVAILABLE:
        raise ImportError(
            f"{func_name} requires claude-agent-sdk. "
            "Install it with: pip install claude-agent-sdk"
        )

__all__ = [
    # SDK状態チェック
    "is_sdk_available",
    "require_sdk",
    # SDK非依存
    "TaskConfig",
    "TaskResult",
    "CompletionCondition",
    "CompletionResult",
    "QAValidationResult",
    "RetryDecision",
    "SubTask",
    "FLOWS",
    "BASE_PATH",
    "DISALLOWED_TOOLS",
    "DUAL_INSTANCE_CONFIG",
    "TRIPLE_INSTANCE_CONFIG",
    "FLOWS_WITH_TRIPLE_REVIEW",
    "SKIP_TRIPLE_REVIEW_PATTERNS",
    "EventEmitter",
    "get_emitter",
    # SDK依存（utils内モジュール）
    "QAValidator",
    "RetryHandler",
    "StatusUpdater",
    "OutputFileManager",
    "PMOTaskIntegrator",
    "HumanWorkHandler",
    "DualInstanceExecutor",
    "get_dual_instance_executor",
    "TripleInstanceExecutor",
    "get_triple_instance_executor",
    "ConvergenceChecker",
    "get_convergence_checker",
    "ConvergenceResult",
]
