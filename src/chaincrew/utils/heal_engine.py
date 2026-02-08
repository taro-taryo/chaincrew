"""
Heal Engine - 自己修復エンジン

IMPROVE-001対応: テスト失敗時の自動修復パイプラインを統括する。

フロー:
1. テスト失敗を受け取る
2. FailureAnalyzerで原因を診断
3. PatchGeneratorで修復パッチを生成
4. パッチを適用
5. 再テストして検証
6. 成功/失敗/エスカレーションを返す

設計書: /docs/designs/self-healing-mechanism.md
"""

import json
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, Dict, Any, List
from pathlib import Path

from .failure_analyzer import FailureAnalyzer, Diagnosis, TestResult, get_analyzer
from .patch_generator import PatchGenerator, Patch, PatchResult, get_generator
from .constants import HEAL_CONFIG


class HealStatus(Enum):
    """修復ステータス"""
    HEALED = "healed"           # 修復成功
    FAILED = "failed"           # 修復失敗（最大試行回数超過）
    ESCALATED = "escalated"     # エスカレーション（修復不可能）
    SKIPPED = "skipped"         # スキップ（無効化など）


@dataclass
class HealConfig:
    """自己修復設定"""
    enabled: bool = True
    max_attempts: int = 3
    timeout_seconds: int = 300
    auto_commit: bool = False
    require_confirmation: bool = True  # 高リスクパッチは確認を要求
    escalation_threshold: int = 2      # この回数失敗でエスカレーション

    @classmethod
    def from_constants(cls) -> "HealConfig":
        """constants.pyの設定から生成"""
        return cls(
            enabled=HEAL_CONFIG.get("enabled", True),
            max_attempts=HEAL_CONFIG.get("max_attempts", 3),
            timeout_seconds=HEAL_CONFIG.get("timeout_seconds", 300),
            auto_commit=HEAL_CONFIG.get("auto_commit", False),
            require_confirmation=HEAL_CONFIG.get("require_confirmation", True),
            escalation_threshold=HEAL_CONFIG.get("escalation_threshold", 2),
        )


@dataclass
class HealContext:
    """修復コンテキスト"""
    task: str = ""
    flow: str = ""
    output: str = ""
    test_command: str = "pytest"
    test_files: List[str] = field(default_factory=list)


@dataclass
class HealResult:
    """修復結果"""
    status: HealStatus
    attempts: int = 0
    patches_applied: List[Patch] = field(default_factory=list)
    diagnosis: Optional[Diagnosis] = None
    message: str = ""
    error: Optional[str] = None
    healed_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return {
            "status": self.status.value,
            "attempts": self.attempts,
            "patches_applied": [p.to_dict() for p in self.patches_applied],
            "diagnosis": self.diagnosis.to_dict() if self.diagnosis else None,
            "message": self.message,
            "error": self.error,
            "healed_at": self.healed_at,
        }


