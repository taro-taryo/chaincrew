"""
context_injector.py - 動的コンテキスト注入

セッション開始時に状況を判定し、適切なテンプレートを読み込む。
また、記事の状態サマリを生成してセッションコンテキストに注入する。

Intent判定（優先順）:
1. suspended: task_stack.jsonに中断タスクあり → 最優先再開
2. gate_review: current.mdにGate待ちあり → Gate審査
3. queue_execution: current.mdに進行中あり → 継続実行
4. new_task: それ以外 → 新規タスク選択

Version: 1.2.0
Created: 2026-01-15
Updated: 2026-01-16 - MCP統計チェック機能追加
"""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# 統計の古さ判定基準（日数）
STATS_STALENESS_DAYS = 7

import sys
# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# パス定義
BASE_PATH = get_project_root()
TEMPLATES_PATH = BASE_PATH / "context" / "templates"
TASK_STACK_FILE = BASE_PATH / "data" / "tasks" / "task_stack.json"
CURRENT_MD = BASE_PATH / "status" / "current.md"
QUEUE_MD = BASE_PATH / "status" / "queue.md"
LOG_FILE = BASE_PATH / "logs" / "session.log"
ARTICLES_DIR = BASE_PATH / "data" / "articles" / "platform"
REMOTE_STATE_DIR = BASE_PATH / "data" / "remote-state" / "platform"


