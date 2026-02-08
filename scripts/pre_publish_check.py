#!/usr/bin/env python3
"""
MCP投稿前チェックシステム

v1.0.0（2026-01-17）:
MCP経由のプラットフォーム投稿前に、必須ワークフローの完了を検証する。
全チェックPASSで投稿許可トークンを発行。

問題背景:
- MCPのpost-draftを直接呼ぶと、調査・QA・ワークフローを全てバイパスしてしまう
- CLAUDE.mdにルール書いても守られない（3回連続違反が証拠）
- 仕組みで強制しないと同じ違反が繰り返される

使用方法:
    # チェック実行
    python3 scripts/pre_publish_check.py check vol3

    # 許可トークン発行
    python3 scripts/pre_publish_check.py issue vol3

    # 許可状態確認
    python3 scripts/pre_publish_check.py status vol3
"""

import json
import hashlib
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Tuple

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
DATA_PATH = BASE_PATH / "data"
ARTICLES_PATH = DATA_PATH / "articles" / "platform"
PERMISSIONS_PATH = DATA_PATH / "publish-permissions"
OUTPUTS_PATH = BASE_PATH / "outputs" / "tasks"


class PrePublishChecker:
    """MCP投稿前チェッカー"""

    def __init__(self):
        # 許可ディレクトリ作成
        PERMISSIONS_PATH.mkdir(parents=True, exist_ok=True)

    def check_all(self, article_id: str) -> Tuple[bool, List[str], List[str]]:
        """
        全チェック実行

        Args:
            article_id: 記事ID（例: vol3）

        Returns:
            Tuple[bool, List[str], List[str]]: (全PASS, PASS項目リスト, FAIL項目リスト)
        """
        passed = []
        failed = []

        # 1. 市場調査完了チェック
        if self.check_research_complete(article_id):
            passed.append("市場調査完了")
        else:
            failed.append("市場調査未完了: /flow-research を実行してください")

        # 2. ワークフロー通過チェック
        workflow_result = self.check_workflow_complete(article_id)
        if workflow_result[0]:
            passed.append("ワークフロー通過")
        else:
            failed.append(f"ワークフロー未通過: {workflow_result[1]}")

        # 3. Character Consistency Validator通過チェック
        if self.check_character_consistency(article_id):
            passed.append("キャラクター整合性チェック")
        else:
            failed.append("キャラクター整合性未チェック: character_validator.py を実行してください")

        # 4. Human Voice Checker通過チェック
        if self.check_human_voice(article_id):
            passed.append("Human Voice チェック")
        else:
            failed.append("Human Voice未チェック: /flow-qa を実行してください")

        all_passed = len(failed) == 0
        return all_passed, passed, failed

    def check_research_complete(self, article_id: str) -> bool:
        """
        市場調査完了チェック

        チェック方法:
        - /data/strategy/plans/ に関連プランが存在するか
        - 記事のメタデータにresearch_completedフラグがあるか
        """
        # 方法1: 戦略プランの存在確認
        strategy_path = DATA_PATH / "strategy" / "plans"
        if strategy_path.exists():
            for plan_file in strategy_path.glob("*.md"):
                content = plan_file.read_text()
                if article_id in content:
                    return True

        # 方法2: 記事メタデータの確認
        article_path = ARTICLES_PATH / article_id
        if article_path.exists():
            meta_file = article_path / "meta.json"
            if meta_file.exists():
                meta = json.loads(meta_file.read_text())
                if meta.get("research_completed"):
                    return True

        # 方法3: researchフロー出力の確認
        for output_dir in OUTPUTS_PATH.iterdir():
            if output_dir.is_dir():
                result_file = output_dir / "result.json"
                if result_file.exists():
                    try:
                        result = json.loads(result_file.read_text())
                        if result.get("flow") == "research" and article_id in str(result.get("task", "")):
                            if result.get("success"):
                                return True
                    except (json.JSONDecodeError, IOError):
                        pass

        return False

    def check_workflow_complete(self, article_id: str) -> Tuple[bool, str]:
        """
        ワークフロー通過チェック

        必須フロー: Writer → Copy Editor → Human Voice Checker → Editor → QA
        """
        required_agents = ["copywriter", "human-voice-checker", "qa-lead"]
        found_agents = set()

        # contentフロー出力の確認
        for output_dir in OUTPUTS_PATH.iterdir():
            if output_dir.is_dir():
                result_file = output_dir / "result.json"
                if result_file.exists():
                    try:
                        result = json.loads(result_file.read_text())
                        if result.get("flow") == "content" and article_id in str(result.get("task", "")):
                            if result.get("success"):
                                # 成功したcontentフローはワークフロー通過とみなす
                                return True, ""
                            # エージェント出力を確認
                            agent_outputs = result.get("agent_outputs", {})
                            found_agents.update(agent_outputs.keys())
                    except (json.JSONDecodeError, IOError):
                        pass

        missing = set(required_agents) - found_agents
        if missing:
            return False, f"未通過エージェント: {', '.join(missing)}"
        return True, ""

    def check_character_consistency(self, article_id: str) -> bool:
        """
        Character Consistency Validator通過チェック

        チェック方法:
        - character_validator.py の実行ログを確認
        - 記事のメタデータにcharacter_validated: trueがあるか
        """
        # メタデータ確認
        article_path = ARTICLES_PATH / article_id
        if article_path.exists():
            meta_file = article_path / "meta.json"
            if meta_file.exists():
                meta = json.loads(meta_file.read_text())
                if meta.get("character_validated"):
                    return True

        # フロー出力でcharacter-consistency-validatorを確認
        for output_dir in OUTPUTS_PATH.iterdir():
            if output_dir.is_dir():
                result_file = output_dir / "result.json"
                if result_file.exists():
                    try:
                        result = json.loads(result_file.read_text())
                        if article_id in str(result.get("task", "")):
                            agent_outputs = result.get("agent_outputs", {})
                            if "character-consistency-validator" in agent_outputs:
                                output = agent_outputs["character-consistency-validator"].get("output", "")
                                if "PASS" in output or "合格" in output:
                                    return True
                    except (json.JSONDecodeError, IOError):
                        pass

        return False

    def check_human_voice(self, article_id: str) -> bool:
        """
        Human Voice Checker通過チェック

        チェック方法:
        - qaフローまたはcontentフローでhuman-voice-checkerが通過しているか
        """
        for output_dir in OUTPUTS_PATH.iterdir():
            if output_dir.is_dir():
                result_file = output_dir / "result.json"
                if result_file.exists():
                    try:
                        result = json.loads(result_file.read_text())
                        if article_id in str(result.get("task", "")):
                            agent_outputs = result.get("agent_outputs", {})
                            if "human-voice-checker" in agent_outputs:
                                output = agent_outputs["human-voice-checker"].get("output", "")
                                if "PASS" in output or "合格" in output or "問題なし" in output:
                                    return True
                    except (json.JSONDecodeError, IOError):
                        pass

        return False

    def issue_permission(self, article_id: str, force: bool = False) -> Optional[Dict]:
        """
        投稿許可トークン発行

        Args:
            article_id: 記事ID
            force: チェック失敗でも強制発行（緊急用）

        Returns:
            Optional[Dict]: 許可トークン情報、または None（チェック失敗時）
        """
        all_passed, passed, failed = self.check_all(article_id)

        if not all_passed and not force:
            print(f"[ERROR] チェック失敗: 投稿許可を発行できません")
            for f in failed:
                print(f"  - {f}")
            return None

        # トークン生成
        timestamp = datetime.now().isoformat()
        token_data = f"{article_id}:{timestamp}:publish"
        token = hashlib.sha256(token_data.encode()).hexdigest()[:16]

        permission = {
            "article_id": article_id,
            "token": token,
            "issued_at": timestamp,
            "expires_at": None,  # 無期限
            "passed_checks": passed,
            "skipped_checks": failed if force else [],
            "forced": force,
        }

        # 保存
        permission_file = PERMISSIONS_PATH / f"{article_id}_permission.json"
        permission_file.write_text(json.dumps(permission, ensure_ascii=False, indent=2))

        print(f"[SUCCESS] 投稿許可を発行しました")
        print(f"  記事ID: {article_id}")
        print(f"  トークン: {token}")
        print(f"  発行日時: {timestamp}")

        return permission

    def verify_permission(self, article_id: str) -> Tuple[bool, Optional[Dict]]:
        """
        投稿許可を検証

        Args:
            article_id: 記事ID

        Returns:
            Tuple[bool, Optional[Dict]]: (有効かどうか, 許可情報)
        """
        permission_file = PERMISSIONS_PATH / f"{article_id}_permission.json"

        if not permission_file.exists():
            return False, None

        permission = json.loads(permission_file.read_text())

        # 期限チェック（現在は無期限なので常にTrue）
        if permission.get("expires_at"):
            expires = datetime.fromisoformat(permission["expires_at"])
            if datetime.now() > expires:
                return False, permission

        return True, permission

    def get_status(self, article_id: str) -> Dict:
        """
        記事の投稿許可状態を取得

        Args:
            article_id: 記事ID

        Returns:
            Dict: 状態情報
        """
        all_passed, passed, failed = self.check_all(article_id)
        has_permission, permission = self.verify_permission(article_id)

        return {
            "article_id": article_id,
            "checks": {
                "all_passed": all_passed,
                "passed": passed,
                "failed": failed,
            },
            "permission": {
                "has_permission": has_permission,
                "details": permission,
            },
            "can_publish": all_passed or has_permission,
        }