class HealEngine:
    """
    自己修復エンジン

    テスト失敗からの自動修復パイプラインを統括する。
    """

    def __init__(
        self,
        config: HealConfig = None,
        base_path: Path = None
    ):
        self.config = config or HealConfig()
        self.base_path = base_path or Path.cwd()
        self.analyzer = FailureAnalyzer()
        self.generator = PatchGenerator(base_path=self.base_path)
        self.history: List[HealResult] = []

    def heal(
        self,
        test_result: TestResult,
        context: HealContext = None
    ) -> HealResult:
        """
        テスト失敗からの自動修復を試行

        Args:
            test_result: 失敗したテスト結果
            context: 修復に必要なコンテキスト

        Returns:
            HealResult: 修復結果
        """
        context = context or HealContext()

        # 機能が無効の場合
        if not self.config.enabled:
            return HealResult(
                status=HealStatus.SKIPPED,
                message="自己修復機能が無効です"
            )

        # テストが成功している場合
        if test_result.passed:
            return HealResult(
                status=HealStatus.SKIPPED,
                message="テストは既に成功しています"
            )

        all_applied_patches = []
        last_diagnosis = None

        for attempt in range(self.config.max_attempts):
            # 1. 失敗原因を診断
            diagnosis = self.analyzer.analyze(test_result)
            last_diagnosis = diagnosis

            # 2. 修復不可能な場合はエスカレーション
            if not diagnosis.is_healable:
                result = HealResult(
                    status=HealStatus.ESCALATED,
                    attempts=attempt + 1,
                    patches_applied=all_applied_patches,
                    diagnosis=diagnosis,
                    message=f"修復不可能: {diagnosis.reason}",
                )
                self._record_result(result)
                return result

            # 3. 修復パッチを生成
            patches = self.generator.generate(diagnosis)

            if not patches:
                result = HealResult(
                    status=HealStatus.ESCALATED,
                    attempts=attempt + 1,
                    patches_applied=all_applied_patches,
                    diagnosis=diagnosis,
                    message="修復パッチを生成できませんでした",
                )
                self._record_result(result)
                return result

            # 4. パッチを適用（確認不要のものから）
            applied_in_attempt = []
            for patch in patches:
                # 確認が必要なパッチはスキップ（または確認後に適用）
                if patch.requires_confirmation and self.config.require_confirmation:
                    continue

                patch_result = self.generator.apply(patch)
                if patch_result.success:
                    applied_in_attempt.append(patch)
                    all_applied_patches.append(patch)

            if not applied_in_attempt:
                # 適用できるパッチがない場合
                # 確認が必要なパッチがあれば、それを1つ適用してみる
                confirmable = [p for p in patches if p.requires_confirmation]
                if confirmable:
                    patch_result = self.generator.apply(confirmable[0])
                    if patch_result.success:
                        applied_in_attempt.append(confirmable[0])
                        all_applied_patches.append(confirmable[0])

            if not applied_in_attempt:
                # パッチを何も適用できなかった
                continue

            # 5. 再テスト
            new_result = self._run_tests(context)

            if new_result.passed:
                result = HealResult(
                    status=HealStatus.HEALED,
                    attempts=attempt + 1,
                    patches_applied=all_applied_patches,
                    diagnosis=diagnosis,
                    message=f"{len(all_applied_patches)}個のパッチで修復成功",
                )
                self._record_result(result)
                return result

            # 失敗したら次の試行へ
            test_result = new_result

            # エスカレーション閾値チェック
            if attempt + 1 >= self.config.escalation_threshold:
                result = HealResult(
                    status=HealStatus.ESCALATED,
                    attempts=attempt + 1,
                    patches_applied=all_applied_patches,
                    diagnosis=last_diagnosis,
                    message=f"エスカレーション閾値（{self.config.escalation_threshold}回）に達しました",
                )
                self._record_result(result)
                return result

        # 最大試行回数に達した
        result = HealResult(
            status=HealStatus.FAILED,
            attempts=self.config.max_attempts,
            patches_applied=all_applied_patches,
            diagnosis=last_diagnosis,
            message=f"最大試行回数（{self.config.max_attempts}回）に達しました",
        )
        self._record_result(result)
        return result

    def _run_tests(self, context: HealContext) -> TestResult:
        """
        テストを実行

        Args:
            context: 修復コンテキスト

        Returns:
            TestResult: テスト実行結果
        """
        test_command = context.test_command
        test_files = context.test_files

        if test_files:
            cmd = f"{test_command} {' '.join(test_files)}"
        else:
            cmd = test_command

        try:
            result = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=self.config.timeout_seconds,
                cwd=str(self.base_path)
            )

            return TestResult(
                passed=(result.returncode == 0),
                output=result.stdout,
                error=result.stderr,
                test_files=test_files,
            )

        except subprocess.TimeoutExpired:
            return TestResult(
                passed=False,
                output="",
                error="テスト実行がタイムアウトしました",
                test_files=test_files,
            )
        except Exception as e:
            return TestResult(
                passed=False,
                output="",
                error=str(e),
                test_files=test_files,
            )

    def _record_result(self, result: HealResult) -> None:
        """修復結果を記録"""
        self.history.append(result)

    def get_history(self) -> List[HealResult]:
        """修復履歴を取得"""
        return self.history.copy()

    def get_stats(self) -> Dict[str, Any]:
        """統計情報を取得"""
        if not self.history:
            return {
                "total": 0,
                "healed": 0,
                "failed": 0,
                "escalated": 0,
                "skipped": 0,
                "success_rate": 0.0,
            }

        total = len(self.history)
        healed = len([r for r in self.history if r.status == HealStatus.HEALED])
        failed = len([r for r in self.history if r.status == HealStatus.FAILED])
        escalated = len([r for r in self.history if r.status == HealStatus.ESCALATED])
        skipped = len([r for r in self.history if r.status == HealStatus.SKIPPED])

        # 成功率はスキップを除いて計算
        attempts = total - skipped
        success_rate = (healed / attempts * 100) if attempts > 0 else 0.0

        return {
            "total": total,
            "healed": healed,
            "failed": failed,
            "escalated": escalated,
            "skipped": skipped,
            "success_rate": round(success_rate, 1),
        }

    def save_report(self, report_path: Path = None) -> Path:
        """
        修復レポートを保存

        Args:
            report_path: 保存先パス（省略時は自動生成）

        Returns:
            保存したファイルパス
        """
        if report_path is None:
            report_dir = self.base_path / "logs" / "heal_reports"
            report_dir.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            report_path = report_dir / f"heal_report_{timestamp}.json"

        report_data = {
            "generated_at": datetime.now().isoformat(),
            "stats": self.get_stats(),
            "history": [r.to_dict() for r in self.history],
        }

        report_path.write_text(
            json.dumps(report_data, ensure_ascii=False, indent=2)
        )

        return report_path


def get_heal_engine(
    config: HealConfig = None,
    base_path: Path = None,
    use_constants: bool = True
) -> HealEngine:
    """
    HealEngineインスタンスを取得

    Args:
        config: 設定（省略時はconstants.pyから読み込み）
        base_path: ベースパス
        use_constants: constants.pyの設定を使用するか

    Returns:
        HealEngineインスタンス
    """
    if config is None and use_constants:
        config = HealConfig.from_constants()
    return HealEngine(config=config, base_path=base_path)