class ContextInjector:
    """動的コンテキスト注入"""

    def __init__(self, base_path: Optional[Path] = None):
        self.base_path = Path(base_path) if base_path else BASE_PATH
        self.templates_path = self.base_path / "context" / "templates"
        self.task_stack_file = self.base_path / "data" / "tasks" / "task_stack.json"
        self.current_md = self.base_path / "status" / "current.md"
        self.queue_md = self.base_path / "status" / "queue.md"
        self.log_file = self.base_path / "logs" / "session.log"
        self.articles_dir = self.base_path / "data" / "articles" / "platform"
        self.remote_state_dir = self.base_path / "data" / "remote-state" / "platform"
        self._ensure_log_dir()

    def _ensure_log_dir(self):
        """ログディレクトリを確保"""
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def _log(self, message: str):
        """ログ出力"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[ContextInjector {timestamp}] {message}\n"
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(log_entry)
        except Exception:
            pass  # ログ失敗は無視

    def _has_suspended_task(self) -> bool:
        """task_stack.jsonに中断タスクがあるか"""
        if not self.task_stack_file.exists():
            return False
        try:
            with open(self.task_stack_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            for entry in data.get("stack", []):
                if entry.get("status") == "suspended":
                    return True
        except Exception:
            pass
        return False

    def _has_gate_review(self) -> bool:
        """current.mdにGate審査待ちがあるか"""
        if not self.current_md.exists():
            return False
        try:
            content = self.current_md.read_text(encoding="utf-8")
            # Gate + 待ち/審査/pending のパターンを検索
            if re.search(r"Gate.*?(待ち|審査|pending)", content, re.IGNORECASE):
                return True
        except Exception:
            pass
        return False

    def _has_active_task(self) -> bool:
        """current.mdに進行中タスクがあるか"""
        if not self.current_md.exists():
            return False
        try:
            content = self.current_md.read_text(encoding="utf-8")
            # 進行中/in_progress/🟡 のパターンを検索
            if re.search(r"(進行中|in_progress|🟡|作業中)", content, re.IGNORECASE):
                return True
        except Exception:
            pass
        return False

    def _is_stats_stale(self) -> bool:
        """stats.jsonが古いかチェック（7日以上で古い判定）"""
        stats_file = self.remote_state_dir / "stats.json"
        if not stats_file.exists():
            self._log("stats.json not found - stale判定")
            return True
        try:
            with open(stats_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            synced_at = data.get("synced_at")
            if not synced_at:
                self._log("stats.json synced_at missing - stale判定")
                return True
            # ISO形式のタイムスタンプをパース
            synced_dt = datetime.fromisoformat(synced_at.replace("Z", "+00:00"))
            now = datetime.now().astimezone()
            age = now - synced_dt
            if age > timedelta(days=STATS_STALENESS_DAYS):
                self._log(f"stats.json is {age.days} days old - stale判定")
                return True
            self._log(f"stats.json is {age.days} days old - fresh")
            return False
        except Exception as e:
            self._log(f"stats.json check error: {e} - stale判定")
            return True

    def _is_competitors_stale(self) -> bool:
        """competitors.jsonが古いかチェック（7日以上で古い判定）"""
        competitors_file = self.remote_state_dir / "competitors.json"
        if not competitors_file.exists():
            self._log("competitors.json not found - stale判定")
            return True
        try:
            with open(competitors_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            synced_at = data.get("synced_at")
            if not synced_at:
                self._log("competitors.json synced_at missing - stale判定")
                return True
            synced_dt = datetime.fromisoformat(synced_at.replace("Z", "+00:00"))
            now = datetime.now().astimezone()
            age = now - synced_dt
            if age > timedelta(days=STATS_STALENESS_DAYS):
                self._log(f"competitors.json is {age.days} days old - stale判定")
                return True
            self._log(f"competitors.json is {age.days} days old - fresh")
            return False
        except Exception as e:
            self._log(f"competitors.json check error: {e} - stale判定")
            return True

    def detect_intent(self) -> str:
        """状況を判定してintentを返す

        Returns:
            intent: suspended_task/gate_review/queue_execution/new_task
        """
        # 1. 中断タスク確認（最優先）
        if self._has_suspended_task():
            self._log("Intent: suspended_task (中断タスクあり)")
            return "suspended_task"

        # 2. Gate審査待ち確認
        if self._has_gate_review():
            self._log("Intent: gate_review (Gate審査待ち)")
            return "gate_review"

        # 3. 進行中タスク確認
        if self._has_active_task():
            self._log("Intent: queue_execution (進行中タスクあり)")
            return "queue_execution"

        # 4. それ以外
        self._log("Intent: new_task (新規タスク選択)")
        return "new_task"

    def get_dynamic_instruction(self) -> str:
        """状況に応じた指示文を取得

        Returns:
            テンプレートの内容、または空文字（テンプレートなし）
        """
        intent = self.detect_intent()
        template_file = self.templates_path / f"{intent}.md"

        if not template_file.exists():
            self._log(f"テンプレート未発見: {template_file}")
            return ""

        try:
            content = template_file.read_text(encoding="utf-8")
            self._log(f"テンプレート読み込み成功: {intent}.md")
            return content
        except Exception as e:
            self._log(f"テンプレート読み込みエラー: {e}")
            return ""

    def _load_local_articles(self) -> list:
        """ローカル記事を読み込む"""
        articles = []
        if not self.articles_dir.exists():
            return articles

        for article_dir in sorted(self.articles_dir.iterdir()):
            if not article_dir.is_dir():
                continue

            meta_path = article_dir / "meta.json"
            content_path = article_dir / "content.md"

            article = {
                "id": article_dir.name,
                "has_content": content_path.exists(),
            }

            if meta_path.exists():
                try:
                    with open(meta_path, "r", encoding="utf-8") as f:
                        meta = json.load(f)
                    article.update(meta)
                except Exception:
                    pass

            articles.append(article)

        return articles

    def get_article_summary(self) -> str:
        """記事サマリを生成

        Returns:
            記事サマリ文字列
        """
        articles = self._load_local_articles()
        if not articles:
            return ""

        paid = [a for a in articles if a.get("type") == "paid"]
        free = [a for a in articles if a.get("type") == "free"]

        lines = []
        lines.append("【記事状態】")

        # 記事タイプ
        if paid:
            lines.append(f"記事（{len(paid)}本）:")
            for a in paid:
                status = "公開済み" if a.get("url") else "未投稿"
                content = "原稿あり" if a.get("has_content") else "原稿なし"
                price = f"¥{a.get('price', 0):,}" if a.get("price") else ""
                lines.append(f"  - {a['id']}: {a.get('title', a['id'])} [{status}/{content}] {price}")

        # 無料記事
        if free:
            lines.append(f"無料記事（{len(free)}本）:")
            for a in free:
                status = "公開済み" if a.get("url") else "未投稿"
                content = "原稿あり" if a.get("has_content") else "原稿なし"
                lines.append(f"  - {a['id']}: {a.get('title', a['id'])} [{status}/{content}]")

        # 統計
        total = len(articles)
        published = sum(1 for a in articles if a.get("url"))
        with_content = sum(1 for a in articles if a.get("has_content"))
        lines.append(f"統計: 全{total}本 / 公開{published}本 / 原稿{with_content}本")

        self._log(f"記事サマリ生成: {total}本")
        return "\n".join(lines)

    def get_full_context(self) -> str:
        """タスク状況 + 記事サマリ + MCP指示の統合コンテキストを取得

        Returns:
            統合コンテキスト文字列
        """
        parts = []

        # Intent判定と指示文
        instruction = self.get_dynamic_instruction()
        if instruction:
            parts.append(instruction)

        # MCP統計チェック（古ければMCP更新指示を注入）
        if self._is_stats_stale():
            mcp_template = self.templates_path / "mcp_stats_stale.md"
            if mcp_template.exists():
                try:
                    mcp_instruction = mcp_template.read_text(encoding="utf-8")
                    parts.append("")
                    parts.append(mcp_instruction)
                    self._log("MCP統計更新指示を注入")
                except Exception as e:
                    self._log(f"MCP template読み込みエラー: {e}")

        # MCP競合データチェック（古ければ競合分析指示を注入）
        if self._is_competitors_stale():
            competitors_template = self.templates_path / "mcp_competitors_stale.md"
            if competitors_template.exists():
                try:
                    comp_instruction = competitors_template.read_text(encoding="utf-8")
                    parts.append("")
                    parts.append(comp_instruction)
                    self._log("MCP競合分析指示を注入")
                except Exception as e:
                    self._log(f"Competitors template読み込みエラー: {e}")

        # 記事サマリ
        article_summary = self.get_article_summary()
        if article_summary:
            parts.append("")
            parts.append(article_summary)

        return "\n".join(parts)


def main():
    """CLI実行"""
    import sys

    injector = ContextInjector()

    if len(sys.argv) > 1:
        cmd = sys.argv[1]
        if cmd == "--intent-only":
            print(injector.detect_intent())
        elif cmd == "--articles":
            print(injector.get_article_summary())
        elif cmd == "--full":
            print(injector.get_full_context())
        elif cmd == "--stats-check":
            # stats.jsonの古さチェック
            if injector._is_stats_stale():
                print("⚠️ stats.json is STALE (>7 days or missing)")
                print("→ MCP get-stats を実行して更新が必要")
                sys.exit(1)
            else:
                print("✅ stats.json is fresh")
                sys.exit(0)
        elif cmd == "--competitors-check":
            # competitors.jsonの古さチェック
            if injector._is_competitors_stale():
                print("⚠️ competitors.json is STALE (>7 days or missing)")
                print("→ analyze-articles を実行して更新が必要")
                sys.exit(1)
            else:
                print("✅ competitors.json is fresh")
                sys.exit(0)
        elif cmd == "--mcp-check":
            # 全MCPデータの古さチェック
            stats_stale = injector._is_stats_stale()
            comp_stale = injector._is_competitors_stale()
            print(f"Stats: {'⚠️ STALE' if stats_stale else '✅ fresh'}")
            print(f"Competitors: {'⚠️ STALE' if comp_stale else '✅ fresh'}")
            if stats_stale or comp_stale:
                print("\n→ MCP更新が必要なデータがあります")
                sys.exit(1)
            else:
                print("\n✅ 全MCPデータは最新です")
                sys.exit(0)
        else:
            print(f"Unknown option: {cmd}")
            print("Usage: context_injector.py [--intent-only | --articles | --full | --stats-check | --competitors-check | --mcp-check]")
            sys.exit(1)
    else:
        intent = injector.detect_intent()
        instruction = injector.get_dynamic_instruction()
        stats_stale = injector._is_stats_stale()
        comp_stale = injector._is_competitors_stale()
        print(f"=== Intent: {intent} ===")
        print(f"=== Stats: {'STALE' if stats_stale else 'fresh'} ===")
        print(f"=== Competitors: {'STALE' if comp_stale else 'fresh'} ===")
        print()
        if instruction:
            print(instruction)
        else:
            print("(テンプレートなし)")


if __name__ == "__main__":
    main()