def main():
    """CLI エントリーポイント"""
    import argparse

    parser = argparse.ArgumentParser(description="MCP投稿前チェックシステム")
    parser.add_argument("command", choices=["check", "issue", "status", "verify"],
                        help="実行コマンド")
    parser.add_argument("article_id", help="記事ID（例: vol3）")
    parser.add_argument("--force", "-f", action="store_true",
                        help="チェック失敗でも強制発行（緊急用）")

    args = parser.parse_args()

    checker = PrePublishChecker()

    if args.command == "check":
        all_passed, passed, failed = checker.check_all(args.article_id)

        print(f"\n=== MCP投稿前チェック: {args.article_id} ===\n")

        if passed:
            print("✅ PASS:")
            for p in passed:
                print(f"  - {p}")

        if failed:
            print("\n❌ FAIL:")
            for f in failed:
                print(f"  - {f}")

        print()
        if all_passed:
            print("🎉 全チェック合格: 投稿許可を発行できます")
            print("  → python3 scripts/pre_publish_check.py issue " + args.article_id)
        else:
            print("⚠️ チェック失敗: 上記の問題を解決してください")

    elif args.command == "issue":
        permission = checker.issue_permission(args.article_id, force=args.force)
        if permission:
            print("\n投稿許可ファイル:")
            print(f"  {PERMISSIONS_PATH / f'{args.article_id}_permission.json'}")

    elif args.command == "status":
        status = checker.get_status(args.article_id)

        print(f"\n=== 投稿許可状態: {args.article_id} ===\n")

        print("チェック状態:")
        if status["checks"]["all_passed"]:
            print("  ✅ 全チェック合格")
        else:
            print("  ❌ チェック失敗")
            for f in status["checks"]["failed"]:
                print(f"    - {f}")

        print("\n許可トークン:")
        if status["permission"]["has_permission"]:
            p = status["permission"]["details"]
            print(f"  ✅ 発行済み")
            print(f"    トークン: {p['token']}")
            print(f"    発行日時: {p['issued_at']}")
            if p.get("forced"):
                print("    ⚠️ 強制発行（チェック省略）")
        else:
            print("  ❌ 未発行")

        print("\n投稿可否:")
        if status["can_publish"]:
            print("  ✅ 投稿可能")
        else:
            print("  ❌ 投稿不可")

    elif args.command == "verify":
        valid, permission = checker.verify_permission(args.article_id)

        if valid:
            print(f"✅ 有効な投稿許可あり")
            print(f"  トークン: {permission['token']}")
        else:
            print(f"❌ 有効な投稿許可なし")


if __name__ == "__main__":
    main()
