#!/usr/bin/env python3
"""
UserPromptSubmit フック - 毎回のコンテキスト自動注入

Claude Codeのフック機能により、ユーザー入力のたびに自動実行。
stdoutに出力した内容がClaudeのコンテキストに自動追加される。

統合内容:
- context_injector.py: Intent判定、動的指示、記事サマリ
- 戦略キーワードチェック: カテゴリ別・正規表現対応
- フェーズ別ルール適用: recovery/growth/active

注意: 毎回実行されるため、軽量に保つ
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Tuple

# フェールセーフモジュール（絶対パスでインポート）
HOOK_SCRIPT_DIR = Path(__file__).resolve().parent
# src/ ディレクトリをパスに追加（chaincrew パッケージ用）
SRC_DIR = HOOK_SCRIPT_DIR.parent.parent  # src/chaincrew/hooks/ → src/
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(HOOK_SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False

# Input preservation module for blocking
try:
    from input_preserver import save_blocked_input
    INPUT_PRESERVER_AVAILABLE = True
except ImportError:
    INPUT_PRESERVER_AVAILABLE = False
    def save_blocked_input(*args, **kwargs):
        return None  # Fallback if module not available

# BUG-013: バグキュー書き込みモジュール
BUG_QUEUE_WRITER_AVAILABLE = False
try:
    # bug_queue_writerは同じディレクトリ(src/chaincrew/hooks/)にある
    # シンボリックリンク対応: resolve()後のparentを使用
    _bug_queue_writer_dir = Path(__file__).resolve().parent
    if str(_bug_queue_writer_dir) not in sys.path:
        sys.path.insert(0, str(_bug_queue_writer_dir))
    from bug_queue_writer import register_bug, BugInfo
    BUG_QUEUE_WRITER_AVAILABLE = True
except ImportError as e:
    BUG_QUEUE_WRITER_AVAILABLE = False
    # Critical Review指摘対応: インポート失敗時にエラーログ出力
    print(f"[BUG-013:DISABLED] bug_queue_writer import failed: {e}", file=sys.stderr)

# IMPROVE-015: 隠しメッセージモニター統合
HOOK_OUTPUT_BRIDGE_AVAILABLE = False
_hook_output_writer = None
try:
    from chaincrew.utils.hook_output_bridge import HookOutputWriter, validate_session_id, SessionIdValidationError, resolve_session_id
    HOOK_OUTPUT_BRIDGE_AVAILABLE = True
except ImportError:
    HOOK_OUTPUT_BRIDGE_AVAILABLE = False

# UX-004v3: Log enrichment utilities
LOG_ENRICHMENT_AVAILABLE = False
try:
    from chaincrew.utils.log_enrichment import get_task_id, get_flow_info
    LOG_ENRICHMENT_AVAILABLE = True
except ImportError:
    LOG_ENRICHMENT_AVAILABLE = False

# Test mode module (T1.2 integration)
try:
    # 親パッケージからインポート
    sys.path.insert(0, str(HOOK_SCRIPT_DIR.parent))
    from test_mode import TestMode, initialize_test_mode_if_needed
    TEST_MODE_AVAILABLE = True
except ImportError:
    TEST_MODE_AVAILABLE = False
    class TestMode:
        """Fallback stub when test_mode module is not available"""
        _enabled = False
        STATUS_PATH = None
        DATA_PATH = None
        QUEUE_DIR = None
        @classmethod
        def detect(cls, user_input=""): return False
        @classmethod
        def is_enabled(cls): return False
        @classmethod
        def initialize(cls, test_id=None): return False
        @classmethod
        def strip_test_prefix(cls, user_input): return user_input
        @classmethod
        def convert_path(cls, path): return path
        @classmethod
        def log_task_queued(cls, task_id, task_desc): pass
        @classmethod
        def get_detect_method(cls): return None
        @classmethod
        def get_sandbox_root(cls): return None
        @classmethod
        def get_test_id(cls): return "unknown"
    def initialize_test_mode_if_needed(user_input=""): return False

from chaincrew.paths import get_project_root

# パス設定 (移行後: src/chaincrew/hooks/ から project root まで4階層)
BASE_PATH = get_project_root()
STATUS_PATH = BASE_PATH / "status"
DATA_PATH = BASE_PATH / "data"
CONFIG_PATH = BASE_PATH / "config"
TASK_STACK = DATA_PATH / "tasks" / "task_stack.json"
STRATEGY_KEYWORDS_FILE = CONFIG_PATH / "rules" / "strategy_keywords.json"
PHASE_STATE_FILE = DATA_PATH / "strategy" / "phase_state.json"

# 分解キュー関連
PENDING_DIR = DATA_PATH / "tasks" / "pending"
PROCESSED_DIR = DATA_PATH / "tasks" / "processed"

# ハイブリッド方式: 文脈保存ディレクトリ (IMPROVE-009)
TASK_CONTEXTS_DIR = DATA_PATH / "task_contexts"
QUEUE_DIR = STATUS_PATH / "queue"

# BUG-002: 正規フロー強制機構
STATE_DIR = DATA_PATH / "state"
PENDING_ASSIGN_FILE = STATE_DIR / "pending_assign.json"
PENDING_ASSIGN_EXPIRY_SECONDS = 3600  # 1時間

# BUG-017: UserTestFramework強制機構
USER_TEST_STATE_FILE = STATE_DIR / "pending_user_test.json"
PENDING_FLOW_FILE = STATE_DIR / "pending_flow.json"

# Skip Mechanism (Emergency Bypass)
SKIP_ENV_VAR = "SKIP_DECOMPOSE_BLOCK"
SKIP_TEMP_FILE = ".skip_decompose"
SKIP_AUDIT_LOG = DATA_PATH / "audit" / "skip_usage.json"
SKIP_FILE_EXPIRY_SECONDS = 3600  # 1 hour

# デバッグログ関連
HOOK_LOG_DIR = BASE_PATH / "logs" / "hooks" / "idea_flow"
DEBUG_ENABLED = True  # デバッグモード（問題解決後にFalseに）

# BUG-008: コンプライアンス誘導タグ
COMPLY_TAG = "[COMPLY]"

# BUG-030: 違反履歴パイプライン接続
VIOLATIONS_HISTORY_FILE = DATA_PATH / "violations" / "history.json"
_violation_cache_mtime = 0.0
_violation_cache_data = None

# BUG-030 Phase 2: [PROHIBITED]警告の違反記録用
_WRITE_VIOLATION_AVAILABLE = False
try:
    from chaincrew.hooks.compliance_checker import write_to_violation_history as _write_violation
    _WRITE_VIOLATION_AVAILABLE = True
except ImportError:
    _WRITE_VIOLATION_AVAILABLE = False


def format_comply_directive(directive: str, details: List[str] = None) -> List[str]:
    """
    [COMPLY]タグ付きの指示をフォーマット

    Args:
        directive: 主要な指示文
        details: 詳細情報のリスト（オプション）

    Returns:
        フォーマット済みの行リスト
    """
    lines = [f"{COMPLY_TAG} {directive}"]
    if details:
        for detail in details:
            lines.append(f"  {detail}")
    return lines


# BUG-017: UserTestFramework強制ルール
USER_TEST_COMPLY_RULES = [
    {
        "id": "UTF-001",
        "trigger": "user_test_phase_start",
        "directive": "UserTestFrameworkを使用してユーザーテストを実施してください。",
        "details": [
            "1. テスト入力ファイルを tmp/user-tests/ に生成",
            "2. ユーザーにテスト依頼メッセージを表示",
            "3. ユーザーの入力を待機（スキップ不可）",
            "4. 結果を自動検出して記録"
        ]
    },
    {
        "id": "UTF-002",
        "trigger": "user_test_skip_attempt",
        "directive": "ユーザーテストのスキップは禁止されています。",
        "details": [
            "このテストは必須です。スキップできません。",
            "ユーザーがテスト結果を投入するまで待機してください。"
        ]
    },
    {
        "id": "UTF-003",
        "trigger": "user_test_result_pending",
        "directive": "ユーザーテスト結果の投入を待機しています。",
        "details": [
            "ユーザーは以下の形式でテスト結果を報告できます:",
            "- OK: テスト成功",
            "- NG: <問題の説明>",
            "- テスト入力ファイルをチェック済みでコピペ"
        ]
    }
]


# BUG-018: フロー必須化ルール（専門家依頼 → Taskツール強制）
MANDATORY_FLOW_COMPLY_RULES = [
    {
        "id": "MF-001",
        "trigger": "expert_request_no_flow",
        "directive": "Taskツールでサブエージェントを起動してください。",
        "details": [
            "専門家への依頼が検出されました。",
            "直接作業は禁止です。必ずTaskツールでサブエージェントを起動してください。",
            "フローなしの作業は存在しません。/assign でチーム編成を行うか、",
            "Taskツールで適切な専門家サブエージェントに委譲してください。"
        ]
    },
    {
        "id": "MF-002",
        "trigger": "expert_request_with_flow",
        "directive": "現在のフローに従って作業を継続してください。",
        "details": [
            "専門家への依頼が検出されました。",
            "現在アクティブなフローがあります。フローのフェーズに従って作業してください。"
        ]
    }
]

# BUG-018: 専門家依頼キーワードパターン
EXPERT_REQUEST_PATTERN = re.compile(
    r'(専門家|エキスパート|expert)',
    re.IGNORECASE
)


def get_user_test_comply_directive(trigger: str) -> List[str]:
    """
    トリガーに応じたCOMPLYディレクティブを取得

    Args:
        trigger: トリガー識別子

    Returns:
        [COMPLY]タグ付きの指示行リスト
    """
    for rule in USER_TEST_COMPLY_RULES:
        if rule["trigger"] == trigger:
            return format_comply_directive(rule["directive"], rule["details"])
    return []


def get_mandatory_flow_comply_directive(trigger: str) -> List[str]:
    """
    BUG-018: フロー必須化のCOMPLYディレクティブを取得

    Args:
        trigger: トリガー識別子

    Returns:
        [COMPLY]タグ付きの指示行リスト
    """
    for rule in MANDATORY_FLOW_COMPLY_RULES:
        if rule["trigger"] == trigger:
            return format_comply_directive(rule["directive"], rule["details"])
    return []


def check_expert_request_without_flow(user_input: str) -> List[str]:
    """
    BUG-018: ユーザー入力に専門家依頼キーワードが含まれる場合、
    フロー状態に応じた[COMPLY]誘導メッセージを返す。

    Args:
        user_input: ユーザー入力文字列

    Returns:
        [COMPLY]タグ付きの指示行リスト（該当しない場合は空リスト）
    """
    if not user_input:
        return []

    # 専門家依頼キーワード検出
    if not EXPERT_REQUEST_PATTERN.search(user_input):
        return []

    # /assign コマンド自体は除外（既にフロー開始のアクション）
    if re.match(r'^/assign(\s+[\w-]+)?$', user_input.strip(), re.IGNORECASE):
        return []

    # フロー状態を確認
    pending_flow = get_pending_flow_state()
    pending_assign = check_pending_assign()

    # 既にアクティブなフローがある場合
    if pending_flow:
        log_debug("BUG-018: Expert request detected with active flow", {
            "flow_id": pending_flow.get("flow_id", "unknown")
        })
        return get_mandatory_flow_comply_directive("expert_request_with_flow")

    # pending_assignが既にある場合（/assign待ち）は既存の誘導に任せる
    if pending_assign and not pending_assign.get("assign_executed", False):
        log_debug("BUG-018: Expert request detected with pending_assign", {
            "task_id": pending_assign.get("id", "unknown")
        })
        return []

    # フローなし → Taskツール起動を誘導
    log_debug("BUG-018: Expert request detected without flow", {
        "input_preview": user_input[:100]
    })
    return get_mandatory_flow_comply_directive("expert_request_no_flow")


def log_debug(message: str, data: dict = None):
    """デバッグログを記録（ファイルに出力、stdoutには出さない）"""
    if not DEBUG_ENABLED:
        return
    try:
        HOOK_LOG_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = HOOK_LOG_DIR / f"debug_{timestamp[:8]}.log"

        log_entry = f"[{datetime.now().isoformat()}] {message}"
        if data:
            log_entry += f" | {json.dumps(data, ensure_ascii=False)}"
        log_entry += "\n"

        with open(log_file, "a") as f:
            f.write(log_entry)
    except Exception:
        pass  # ログ失敗は無視

# Q&A関連
QA_INDEX_FILE = DATA_PATH / "qa" / "_index.json"
QA_RELEVANCE_THRESHOLD = 0.7
QA_MAX_INJECT = 3

# キーワード→ドキュメント参照マッピング
KEYWORD_DOC_MAPPING_FILE = CONFIG_PATH / "rules" / "keyword_doc_mapping.json"
DOCS_PATH = BASE_PATH / "docs"

# 設計決定記録関連
DECISIONS_PATH = DATA_PATH / "decisions"

# タスク分析設定
TASK_ANALYSIS_MIN_LENGTH = 30  # 分析対象の最小文字数
TASK_DECOMP_GRANULARITY_THRESHOLD = 3  # 分解ヒント注入の閾値（3以上）

# エージェントロール検出関連（CRITICAL-007）
CURRENT_AGENT_FILE = DATA_PATH / "session" / "current_agent.json"


def load_json(path: Path) -> dict:
    """JSONファイルを読み込み"""
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return {}


def detect_intent() -> str:
    """状況を判定してintentを返す"""
    # 1. 中断タスク確認
    if TASK_STACK.exists():
        try:
            data = json.loads(TASK_STACK.read_text())
            for entry in data.get("stack", []):
                if entry.get("status") == "suspended":
                    return "suspended_task"
        except Exception:
            pass

    # 2. 進行中タスク確認
    current_md = STATUS_PATH / "current.md"
    if current_md.exists():
        try:
            content = current_md.read_text()
            # Gate審査待ち: "Gate 待ち", "Gate審査待ち", "Gate pending" を検出
            # "Gate 3審査" のような完了済み記述は除外（「待ち」「pending」が必須）
            if re.search(r"Gate\s*\d*\s*(待ち|pending)", content, re.IGNORECASE):
                return "gate_review"
            if re.search(r"(進行中|in_progress|🟡|実行中)", content, re.IGNORECASE):
                return "queue_execution"
        except Exception:
            pass

    return "new_task"


def get_current_status() -> list:
    """現在の状態を簡潔に取得"""
    lines = []

    current_md = STATUS_PATH / "current.md"
    if current_md.exists():
        try:
            content = current_md.read_text()
            # 最初の実行中タスクを抽出
            match = re.search(r'##\s*(🟡|実行中)[^\n]+', content)
            if match:
                lines.append(f"[STATUS] {match.group(0).strip()}")
        except Exception:
            pass

    return lines


def get_queue_summary() -> list:
    """キューの先頭を取得"""
    lines = []

    queue_md = STATUS_PATH / "queue.md"
    if queue_md.exists():
        try:
            content = queue_md.read_text()
            # P0タスクを抽出
            p0_match = re.search(r'###\s*P0[^\n]*\n((?:[-*]\s*[^\n]+\n?)+)', content)
            if p0_match:
                p0_tasks = p0_match.group(1).strip().split('\n')[:2]  # 最大2件
                if p0_tasks:
                    lines.append("[QUEUE P0]")
                    for task in p0_tasks:
                        lines.append(f"  {task.strip()}")
        except Exception:
            pass

    return lines


def load_strategy_keywords() -> dict:
    """戦略違反キーワードを読み込み"""
    if STRATEGY_KEYWORDS_FILE.exists():
        try:
            return json.loads(STRATEGY_KEYWORDS_FILE.read_text())
        except Exception:
            pass
    return {}


def get_current_phase() -> str:
    """現在の戦略フェーズを取得"""
    if PHASE_STATE_FILE.exists():
        try:
            data = json.loads(PHASE_STATE_FILE.read_text())
            return data.get("current_phase", "recovery")
        except Exception:
            pass
    # デフォルトはrecovery（最も厳格）
    return "recovery"


def get_severity_level(category: str, severity_config: dict) -> str:
    """カテゴリの重大度を取得"""
    if category in severity_config.get("critical", []):
        return "CRITICAL"
    elif category in severity_config.get("high", []):
        return "HIGH"
    elif category in severity_config.get("medium", []):
        return "MEDIUM"
    return "LOW"


def get_action_for_category(category: str, phase: str, phase_rules: dict) -> str:
    """カテゴリとフェーズに基づいてアクション(block/warn/none)を決定"""
    phase_config = phase_rules.get(phase, {})
    blocked = phase_config.get("blocked_categories", [])
    warned = phase_config.get("warned_categories", [])

    if category in blocked:
        return "block"
    elif category in warned:
        return "warn"
    return "none"


def get_alternative_suggestion(category: str, keyword: str) -> str:
    """代替案を提案"""
    alternatives = {
        "ai_smell": {
            "することができます": "〜できる",
            "いかがでしょうか": "（キャラクター設定の表現に置換）",
            "させていただきます": "〜する",
            "よろしくお願いいたします": "（削除推奨）",
            "ご検討ください": "考えてみて",
            "以上になります": "（削除推奨）",
        },
        "strong_assertions": {
            "絶対": "（キャラクター設定の表現に置換）",
            "必ず": "（キャラクター設定の表現に置換）",
            "間違いなく": "（キャラクター設定の表現に置換）",
        },
        "teacher_tone": {
            "教えます": "シェアする / 一緒に考える",
            "伝授します": "共有する",
        },
    }

    category_alts = alternatives.get(category, {})
    return category_alts.get(keyword, "")


def check_regex_patterns(user_input: str, regex_patterns: dict, phase: str) -> List[Dict[str, Any]]:
    """正規表現パターンによるチェック"""
    detected = []

    for pattern_name, pattern_config in regex_patterns.items():
        try:
            pattern = pattern_config.get("pattern", "")
            phases_blocked = pattern_config.get("phases_blocked", [])
            severity = pattern_config.get("severity", "medium")
            description = pattern_config.get("description", pattern_name)

            if re.search(pattern, user_input):
                action = "block" if phase in phases_blocked else "warn"
                detected.append({
                    "type": "regex",
                    "name": pattern_name,
                    "description": description,
                    "severity": severity.upper(),
                    "action": action,
                })
        except re.error:
            # 無効な正規表現はスキップ
            pass

    return detected


def extract_keywords_from_text(text: str) -> List[str]:
    """テキストからキーワードを抽出（軽量版）"""
    # 句読点で分割、2文字以上の単語を抽出
    words = re.split(r'[\s。、？！?!.,;:]+', text)
    keywords = [w.strip() for w in words if len(w.strip()) >= 2]
    return list(set(keywords))[:10]  # 重複除去、最大10個


def calculate_qa_relevance(keywords: List[str], entry: Dict[str, Any]) -> float:
    """関連度スコアを計算（軽量版）"""
    score = 0.0
    entry_text = f"{entry.get('question_normalized', '')} {' '.join(entry.get('tags', []))}"
    entry_keywords = entry.get('keywords', [])

    for keyword in keywords:
        kw_lower = keyword.lower()
        if kw_lower in entry_text.lower():
            score += 0.3
        if kw_lower in [k.lower() for k in entry_keywords]:
            score += 0.2
        if kw_lower in [t.lower() for t in entry.get('tags', [])]:
            score += 0.15

    return min(score, 1.0)


def search_relevant_qa(user_input: str) -> List[Dict[str, Any]]:
    """
    ユーザー入力に関連するQ&Aを検索

    Args:
        user_input: ユーザーの入力テキスト

    Returns:
        関連Q&Aのリスト（score >= threshold, 最大3件）
    """
    if not QA_INDEX_FILE.exists():
        return []

    try:
        index = json.loads(QA_INDEX_FILE.read_text(encoding='utf-8'))
    except Exception:
        return []

    keywords = extract_keywords_from_text(user_input)
    if not keywords:
        return []

    results = []
    for entry in index.get("entries", []):
        # アーカイブ済みは除外
        if entry.get("status") == "archived":
            continue

        score = calculate_qa_relevance(keywords, entry)
        if score >= QA_RELEVANCE_THRESHOLD:
            results.append({
                "id": entry["id"],
                "question": entry.get("question_normalized", ""),
                "summary": entry.get("summary", ""),
                "score": score
            })

    # スコア降順でソート、上限件数を返却
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:QA_MAX_INJECT]


def format_qa_context(qa_results: List[Dict[str, Any]]) -> List[str]:
    """Q&A検索結果をコンテキスト出力用にフォーマット"""
    if not qa_results:
        return []

    # 仕様書準拠: [CONTEXT-INJECTION] intent=..., keywords=..., context_size=...
    total_size = sum(len(r.get('question', '')) + len(r.get('summary', '')) for r in qa_results)
    size_kb = total_size / 1024

    lines = [f"[CONTEXT-INJECTION] intent=qa-reference, keywords={len(qa_results)}, context_size={size_kb:.1f}KB"]
    for r in qa_results:
        lines.append(f"  Q: {r['question']}")
        lines.append(f"  A: {r['summary']}")
    return lines


# =========================================
# キーワード→ドキュメント参照機能
# =========================================

def search_relevant_docs(user_input: str) -> List[Dict[str, Any]]:
    """
    ユーザー入力に関連するドキュメントを検索

    キーワードマッピングに基づき、入力に含まれるキーワードから
    参照すべきドキュメントを特定する。

    Args:
        user_input: ユーザーの入力テキスト

    Returns:
        関連ドキュメントのリスト [{document, description, matched_keywords}, ...]
    """
    if not KEYWORD_DOC_MAPPING_FILE.exists():
        return []

    try:
        mapping_data = json.loads(KEYWORD_DOC_MAPPING_FILE.read_text(encoding='utf-8'))
    except Exception:
        return []

    input_lower = user_input.lower()
    results = []
    seen_docs = set()

    for mapping in mapping_data.get("mappings", []):
        matched_keywords = []
        for keyword in mapping.get("keywords", []):
            # 大文字小文字を区別しない検索
            if keyword.lower() in input_lower:
                matched_keywords.append(keyword)

        if matched_keywords:
            doc_path = mapping.get("document", "")
            # 重複排除
            if doc_path and doc_path not in seen_docs:
                seen_docs.add(doc_path)
                results.append({
                    "document": doc_path,
                    "description": mapping.get("description", ""),
                    "matched_keywords": matched_keywords
                })

    return results


def format_doc_reference(doc_results: List[Dict[str, Any]]) -> List[str]:
    """ドキュメント参照結果をコンテキスト出力用にフォーマット"""
    if not doc_results:
        return []

    # 仕様書準拠: [CONTEXT-INJECTION] intent=..., keywords=..., context_size=...
    total_keywords = sum(len(r.get("matched_keywords", [])) for r in doc_results)
    lines = [f"[CONTEXT-INJECTION] intent=doc-reference, keywords={total_keywords}, context_size={len(doc_results)}docs"]
    for r in doc_results:
        keywords_str = ", ".join(r["matched_keywords"][:3])  # 最大3キーワード表示
        lines.append(f"  → {r['document']} ({r['description']}) [検出: {keywords_str}]")
    return lines


# =========================================
# BUG-007 v2.0.1: フィードバック検出・タスク分析キャッシュ
# =========================================

# BUG-007 v2.0.1: task_analysisキャッシュ（二重呼び出し防止）
_task_analysis_cache = {}


def detect_feedback(user_input: str) -> bool:
    """
    BUG-007 v2.0.1: フィードバック・批判・報告を検出

    フィードバックはpending_assign状態でも許可すべき入力。
    オーナーからの指摘や報告はブロックしてはならない。

    Args:
        user_input: ユーザー入力

    Returns:
        True: フィードバックと判定（ブロック対象外）
        False: フィードバックではない
    """
    if not user_input:
        return False

    input_stripped = user_input.strip()

    # Phase 1調査結果に基づくフィードバックパターン
    feedback_patterns = [
        # 報告・指摘形式（文頭）
        r'^[^。]{0,20}(指摘|報告|警告|注意|連絡)(です|します|があります)',
        # 訂正・否定形式
        r'^(それ|これ|その|この).*(違|間違|正しくない|誤|問題)',
        r'(が|は|を)(違|間違)(え|っ)',
        # 問題報告形式
        r'(問題|不具合|バグ|エラー)が(あります|見つかりました|発生しました)',
        # ルール違反指摘
        r'(ルール|規約|ポリシー)違反',
        # 停止要求
        r'(禁止されて|やめて|しないで|中止して)',
        # やり直し要求（文末のみ）
        r'やり直して(ください)?$',
        # 確認応答（単独使用のみ許可）★v2.0.1修正
        r'^(はい|いいえ|OK|承認|却下|確認しました)[\s。、！!？?]*$',
        # 評価・感想形式
        r'^(良い|悪い|素晴らしい|問題ない|大丈夫)',
    ]

    for pattern in feedback_patterns:
        if re.search(pattern, input_stripped, re.IGNORECASE):
            return True

    return False


# =========================================
# BUG-013: バグ報告自動検出機能
# =========================================

BUG_REPORT_PATTERNS = [
    # 明示的なバグ報告
    (r'(バグ|不具合|エラー|問題)が(あり|見つか|発生|起き)', "bug_report"),
    (r'(バグ|不具合|エラー).*(報告|発見|発覚)', "bug_report"),
    # 動作異常の報告
    (r'(動[かきくけこ]な[いかきくけこ]|おかしい|異常)', "malfunction"),
    (r'(想定|期待).*(違|異な|動[かきくけこ]な)', "unexpected"),
    # システム障害の報告
    (r'(クラッシュ|フリーズ|停止|止ま)', "crash"),
    # 機能不全の報告
    (r'(機能し[てな]いない|働[かきくけこ]な)', "not_working"),
]


def _infer_severity_from_input(user_input: str) -> str:
    """ユーザー入力から重大度を推定"""
    critical_keywords = ["クラッシュ", "データ損失", "セキュリティ", "緊急"]
    high_keywords = ["動かない", "使えない", "ブロック", "止まる"]

    input_lower = user_input.lower()

    for kw in critical_keywords:
        if kw in input_lower:
            return "critical"

    for kw in high_keywords:
        if kw in input_lower:
            return "high"

    return "medium"


def detect_bug_report(user_input: str):
    """
    BUG-013: ユーザー入力からバグ報告を検出

    Args:
        user_input: ユーザー入力テキスト

    Returns:
        BugInfo（検出時）、None（非検出時）
    """
    if not BUG_QUEUE_WRITER_AVAILABLE:
        return None

    if not user_input or len(user_input.strip()) < 10:
        return None

    for pattern, pattern_type in BUG_REPORT_PATTERNS:
        match = re.search(pattern, user_input, re.IGNORECASE)
        if match:
            # バグタイトルを抽出（入力の先頭100文字 or 文全体）
            title = user_input[:100].split('。')[0].strip()
            if len(title) > 80:
                title = title[:77] + "..."

            return BugInfo(
                title=title,
                description=user_input[:500],
                severity=_infer_severity_from_input(user_input),
                source="user_input",
                context=f"ユーザー入力から自動検出（パターン: {pattern_type}）",
                matched_pattern=pattern,
            )

    return None


def get_task_analysis(user_input: str) -> Dict[str, Any]:
    """
    BUG-007 v2.0.1: analyze_task_intent()の結果をキャッシュして返す。
    同一入力に対する二重呼び出しを防止。

    Args:
        user_input: ユーザー入力

    Returns:
        task_analysis結果の辞書
    """
    global _task_analysis_cache

    if not user_input:
        return {}

    # キャッシュキーは入力先頭200文字のハッシュ
    cache_key = hash(user_input[:200])

    if cache_key not in _task_analysis_cache:
        _task_analysis_cache[cache_key] = analyze_task_intent(user_input)
        log_debug("BUG-007 v2.0.1: task_analysis computed", {"cache_key": cache_key})
    else:
        log_debug("BUG-007 v2.0.1: task_analysis cache hit", {"cache_key": cache_key})

    return _task_analysis_cache.get(cache_key, {})


def clear_task_analysis_cache():
    """BUG-007 v2.0.1: セッション終了時などにキャッシュをクリア"""
    global _task_analysis_cache
    _task_analysis_cache = {}


# =========================================
# タスク分析機能（要点整理・タスク分解トリガー）
# =========================================

def analyze_task_intent(user_input: str) -> Dict[str, Any]:
    """
    ユーザー入力のタスク意図を分析（v2: 文全体評価）

    設計方針:
    - 末尾パターンに依存しない（音声入力対応）
    - 文全体からタスク指標を検出
    - 複数文を個別評価して合算
    - 質問形式でもタスク指標があればスコア維持

    Returns:
        {
            "type": "new_task" | "additional_instruction" | "clarification" | "not_task",
            "is_task": bool,
            "confidence": float (0.0-1.0)
        }
    """
    input_stripped = user_input.strip()

    # CRITICAL-004-B: システムメッセージ形式の早期リターン（タスクではない）
    # XMLシステムタグ、通知形式、コンテキスト情報等はタスク判定対象外
    system_message_patterns = [
        # 大文字のシステムタグ形式（TASK-NOTIFICATION:, SYSTEM-REMINDER:, etc）
        r'^[A-Z][A-Z_-]+:\s*\n',  # TAG-NAME: で始まる
        # END-XXX で終わる形式
        r'END-[A-Z]+\s*$',
        # XMLタグ形式
        r'^<(task-notification|system-reminder|claude-context|function-calls|system-output)[^>]*>',
        r'^<[a-zA-Z\-]+>[^<]+</[a-zA-Z\-]+>$',  # 完全なXMLタグ（単一行）
    ]
    for pattern in system_message_patterns:
        if re.search(pattern, input_stripped, re.MULTILINE | re.IGNORECASE):
            return {"type": "not_task", "is_task": False, "confidence": 0.0}

    # [分解]プレフィックスは常にタスク扱い（分解フローからの入力）
    if input_stripped.startswith('[分解]') or input_stripped.startswith('【'):
        return {"type": "new_task", "is_task": True, "confidence": 1.0}

    # 極短入力のみスキップ（20文字未満の単純確認）
    if len(input_stripped) < 20:
        simple_ack_patterns = [
            r'^(はい|いいえ|OK|ok|了解|わかった|ありがとう|うん|ええ)[\s。、！!？?]*$',
            r'^(こんにちは|おはよう|こんばんは|お疲れ)',
        ]
        for pattern in simple_ack_patterns:
            if re.search(pattern, input_stripped):
                return {"type": "not_task", "is_task": False, "confidence": 0.0}

    # タスク指標パターン（文中どこでも検出）- 日本語 + 英語対応 (v5.2)
    task_indicators = {
        # 命令・依頼形（高スコア: 0.35/件）
        "high": [
            # 日本語
            r'して(ください|くれ|ほしい)?',  # 〜してください/〜してくれ/〜してほしい
            r'(作成|実装|設計|追加|削除|修正|更新|調査|分析|確認|見直|改善)し',
            r'(作って|作れ|書いて|書け|直して|直せ|変えて|変えろ)',
            r'(実行|起動|停止|再開|やって|やれ)',
            r'(調べて|探して|検索して|見て|読んで)',
            r'(投稿|公開|アップ)',
            r'(設定|構築|準備|整理|まとめ)',
            r'(つけて|名前を)',  # 名前をつけて等
            # 英語 - 命令形・依頼形
            r'(?i)please\s+(create|design|implement|build|write|fix|update|add|remove|delete)',
            r'(?i)(create|design|implement|build|write|fix|update|migrate|move|restructure)\s+',
            r'(?i)(provide|show|explain|generate|run|execute|deploy|configure|setup)\s+',
            r'(?i)your\s+task',  # "Your Task" セクション
            r'(?i)i\s+want\s+(to|you\s+to)',  # "I want to..." / "I want you to..."
        ],
        # 中程度の指標（0.2/件）
        "medium": [
            # 日本語
            r'したい',
            r'(が|を)必要',
            r'(考えて|検討して|判断して)',
            r'(どうすれば|どうやって|どうしたら)',
            r'お願い',
            r'(ルール|仕組み|フロー|システム)を',
            r'(問題|課題|バグ|不具合)',
            r'(見直す|改善する|修正する)',
            # 英語 - 要望・要件
            r'(?i)(requirements?|deliverables?|goal|objective)s?:',
            r'(?i)should\s+(be|have|include|contain)',
            r'(?i)(need|needs)\s+to\s+',
            r'(?i)make\s+(sure|it|this)',
            r'(?i)(issue|bug|problem|error)\s+',
        ],
        # 低い指標（0.1/件）- 文脈依存
        "low": [
            # 日本語
            r'について',
            r'の(方法|やり方|仕方)',
            r'(思います|思う)',  # 意見表明も潜在タスク
            # 英語
            r'(?i)how\s+to\s+',
            r'(?i)(regarding|about)\s+the\s+',
            r'(?i)i\s+think\s+',
        ]
    }

    # スコア計算（重複検出は1回のみカウント）
    score = 0.0
    matched_patterns = set()

    for level, patterns in task_indicators.items():
        multiplier = {"high": 0.35, "medium": 0.2, "low": 0.1}[level]
        for pattern in patterns:
            if pattern not in matched_patterns and re.search(pattern, user_input):
                score += multiplier
                matched_patterns.add(pattern)

    # 複数要素ボーナス（1発言に複数要望がある場合）
    # 句点・読点で区切られた複数文にタスク指標がある場合は加点
    sentences = re.split(r'[。！!？?\n]+', user_input)
    task_sentences = 0
    for sentence in sentences:
        if len(sentence) >= 10:
            for patterns in task_indicators.values():
                if any(re.search(p, sentence) for p in patterns):
                    task_sentences += 1
                    break

    if task_sentences >= 2:
        score += 0.15 * (task_sentences - 1)  # 2文以上でボーナス

    # 会話・質問パターン検出（v5.3: 2026-02-03 - 確認依頼対応）
    # タスク指標があっても会話パターンが多ければ減点
    # ただし、長文の詳細タスク指示はペナルティを軽減
    conversation_patterns = [
        # 日本語 - 質問形式
        r'(ですか|ますか|でしょうか)[？?。]?',
        r'って(何時|いつ|どこ|どう)',
        r'^[^。！!]+とは[？?]?$',
        r'^[^。！!]+って何[？?]?$',
        # 日本語 - 報告・状況説明
        r'(ではないです|ではありません)',
        r'(だと思います|かもしれません)',
        r'(になっています|がありました)',
        r'問題にしています',
        # 日本語 - フィードバック・指摘
        r'(把握していなかった|見逃していた)',
        r'ということが問題',
        # 日本語 - 現在の会話への指示（Claudeへの直接指示）
        r'(優先度は|順番は|まず|1番|2番|先に)',
        r'(もう一度|再度).*(確認|調べ|見)',
        r'(あなた|Claude).*(確認|見|調べ)',
        r'(既に|さっき|先ほど|上記)',
        r'存在しないか.*(確認|調べ)',
        r'本当に.*であれば',
        # 日本語 - 確認依頼（CRITICAL-004-B: 確認依頼はタスクではない）
        r'を確認してください$',
        r'を見てください$',
        r'を確認して$',
        r'を見て$',
        r'で(問題ない|よろしい)(ですか|でしょうか)',
        r'(方針|内容|設計)で(よい|よろしい)',
        # 英語 - 質問形式
        r'(?i)^(what|where|when|who|why|how)\s+(is|are|do|does|did|can|could|would|should)\s+',
        r'(?i)\?\s*$',  # 文末に?がある
        r'(?i)^(is|are|do|does|did|can|could|would|should)\s+(it|this|that|there)\s+',
        # 英語 - 報告・状況説明
        r'(?i)(currently|right now|at the moment)',
        r'(?i)i\s+(think|believe|noticed|found)\s+that',
        # 英語 - 現在の会話への指示
        r'(?i)(first|firstly|before that|previously)',
        r'(?i)(again|once more)\s+',
        r'(?i)(already|earlier|above)',
        # 英語 - 確認依頼
        r'(?i)please\s+(check|review|confirm|verify)\s+',
        r'(?i)is\s+this\s+(ok|okay|correct|right)',
    ]
    conversation_hits = sum(1 for p in conversation_patterns if re.search(p, user_input))

    # 文章長に応じたペナルティ調整（v5.1 - 実データ基づく調整）
    # 粒度4以上のタスク分布:
    #   <100文字: 7%, 100-150文字: 16%, 150-300文字: 25%
    #   300-500文字: 7%, >=500文字: 44%
    # 平均: 2028文字（システム出力含む）
    #
    # 人間が書く詳細タスク指示は50-300文字が中心
    # 500文字以上はシステム出力/ログが多い
    input_length = len(user_input)
    if input_length >= 500:
        # 非常に長い（システム出力含む可能性）→ 中程度のペナルティ維持
        penalty_multiplier = 0.7 if conversation_hits >= 2 else 0.85
    elif input_length >= 200:
        # 長めの詳細タスク指示 → ペナルティ軽減
        penalty_multiplier = 0.8 if conversation_hits >= 2 else 0.9
    elif input_length >= 100:
        # 中程度（最も多いタスク指示範囲）→ 軽度のペナルティ
        penalty_multiplier = 0.7 if conversation_hits >= 2 else 0.85
    elif input_length >= 50:
        # 短いが複数要素を含む可能性あり → 従来より緩和
        penalty_multiplier = 0.5 if conversation_hits >= 2 else 0.75
    else:
        # 非常に短い → 従来通りのペナルティ
        penalty_multiplier = 0.3 if conversation_hits >= 2 else 0.6

    if conversation_hits >= 1:
        score *= penalty_multiplier

    # 実行可能動詞の有無チェック（命令形がないとタスクではない可能性高）- 英語対応 v5.2
    actionable_patterns = [
        # 日本語
        r'して(ください|くれ|ほしい)',
        r'(しろ|せよ|やれ|やって)',
        r'(実行|起動|作成|修正|追加|削除)して',
        # 英語
        r'(?i)please\s+\w+',  # "please create", "please fix"
        r'(?i)\b(create|design|implement|build|write|fix|update|add|remove|delete|run|execute|deploy|configure|setup|migrate|move|restructure|provide|show|generate)\b',
    ]
    has_actionable = any(re.search(p, user_input) for p in actionable_patterns)
    if not has_actionable and score > 0.3:
        score *= 0.7  # 実行可能動詞なし → 減点

    score = min(score, 1.0)

    # タスク種別の判定（閾値を緩和）
    if score >= 0.4:
        task_type = "new_task"
    elif score >= 0.2:
        task_type = "additional_instruction"
    elif score >= 0.1:
        task_type = "clarification"
    else:
        task_type = "not_task"

    return {
        "type": task_type,
        "is_task": score >= 0.2,  # 閾値を0.25→0.2に緩和
        "confidence": score
    }


def calculate_granularity_score(user_input: str) -> int:
    """
    タスクの粒度スコアを算出（1-5）

    1: 細粒度（そのまま実行可）
    2: 適切（単一作業）
    3: 中程度（軽い分解が有益）
    4: 粗粒度（分解推奨）
    5: 非常に粗粒度（分解必須）
    """
    # 単語数ベースの基本スコア
    words = re.split(r'[\s。、？！?!.,;:]+', user_input)
    word_count = len([w for w in words if len(w) >= 2])

    if word_count <= 5:
        base_score = 1
    elif word_count <= 10:
        base_score = 2
    elif word_count <= 20:
        base_score = 3
    elif word_count <= 40:
        base_score = 4
    else:
        base_score = 5

    # 複合タスク指標で加点（日本語 + 英語対応 v5.2）
    compound_indicators = [
        # 日本語
        r'と.*と',  # AとBとC
        r'、.*、',  # A、B、C
        r'(また|さらに|加えて)',
        r'(まず|次に|最後に)',
        r'\d+\.',  # 番号付きリスト (1. 2. 3.)
        r'て.*て.*て',  # 〜して、〜して、〜して
        # 英語
        r'(?i)\band\b',  # "A and B" - 1つでも複合指標
        r',\s*[^,]+,',  # A, B, C
        r'(?i)(also|additionally|furthermore|moreover)',
        r'(?i)(first|then|next|finally|lastly)',
        r'(?i)\*\s+',  # マークダウンリスト
        r'(?i)-\s+[A-Z]',  # ダッシュリスト
    ]
    compound_count = sum(1 for p in compound_indicators if re.search(p, user_input))

    # 動詞の数でも判定（日本語・英語）
    jp_verb_count = len(re.findall(r'(して|しろ|せよ)', user_input))
    en_verb_count = len(re.findall(r'(?i)\b(create|design|implement|build|write|fix|update|migrate|move|add|remove|delete|configure|setup|deploy|restructure|provide|show|generate|explain|analyze|review|test|check|verify|validate)\b', user_input))
    verb_count = jp_verb_count + en_verb_count

    if verb_count >= 3:
        compound_count += 2
    elif verb_count >= 2:
        compound_count += 1

    if compound_count >= 2:
        base_score = min(base_score + 2, 5)
    elif compound_count >= 1:
        base_score = min(base_score + 1, 5)

    # 抽象度指標で加点（日本語 + 英語）
    abstract_keywords = [
        # 日本語
        '戦略', '全体', '包括的', 'システム', 'アーキテクチャ', '設計',
        # 英語
        'strategy', 'overall', 'comprehensive', 'system', 'architecture', 'design',
        'framework', 'infrastructure', 'platform', 'restructure', 'refactor',
    ]
    if any(kw.lower() in user_input.lower() for kw in abstract_keywords):
        base_score = min(base_score + 1, 5)

    return base_score


def generate_decomposition_hint(task_analysis: Dict[str, Any], granularity: int, user_input: str) -> List[str]:
    """
    タスク分解ヒントを生成

    Args:
        task_analysis: analyze_task_intent()の結果
        granularity: calculate_granularity_score()の結果
        user_input: 元のユーザー入力

    Returns:
        注入するヒント行のリスト
    """
    lines = []

    # 仕様書準拠: [CONTEXT-INJECTION] intent=task-decomposition, keywords=..., context_size=...
    keywords_count = len(extract_keywords_from_text(user_input))
    lines.append(f"[CONTEXT-INJECTION] intent=task-decomposition, keywords={keywords_count}, context_size={len(user_input)}B")
    lines.append(f"  種別: {task_analysis['type']}")
    lines.append(f"  粒度スコア: {granularity}/5")

    # 推奨アクションの決定
    if granularity >= 4:
        action = "decompose_both"  # 水平・垂直両方
        action_desc = "水平展開+垂直展開後、queue登録"
    elif granularity == 3:
        action = "decompose_horizontal"  # 水平のみ
        action_desc = "水平展開で代替案を検討後、実行"
    elif task_analysis["confidence"] < 0.5:
        action = "clarify_first"
        action_desc = "要件確認後に実行"
    else:
        action = "execute_directly"
        action_desc = "直接実行可"

    lines.append(f"  推奨アクション: {action}")
    lines.append(f"  → {action_desc}")

    # 粒度3以上の場合のみ分解ヒントを追加
    if granularity >= TASK_DECOMP_GRANULARITY_THRESHOLD:
        lines.append("")
        lines.append("[DECOMPOSITION_HINT]")

        # 水平展開軸（SCAMPER要素）
        scamper_hints = []
        if 'システム' in user_input or '実装' in user_input:
            scamper_hints.append("Substitute: 別の技術スタックは?")
        if '機能' in user_input or '追加' in user_input:
            scamper_hints.append("Combine: 既存機能との統合は?")
        if '新規' in user_input or '作成' in user_input:
            scamper_hints.append("Adapt: 類似の成功事例は?")
        if not scamper_hints:
            scamper_hints = ["Substitute: 代替手段", "Eliminate: 省略可能な要素"]

        lines.append(f"  水平展開軸: {', '.join(scamper_hints[:2])}")

        # 垂直展開（Why-So What）
        vertical_hints = []
        if granularity >= 4:
            vertical_hints.append("Why: 上位目標との整合性を確認")
            vertical_hints.append("So What: 完了条件を明確化")
        else:
            vertical_hints.append("ゴール達成に必要な前提条件を洗い出す")

        lines.append(f"  垂直展開: {vertical_hints[0]}")

    return lines


def analyze_user_input_for_task(user_input: str) -> List[str]:
    """
    ユーザー入力を分析してタスク分解ヒントを返す

    メインエントリポイント。条件を満たさない場合は空リストを返す。
    """
    # 文字数チェック
    if len(user_input.strip()) < TASK_ANALYSIS_MIN_LENGTH:
        return []

    # タスク意図分析
    task_analysis = analyze_task_intent(user_input)

    # タスクでない場合はスキップ
    if not task_analysis["is_task"]:
        return []

    # 粒度スコア算出
    granularity = calculate_granularity_score(user_input)

    # ヒント生成
    hints = generate_decomposition_hint(task_analysis, granularity, user_input)

    return hints


# =========================================
# 分解キュー機能（2.22: 自動タスク分解トリガー）
# =========================================

# 除外パターン（タスク分解対象外）
EXCLUSION_PATTERNS = [
    # 単純な確認・応答
    r'^(はい|いいえ|OK|ok|了解|わかった|ありがとう)',
    r'^(確認|承知|了承)',

    # 質問形（情報要求・確認）
    r'(とは|って何|教えて)[？?]?$',
    r'^.{0,30}(どう思う|どうすれば)[？?]$',
    r'(ですか|ますか|でしょうか)[？?。]?$',
    r'って(何時|いつ|どこ|どう|なに|なん)',

    # 会話・フィードバック・報告形式
    r'ではない(です|でしょう)',
    r'(だと思います|と思います|かもしれません)',
    r'ですよね[？?。]?$',
    r'じゃないですか[？?。]?$',
    r'(になっています|がありました|でした)',
    r'していますの[。]?$',
    r'問題にしています',
    r'(まず\d+つ目|1つ目|2つ目|3つ目)',

    # ステータス確認
    r'^(状況|進捗|status).*[？?]?$',

    # コマンド実行
    r'^/[a-zA-Z\-]+',

    # 挨拶
    r'^(おはよう|こんにちは|こんばんは|お疲れ)',

    # 指摘・報告（タスクではなく情報共有）
    r'(把握していなかった|見逃していた)',
    r'(が問題です|ということが問題)',
]


def matches_exclusion_pattern(user_input: str) -> bool:
    """
    除外パターンに一致するかチェック

    Args:
        user_input: ユーザー入力

    Returns:
        除外対象ならTrue
    """
    input_stripped = user_input.strip()
    for pattern in EXCLUSION_PATTERNS:
        if re.search(pattern, input_stripped):
            return True
    return False


def should_trigger_analysis(user_input: str, task_analysis: Dict[str, Any], granularity: int) -> bool:
    """
    タスク分解をキューに追加すべきか判定

    全条件を満たす場合のみTrue:
    - 文字数 >= 50
    - タスク意図スコア >= 0.5
    - 粒度スコア >= 3
    - 除外パターンに該当しない

    Args:
        user_input: ユーザー入力
        task_analysis: analyze_task_intent()の結果
        granularity: calculate_granularity_score()の結果

    Returns:
        キューに追加すべきならTrue
    """
    input_len = len(user_input.strip())
    confidence = task_analysis.get("confidence", 0)

    log_debug("should_trigger_analysis called", {
        "input_len": input_len,
        "confidence": confidence,
        "granularity": granularity,
        "input_preview": user_input[:100] if user_input else ""
    })

    # 1. 文字数チェック（30文字以上に緩和: 2026-01-18）
    if input_len < 30:
        log_debug("REJECTED: input too short", {"input_len": input_len, "required": 30})
        return False

    # 2. タスク意図チェック（granularityに応じた動的閾値: 2026-02-04）
    # - granularity >= 5: 非常に複雑なタスク → confidence >= 0.25 で許可
    # - granularity >= 4: 複雑なタスク → confidence >= 0.35 で許可
    # - それ以外: 標準 → confidence >= 0.5 で許可
    if granularity >= 5:
        confidence_threshold = 0.25
    elif granularity >= 4:
        confidence_threshold = 0.35
    else:
        confidence_threshold = 0.5

    if confidence < confidence_threshold:
        log_debug("REJECTED: confidence too low", {"confidence": confidence, "required": confidence_threshold, "granularity": granularity})
        return False

    # 3. 粒度チェック - BUG-019: 全タスクにフロー強制
    # 全ての粒度（1-5）でフローを強制するため、粒度による除外は行わない
    # フローの種類（Micro/Light/Full）は select_flow_by_granularity() で決定
    log_debug("FLOW: granularity-based flow selection enabled", {"granularity": granularity})

    # 4. 除外パターンチェック
    if matches_exclusion_pattern(user_input):
        log_debug("REJECTED: matches exclusion pattern")
        return False

    log_debug("ACCEPTED: all conditions met, will queue for decomposition")
    return True


def queue_for_decomposition(
    user_input: str,
    task_analysis: Dict[str, Any],
    granularity: int,
    test_mode: bool = False
) -> str:
    """
    分解対象をキューに追加

    Args:
        user_input: ユーザー入力
        task_analysis: analyze_task_intent()の結果
        granularity: calculate_granularity_score()の結果
        test_mode: テストモードフラグ（T1.2統合）

    Returns:
        キューファイルパス（成功時）またはNone
    """
    import os

    log_debug("queue_for_decomposition called", {"test_mode": test_mode})

    try:
        # T1.2: テストモード時はサンドボックスパスを使用
        if test_mode and TestMode.is_enabled():
            pending_dir = TestMode.convert_path(PENDING_DIR)
            log_debug("Using sandbox path", {"pending_dir": str(pending_dir)})
        else:
            pending_dir = PENDING_DIR

        pending_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_id = f"ua-{timestamp}"
        file_path = pending_dir / f"{file_id}.json"

        # BUG-019: 粒度に基づいてフロー種別を決定
        # flow_orchestrator.pyのselect_flow_by_granularity()と同じロジック
        if granularity <= 2:
            flow_type = "micro"
        elif granularity == 3:
            flow_type = "light"
        else:
            flow_type = "default"  # Full Flow

        log_debug("Flow type selected", {"granularity": granularity, "flow_type": flow_type})

        data = {
            "id": file_id,
            "timestamp": datetime.now().isoformat(),
            "user_input": user_input,
            "context": {
                "session_id": os.environ.get("SESSION_ID", "unknown"),
            },
            "analysis": {
                "type": task_analysis.get("type"),
                "confidence": task_analysis.get("confidence"),
                "granularity": granularity,
                "flow_type": flow_type,  # BUG-019: フロー種別を保存
            },
            "status": "pending",
            "created_at": datetime.now().isoformat()
        }

        file_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        log_debug("queue_for_decomposition SUCCESS", {"file_path": str(file_path)})
        return str(file_path)

    except Exception as e:
        # エラー時はNoneを返し、フックは継続
        log_debug("queue_for_decomposition FAILED", {"error": str(e)})
        return None


# =========================================
# ハイブリッド方式: 文脈付きキュー登録 (IMPROVE-009)
# =========================================

def get_current_state_summary() -> str:
    """current.mdの内容を要約して取得"""
    current_md = STATUS_PATH / "current.md"
    if not current_md.exists():
        return "（状態ファイルなし）"

    try:
        content = current_md.read_text(encoding="utf-8")
        # 最初の200文字を取得
        summary = content[:200].replace("\n", " ").strip()
        if len(content) > 200:
            summary += "..."
        return summary if summary else "（空）"
    except Exception:
        return "（読み取りエラー）"


def detect_upper_goal(user_input: str) -> str:
    """上位目標を検出（なぜこれをやるのか）"""
    # パターンマッチで上位目標を検出
    patterns = [
        (r'ため[にの]', 'ため'),
        (r'目的[はで]', '目的'),
        (r'理由[はで]', '理由'),
        (r'(?:を|が)改善', '改善'),
        (r'(?:を|が)実現', '実現'),
    ]

    for pattern, keyword in patterns:
        if re.search(pattern, user_input):
            # キーワード周辺を抽出
            match = re.search(f'.{{0,30}}{pattern}.{{0,30}}', user_input)
            if match:
                return match.group(0).strip()

    # 検出できない場合はユーザー入力の先頭を使用
    return user_input[:100] + ("..." if len(user_input) > 100 else "")


def queue_with_context(
    user_input: str,
    task_analysis: Dict[str, Any],
    granularity: int,
    priority: str = "P1"
) -> Tuple[str, str]:
    """
    文脈付きでタスクをキューに登録する（ハイブリッド方式）。

    即座分解せず、文脈情報を保存してキューに登録する。
    分解は/continue実行時に行われる。

    Args:
        user_input: ユーザーの元入力
        task_analysis: analyze_task_intent()の結果
        granularity: calculate_granularity_score()の結果
        priority: 優先度 (P0/P1/P2)

    Returns:
        Tuple[task_id, context_file_path]
    """
    try:
        # テストモード時はサンドボックスパスを使用
        task_contexts_dir = TASK_CONTEXTS_DIR
        queue_dir = QUEUE_DIR
        if TEST_MODE_AVAILABLE and TestMode.is_enabled():
            sandbox = TestMode.get_sandbox_root()
            if sandbox:
                task_contexts_dir = sandbox / "data" / "task_contexts"
                queue_dir = TestMode.QUEUE_DIR or (sandbox / "status" / "queue")

        # ディレクトリ作成
        task_contexts_dir.mkdir(parents=True, exist_ok=True)
        queue_dir.mkdir(parents=True, exist_ok=True)

        # タスクID生成
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        task_id = f"TASK-{timestamp}"
        context_file = f"ctx-{timestamp}.json"

        # 文脈情報を収集
        context_data = {
            "id": task_id,
            "user_input": user_input,
            "analysis": {
                "type": task_analysis.get("type"),
                "confidence": task_analysis.get("confidence"),
                "granularity": granularity
            },
            "context": {
                "why": detect_upper_goal(user_input),
                "current_state": get_current_state_summary(),
                "parent_task": None,
                "session_id": os.environ.get("SESSION_ID", "unknown"),
                "registered_at": datetime.now().isoformat()
            },
            "decomposition_status": "pending",
            "decomposition_result": None
        }

        # 文脈JSONを保存
        context_path = task_contexts_dir / context_file
        context_path.write_text(
            json.dumps(context_data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        # キューファイルに追記
        queue_file = queue_dir / f"{priority.lower()}.md"
        task_title = user_input[:50] + ("..." if len(user_input) > 50 else "")

        # キューエントリを作成
        entry = f"""
### {task_id}: {task_title}
- **登録日**: {datetime.now().strftime("%Y-%m-%d")}
- **分解状態**: pending
- **粒度**: {granularity}/5
- **文脈ID**: {context_file}
- **元入力**: {user_input[:100]}{"..." if len(user_input) > 100 else ""}
"""

        # キューファイルの「アクティブタスク」セクションに追記
        if queue_file.exists():
            content = queue_file.read_text(encoding="utf-8")

            # 「アクティブタスク」セクションの後に挿入
            if "## アクティブタスク" in content:
                # セクション直後を探す
                marker = "## アクティブタスク"
                marker_pos = content.find(marker)
                if marker_pos != -1:
                    # マーカーの次の行の終わりを探す
                    next_newline = content.find("\n", marker_pos + len(marker))
                    if next_newline != -1:
                        # 空行や既存コンテンツをスキップして挿入
                        insert_pos = next_newline + 1
                        # 「（現在P1タスクなし）」などを削除
                        check_text = content[insert_pos:insert_pos+50]
                        if "（現在" in check_text and "タスクなし）" in check_text:
                            end_of_placeholder = content.find("）", insert_pos) + 1
                            content = content[:insert_pos] + content[end_of_placeholder:]

                        new_content = content[:insert_pos] + entry + content[insert_pos:]
                        queue_file.write_text(new_content, encoding="utf-8")
        else:
            # ファイルがない場合は作成
            new_content = f"""# {priority} - タスク

**優先度:** {"緊急" if priority == "P0" else "高" if priority == "P1" else "通常"}
**更新:** {datetime.now().strftime("%Y-%m-%d")}

---

## アクティブタスク
{entry}
---

## 完了済み

（なし）
"""
            queue_file.write_text(new_content, encoding="utf-8")

        # TASK-001: current_task.json にもコンテキストを記録（auto-commit用）
        current_task_file = STATE_DIR / "current_task.json"
        try:
            current_task_data = {
                "task_id": task_id,
                "summary": task_title,
                "started_at": datetime.now().isoformat(),
                "files_modified": [],
                "context_file": str(context_path),
            }
            current_task_file.write_text(
                json.dumps(current_task_data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except OSError:
            pass

        log_debug("queue_with_context SUCCESS", {
            "task_id": task_id,
            "context_file": str(context_path),
            "queue_file": str(queue_file)
        })

        return task_id, str(context_path)

    except Exception as e:
        log_debug("queue_with_context FAILED", {"error": str(e)})
        return None, None


# =========================================
# BUG-017: UserTestFramework強制機構
# =========================================

def get_pending_flow_state() -> Dict[str, Any]:
    """
    フローオーケストレータの状態を取得

    data/state/pending_flow.json を直接読み込み、現在のフロー状態を返す。
    flow_orchestrator.py と同じファイルを参照することで一貫性を保証。

    Returns:
        フロー状態の辞書、またはNone（状態なし/エラー時）
    """
    if not PENDING_FLOW_FILE.exists():
        return None

    try:
        data = json.loads(PENDING_FLOW_FILE.read_text(encoding="utf-8"))
        return data
    except (json.JSONDecodeError, IOError):
        return None


def detect_user_test_input(user_input: str) -> Tuple[bool, Dict[str, Any]]:
    """
    ユーザー入力がテストデータ投入かどうかを検出

    【設計v2.0.0】OK/NGキーワードではなく、コマンド出力パターンで検出
    ユーザーに判断を求めない設計

    検出条件:
    1. pending_user_test.json が存在（テスト待機中）
    2. ユーザー入力がコマンド出力パターンにマッチ

    Args:
        user_input: ユーザーの入力テキスト

    Returns:
        (is_test_input: bool, test_context: Optional[Dict])
    """
    # 1. テスト待機状態の確認
    if not USER_TEST_STATE_FILE.exists():
        return False, None

    try:
        test_state = json.loads(USER_TEST_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return False, None

    # 2. 期限切れチェック（UTC対応）
    from datetime import timezone
    now_utc = datetime.now(timezone.utc)
    expires_at_str = test_state.get("expires_at", "")
    try:
        expires_at = datetime.fromisoformat(expires_at_str)
        # タイムゾーン情報がない場合はUTCとみなす
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
    except ValueError:
        return False, None

    if now_utc > expires_at:
        return False, None

    input_stripped = user_input.strip()

    # 【修正v2.0.0】コマンド出力パターンで検出（OK/NGキーワードは使わない）
    # ユーザーがコピペした生のコマンド出力を検出するパターン
    output_patterns = [
        r'exit_code:\s*\d+',           # exit_code出力
        r'\$\s*.*\n',                  # シェルプロンプト + 出力
        r'^\[.*\]',                    # タグ付き出力
        r'Traceback',                  # Pythonエラー
        r'logs?/',                     # ログパス
        r'^\{.*\}$',                   # JSON出力
        r'^\d{4}-\d{2}-\d{2}',         # タイムスタンプ
        r'Hook execution',             # フック実行ログ
        r'status.*\d{3}',              # HTTPステータス
    ]

    # テストID識別子が含まれている場合
    test_id = test_state.get("test_id", "")
    if test_id and test_id in input_stripped:
        return True, test_state

    # 出力パターンにマッチ
    pattern_match_count = sum(
        1 for pattern in output_patterns
        if re.search(pattern, input_stripped, re.MULTILINE | re.IGNORECASE)
    )

    # 2つ以上のパターンにマッチすればテスト出力と判定
    if pattern_match_count >= 2:
        return True, test_state

    return False, None


def handle_user_test_result(
    user_input: str,
    test_context: Dict[str, Any],
    output: List[str]
) -> bool:
    """
    テスト結果を処理（AI自動判定版 v2.0.0）

    【設計v2.0.0】ユーザー入力はOK/NGではなく、生のコマンド出力
    AIが自動で判定する。ユーザーに判断を求めない。

    Args:
        user_input: ユーザーがコピペした生のコマンド出力
        test_context: テストコンテキスト
        output: 出力バッファ

    Returns:
        True: テスト結果処理完了、False: 処理失敗
    """
    try:
        from chaincrew.validation.user_test_auto_judge import auto_judge_test_result
        from chaincrew.validation.user_test_framework import UserTestFramework
    except ImportError:
        output.append("[USER-TEST-ERROR] user_test_auto_judgeのインポートに失敗しました")
        return False

    framework = UserTestFramework()
    test_id = test_context.get("test_id")
    task_type = test_context.get("task_type", "feature")

    # 【修正v2.0.0】AIが自動判定（ユーザーに判断を求めない）
    analysis = auto_judge_test_result(
        raw_output=user_input,
        task_type=task_type,
        test_context=test_context
    )

    # UserTestFrameworkに結果を記録
    verdict = analysis["verdict"]
    if verdict == "INCONCLUSIVE":
        verdict = "NG"  # 判定不能は失敗扱い

    success = framework.record_test_result(
        test_id=test_id,
        verdict=verdict,
        feedback=analysis["analysis"]
    )

    if not success:
        output.append("[USER-TEST-ERROR] テスト結果の記録に失敗しました")
        return False

    # 状態ファイル処理（OK/NG時に削除）
    if verdict in ("OK", "NG"):
        try:
            USER_TEST_STATE_FILE.unlink()
        except Exception:
            pass

    # 結果出力（ユーザーには判定結果のみ通知）
    if verdict == "OK":
        output.append("")
        output.append("=" * 50)
        output.append("[USER-TEST-PASSED]")
        output.append("=" * 50)
        output.append(f"テストID: {test_id}")
        output.append(f"判定: 成功")
        output.append(f"信頼度: {analysis['confidence']:.0%}")
        output.append(f"分析: {analysis['analysis']}")
        output.append("")
        output.append("[COMPLY] タスクの完了処理を続行してください。")
        output.append("[AUTO-CONTINUE] フロー継続可能")
    else:
        output.append("")
        output.append("=" * 50)
        output.append("[USER-TEST-FAILED]")
        output.append("=" * 50)
        output.append(f"テストID: {test_id}")
        output.append(f"判定: 失敗")
        output.append(f"信頼度: {analysis['confidence']:.0%}")
        output.append("")
        output.append("分析結果:")
        output.append(analysis["analysis"])
        output.append("")
        output.append("[COMPLY] 修正フローを開始してください。")

    return True


def create_pending_user_test(
    test_id: str,
    task_id: str,
    feature: str,
    test_input_file: str,
    expected_items: List[str],
    forced: bool = True
) -> bool:
    """
    ユーザーテスト待機状態を作成

    Args:
        test_id: テストID
        task_id: タスクID
        feature: 機能名
        test_input_file: テスト入力ファイルパス
        expected_items: 期待されるテスト項目
        forced: 強制テストフラグ（スキップ不可）

    Returns:
        成功したかどうか
    """
    from datetime import timezone, timedelta

    STATE_DIR.mkdir(parents=True, exist_ok=True)

    now_utc = datetime.now(timezone.utc)
    expires_at = now_utc + timedelta(hours=1)

    # inject_context用: data/state/pending_user_test.json
    data = {
        "test_id": test_id,
        "task_id": task_id,
        "phase": "user_test",
        "feature": feature,
        "test_input_file": test_input_file,
        "expected_items": expected_items,
        "created_at": now_utc.isoformat(),
        "expires_at": expires_at.isoformat(),
        "status": "waiting_input",
        "forced": forced,
        "skip_allowed": not forced
    }

    try:
        USER_TEST_STATE_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        # UserTestFramework用: data/user_tests/pending/{test_id}.json
        # record_test_result()が参照するファイル
        user_tests_pending_dir = DATA_PATH / "user_tests" / "pending"
        user_tests_pending_dir.mkdir(parents=True, exist_ok=True)

        framework_record = {
            "id": test_id,
            "created_at": now_utc.isoformat(),
            "status": "pending",
            "context": {
                "task_id": task_id,
                "phase": "user_test",
                "feature": feature,
                "files_changed": [test_input_file] if test_input_file else [],
                "test_items": expected_items
            },
            "result": None,
            "completed_at": None,
            "forced": forced,
            "test_type": "forced" if forced else "normal"
        }

        framework_file = user_tests_pending_dir / f"{test_id}.json"
        framework_file.write_text(
            json.dumps(framework_record, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        return True
    except Exception as e:
        log_debug("create_pending_user_test FAILED", {"error": str(e)})
        return False


# =========================================
# BUG-002: 正規フロー強制機構 (Pending Assign)
# =========================================

def create_pending_assign(
    task_id: str,
    user_input: str,
    granularity: int,
    confidence: float,
    context_file: str,
    auto_continue: bool = False
) -> bool:
    """
    pending_assign.jsonを作成して/assign強制状態を設定

    Args:
        task_id: タスクID
        user_input: ユーザー入力
        granularity: 粒度スコア
        confidence: タスク確度
        context_file: 文脈ファイルパス
        auto_continue: BUG-007 Phase 3: 自動継続フラグ（粒度4タスク用）

    Returns:
        成功したかどうか
    """
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)

        expires_at = datetime.now().timestamp() + PENDING_ASSIGN_EXPIRY_SECONDS

        # BUG-007 Phase 3: auto_continue用の有効期限（120秒）
        auto_continue_expiry_seconds = 120
        auto_continue_expires_at = datetime.now().timestamp() + auto_continue_expiry_seconds

        data = {
            "id": task_id,
            "user_input": user_input[:200],  # 先頭200文字
            "granularity": granularity,
            "confidence": confidence,
            "requires_assign": True,
            "assign_executed": False,
            "context_file": context_file,
            "created_at": datetime.now().isoformat(),
            "expires_at": datetime.fromtimestamp(expires_at).isoformat(),
            # BUG-007 Phase 3: 自動継続フラグ
            "auto_continue": auto_continue,
            "auto_continue_expires_at": datetime.fromtimestamp(auto_continue_expires_at).isoformat() if auto_continue else None
        }

        PENDING_ASSIGN_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        log_debug("create_pending_assign SUCCESS", {"task_id": task_id, "auto_continue": auto_continue})
        return True

    except IOError as e:
        # BUG-007 Phase 3: ファイルI/Oエラーハンドリング強化
        log_debug("create_pending_assign FAILED (IOError)", {"error": str(e), "task_id": task_id})
        return False
    except Exception as e:
        log_debug("create_pending_assign FAILED", {"error": str(e)})
        return False


# BUG-035: 旧clear_pending_assign()を削除（行2315の新版に統合）


def check_pending_assign() -> Dict[str, Any]:
    """
    pending_assignの状態を取得

    BUG-007 Phase 3: ファイルI/Oエラーハンドリング強化

    Returns:
        pending_assign.jsonの内容（存在しない/期限切れの場合はNone）
    """
    if not PENDING_ASSIGN_FILE.exists():
        return None

    try:
        data = json.loads(PENDING_ASSIGN_FILE.read_text(encoding="utf-8"))

        # 期限切れチェック
        if "expires_at" in data:
            try:
                expires = datetime.fromisoformat(data["expires_at"])
                if datetime.now() > expires:
                    # 期限切れ: ファイル削除
                    try:
                        PENDING_ASSIGN_FILE.unlink()
                    except IOError as e:
                        log_debug("check_pending_assign: failed to delete expired file", {"error": str(e)})
                    # BUG-035: セッションログもクリア（復元防止）
                    try:
                        if SESSION_LOG_FILE.exists():
                            session_data = json.loads(SESSION_LOG_FILE.read_text(encoding="utf-8"))
                            if "pending_assign" in session_data:
                                del session_data["pending_assign"]
                                session_data["updated_at"] = datetime.now().isoformat()
                                SESSION_LOG_FILE.write_text(
                                    json.dumps(session_data, indent=2, ensure_ascii=False),
                                    encoding="utf-8"
                                )
                    except Exception:
                        pass
                    log_debug("pending_assign expired and removed")
                    return None
            except (ValueError, TypeError) as e:
                log_debug("check_pending_assign: invalid expires_at format", {"error": str(e)})
                # expires_at が無効でもデータは返す

        return data

    except json.JSONDecodeError as e:
        log_debug("check_pending_assign FAILED (JSONDecodeError)", {"error": str(e)})
        return None
    except IOError as e:
        log_debug("check_pending_assign FAILED (IOError)", {"error": str(e)})
        return None
    except Exception as e:
        log_debug("check_pending_assign FAILED", {"error": str(e)})
        return None


def mark_assign_executed(task_id: str = None) -> bool:
    """
    /assign実行済みとしてマーク

    BUG-007 Phase 3: ファイルI/Oエラーハンドリング強化

    Args:
        task_id: タスクID（検証用、省略可）

    Returns:
        成功したかどうか
    """
    try:
        pending = check_pending_assign()
        if not pending:
            return False

        # タスクID検証（指定された場合）
        if task_id and pending.get("id") != task_id:
            log_debug("mark_assign_executed: task_id mismatch", {
                "expected": pending.get("id"),
                "got": task_id
            })
            return False

        pending["assign_executed"] = True
        pending["assign_executed_at"] = datetime.now().isoformat()
        # BUG-007 Phase 3: auto_continue をクリア（/assign 成功後は不要）
        pending["auto_continue"] = False

        PENDING_ASSIGN_FILE.write_text(
            json.dumps(pending, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        # BUG-035: セッションログも同期（復元防止）
        try:
            if SESSION_LOG_FILE.exists():
                session_data = json.loads(SESSION_LOG_FILE.read_text(encoding="utf-8"))
                if "pending_assign" in session_data:
                    session_data["pending_assign"]["assign_executed"] = True
                    session_data["pending_assign"]["assign_executed_at"] = pending["assign_executed_at"]
                    session_data["updated_at"] = datetime.now().isoformat()
                    SESSION_LOG_FILE.write_text(
                        json.dumps(session_data, indent=2, ensure_ascii=False),
                        encoding="utf-8"
                    )
                    log_debug("mark_assign_executed: session log synced")
        except Exception as e:
            log_debug("mark_assign_executed: session log sync failed", {"error": str(e)})

        log_debug("mark_assign_executed SUCCESS", {"task_id": pending.get("id")})
        return True

    except IOError as e:
        log_debug("mark_assign_executed FAILED (IOError)", {"error": str(e)})
        return False
    except Exception as e:
        log_debug("mark_assign_executed FAILED", {"error": str(e)})
        return False


# =========================================
# Skip Mechanism (Emergency Bypass)
# =========================================

def check_skip_mechanisms() -> Tuple[bool, str]:
    """
    Check if any skip mechanism is active.

    Skip mechanisms (in priority order):
    1. Environment variable: SKIP_DECOMPOSE_BLOCK=1
    2. Temp file: .skip_decompose in project root

    Returns:
        Tuple[is_skip_active: bool, skip_type: str]
        skip_type: "env_var" | "temp_file" | "none" | "failsafe_error"
    """
    try:
        # 1. Environment variable check
        env_value = os.environ.get(SKIP_ENV_VAR, "").lower()
        # CRITICAL-006 DEBUG: Log where env var comes from
        log_debug("check_skip_mechanisms called", {
            "env_var": SKIP_ENV_VAR,
            "env_value": env_value,
            "all_skip_vars": {k: v for k, v in os.environ.items() if "SKIP" in k.upper()},
            "ppid": os.getppid(),
            "pid": os.getpid()
        })
        if env_value in ("1", "true", "yes"):
            return True, "env_var"

        # 2. Temp file check
        skip_file = BASE_PATH / SKIP_TEMP_FILE
        if skip_file.exists():
            # Check if file is not stale (created within expiry time)
            try:
                file_age = datetime.now().timestamp() - skip_file.stat().st_mtime
                if file_age < SKIP_FILE_EXPIRY_SECONDS:
                    return True, "temp_file"
                else:
                    # Stale file - remove it
                    skip_file.unlink()
                    log_debug("Removed stale skip file", {"age_seconds": file_age})
            except Exception:
                pass

        return False, "none"

    except Exception as e:
        # BUG-006 v1.1.0 C-2: fail-close - エラー時はブロックを適用
        log_debug("Skip mechanism check failed - defaulting to block", {"error": str(e)})
        return False, "none"


def log_skip_usage(
    skip_type: str,
    user_input: str,
    task_analysis: Dict[str, Any],
    granularity: int
) -> None:
    """
    Log skip mechanism usage for audit trail.

    Records:
    - Timestamp
    - Skip type (env_var / temp_file)
    - Session context
    - Bypassed task info

    Args:
        skip_type: Type of skip mechanism used
        user_input: Original user input that triggered block
        task_analysis: Task analysis results
        granularity: Granularity score
    """
    try:
        SKIP_AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)

        # Load existing log
        if SKIP_AUDIT_LOG.exists():
            audit_data = json.loads(SKIP_AUDIT_LOG.read_text(encoding='utf-8'))
        else:
            audit_data = {"entries": [], "summary": {"total_skips": 0}}

        # Create audit entry
        entry = {
            "timestamp": datetime.now().isoformat(),
            "skip_type": skip_type,
            "session_id": os.environ.get("SESSION_ID", "unknown"),
            "bypassed_task": {
                "input_preview": user_input[:200] if user_input else "",
                "input_length": len(user_input),
                "task_type": task_analysis.get("type"),
                "confidence": task_analysis.get("confidence"),
                "granularity": granularity
            },
            "context": {
                "cwd": os.getcwd(),
                "pid": os.getpid()
            }
        }

        audit_data["entries"].append(entry)
        audit_data["summary"]["total_skips"] += 1
        audit_data["summary"]["last_skip"] = entry["timestamp"]

        # Keep only last 100 entries
        if len(audit_data["entries"]) > 100:
            audit_data["entries"] = audit_data["entries"][-100:]

        SKIP_AUDIT_LOG.write_text(
            json.dumps(audit_data, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

        log_debug("Skip usage logged", {
            "skip_type": skip_type,
            "total_skips": audit_data["summary"]["total_skips"]
        })

    except Exception as e:
        # Audit logging failure should not break the hook
        log_debug("Failed to log skip usage", {"error": str(e)})


# =========================================
# BUG-006 v1.1.0 C-5: 累積粒度追跡
# =========================================

SESSION_GRANULARITY_FILE = STATUS_PATH / "session_granularity.json"
CUMULATIVE_GRANULARITY_THRESHOLD = 6  # セッション累積粒度の閾値


def load_session_granularity() -> int:
    """
    BUG-006 v1.1.0 C-5: セッション内の累積粒度を取得
    """
    if not SESSION_GRANULARITY_FILE.exists():
        return 0

    try:
        data = json.loads(SESSION_GRANULARITY_FILE.read_text(encoding="utf-8"))
        return data.get("cumulative", 0)
    except Exception:
        return 0


def save_session_granularity(cumulative: int):
    """
    BUG-006 v1.1.0 C-5: セッション内の累積粒度を保存
    """
    try:
        STATUS_PATH.mkdir(parents=True, exist_ok=True)
        data = {
            "cumulative": cumulative,
            "updated_at": datetime.now().isoformat()
        }
        SESSION_GRANULARITY_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
    except Exception as e:
        log_debug("save_session_granularity failed", {"error": str(e)})


def reset_session_granularity():
    """
    セッション開始時に累積粒度をリセット
    session_start.pyから呼び出す
    """
    save_session_granularity(0)


# =========================================
# BUG-006 v1.1.0 H-3: スキップ使用制限
# =========================================

SKIP_LIMIT_SESSION = 3   # セッションあたりの最大スキップ回数
SKIP_LIMIT_24H = 10      # 24時間あたりの最大スキップ回数
SKIP_USAGE_LOG = DATA_PATH / "audit" / "skip_usage_limits.json"


def check_skip_limit() -> Tuple[bool, str]:
    """
    BUG-006 v1.1.0 H-3: スキップ使用制限をチェック

    Returns:
        (allowed, reason): スキップが許可されるか、理由
    """
    if not SKIP_USAGE_LOG.exists():
        return True, "OK"

    try:
        data = json.loads(SKIP_USAGE_LOG.read_text(encoding="utf-8"))
        session_count = data.get("session_count", 0)
        daily_usage = data.get("daily_usage", [])

        # セッション制限チェック
        if session_count >= SKIP_LIMIT_SESSION:
            return False, f"Session limit reached ({session_count}/{SKIP_LIMIT_SESSION})"

        # 24時間制限チェック
        from datetime import timedelta
        now = datetime.now()
        recent_usage = [
            u for u in daily_usage
            if datetime.fromisoformat(u["timestamp"]) > now - timedelta(hours=24)
        ]
        if len(recent_usage) >= SKIP_LIMIT_24H:
            return False, f"24h limit reached ({len(recent_usage)}/{SKIP_LIMIT_24H})"

        return True, "OK"

    except Exception as e:
        log_debug("Skip limit check failed", {"error": str(e)})
        # BUG-006 v1.1.0 C-2: fail-close - エラー時はスキップを許可しない
        return False, "Skip limit check failed"


def increment_skip_count():
    """
    BUG-006 v1.1.0 H-3: スキップ使用回数を記録
    """
    try:
        SKIP_USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)

        data = {"session_count": 0, "daily_usage": []}
        if SKIP_USAGE_LOG.exists():
            try:
                data = json.loads(SKIP_USAGE_LOG.read_text(encoding="utf-8"))
            except Exception:
                pass

        data["session_count"] = data.get("session_count", 0) + 1
        data["daily_usage"] = data.get("daily_usage", [])
        data["daily_usage"].append({
            "timestamp": datetime.now().isoformat(),
            "session_id": os.environ.get("SESSION_ID", "unknown")
        })

        # 古いエントリを削除（7日以上前）
        from datetime import timedelta
        cutoff = datetime.now() - timedelta(days=7)
        data["daily_usage"] = [
            u for u in data["daily_usage"]
            if datetime.fromisoformat(u["timestamp"]) > cutoff
        ]

        SKIP_USAGE_LOG.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

    except Exception as e:
        log_debug("increment_skip_count failed", {"error": str(e)})


def reset_session_skip_count():
    """
    セッション開始時にセッションスキップカウントをリセット
    session_start.pyから呼び出す
    """
    try:
        if SKIP_USAGE_LOG.exists():
            data = json.loads(SKIP_USAGE_LOG.read_text(encoding="utf-8"))
            data["session_count"] = 0
            SKIP_USAGE_LOG.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )
    except Exception as e:
        log_debug("reset_session_skip_count failed", {"error": str(e)})


# =========================================
# BUG-006 v1.1.0 C-4: pending_assign保護機構
# =========================================

SESSION_LOG_FILE = DATA_PATH / "session" / "current_session.json"


def load_pending_assign_from_session_log() -> Dict[str, Any]:
    """
    BUG-006 v1.1.0 C-4: セッションログからpending_assign状態を取得
    """
    if not SESSION_LOG_FILE.exists():
        return None

    try:
        data = json.loads(SESSION_LOG_FILE.read_text(encoding="utf-8"))
        return data.get("pending_assign")
    except Exception:
        return None


def save_pending_assign_to_session_log(pending_data: Dict[str, Any]):
    """
    BUG-006 v1.1.0 C-4: セッションログにpending_assign状態を保存
    """
    try:
        SESSION_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

        data = {}
        if SESSION_LOG_FILE.exists():
            try:
                data = json.loads(SESSION_LOG_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass

        data["pending_assign"] = pending_data
        data["updated_at"] = datetime.now().isoformat()

        SESSION_LOG_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
    except Exception as e:
        log_debug("save_pending_assign_to_session_log failed", {"error": str(e)})


def restore_pending_assign(data: Dict[str, Any]):
    """
    BUG-006 v1.1.0 C-4: pending_assign状態を復元
    """
    try:
        PENDING_ASSIGN_FILE.parent.mkdir(parents=True, exist_ok=True)
        PENDING_ASSIGN_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        log_debug("restore_pending_assign SUCCESS", {"task_id": data.get("id")})
    except Exception as e:
        log_debug("restore_pending_assign failed", {"error": str(e)})


def clear_pending_assign() -> bool:
    """
    BUG-035: pending_assign状態を正規に削除する。
    pending_assign.jsonとセッションログの両方をクリアする。
    これにより整合性チェックによる復元を防止する。

    Returns:
        成功したかどうか
    """
    try:
        # 1. pending_assign.json を削除
        if PENDING_ASSIGN_FILE.exists():
            PENDING_ASSIGN_FILE.unlink()
            log_debug("clear_pending_assign: file deleted")

        # 2. セッションログからもクリア（復元防止）
        if SESSION_LOG_FILE.exists():
            data = json.loads(SESSION_LOG_FILE.read_text(encoding="utf-8"))
            if "pending_assign" in data:
                del data["pending_assign"]
                data["updated_at"] = datetime.now().isoformat()
                SESSION_LOG_FILE.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8"
                )
                log_debug("clear_pending_assign: session log cleared")
        return True
    except Exception as e:
        log_debug("clear_pending_assign failed", {"error": str(e)})
        return False


def _is_task_completed_in_queue(task_id: str) -> bool:
    """BUG-037: キューファイルでタスクがCOMPLETEとしてマークされているか確認"""
    if not QUEUE_DIR or not task_id:
        return False
    for fname in ("p0.md", "p1.md", "p2.md"):
        queue_file = QUEUE_DIR / fname
        if not queue_file.exists():
            continue
        try:
            content = queue_file.read_text(encoding="utf-8")
            lines = content.split('\n')
            in_task_block = False
            for line in lines:
                if re.match(rf'^##+ .*\b{re.escape(task_id)}\b', line):
                    in_task_block = True
                    continue
                if in_task_block:
                    if re.match(r'^##+ ', line):
                        break
                    if re.search(r'\b(COMPLETE|DONE|RESOLVED)\b', line, re.IGNORECASE):
                        return True
        except Exception:
            pass
    return False


def verify_pending_assign_integrity(output: List[str]) -> bool:
    """
    BUG-006 v1.1.0 C-4: pending_assign状態の整合性を検証
    不正削除を検出し、必要に応じて復元する

    Args:
        output: 出力リスト（メッセージ追加用）

    Returns:
        整合性違反があったかどうか
    """
    expected = load_pending_assign_from_session_log()
    actual = check_pending_assign()

    if expected and not actual:
        # BUG-037: キューでCOMPLETE済みなら復元不要、セッションログをクリア
        task_id = expected.get("id")
        if _is_task_completed_in_queue(task_id):
            log_debug("pending_assign task completed in queue, clearing session log", {
                "task_id": task_id
            })
            try:
                if SESSION_LOG_FILE.exists():
                    session_data = json.loads(SESSION_LOG_FILE.read_text(encoding="utf-8"))
                    if "pending_assign" in session_data:
                        del session_data["pending_assign"]
                        session_data["updated_at"] = datetime.now().isoformat()
                        SESSION_LOG_FILE.write_text(
                            json.dumps(session_data, indent=2, ensure_ascii=False),
                            encoding="utf-8"
                        )
            except Exception as e:
                log_debug("verify_pending_assign_integrity: queue-complete cleanup failed", {"error": str(e)})
            return False

        # BUG-035: assign_executed=true なら正規完了 → 復元不要、セッションログをクリア
        if expected.get("assign_executed", False):
            log_debug("pending_assign completed, clearing session log", {
                "task_id": expected.get("id")
            })
            try:
                if SESSION_LOG_FILE.exists():
                    session_data = json.loads(SESSION_LOG_FILE.read_text(encoding="utf-8"))
                    if "pending_assign" in session_data:
                        del session_data["pending_assign"]
                        session_data["updated_at"] = datetime.now().isoformat()
                        SESSION_LOG_FILE.write_text(
                            json.dumps(session_data, indent=2, ensure_ascii=False),
                            encoding="utf-8"
                        )
            except Exception as e:
                log_debug("verify_pending_assign_integrity: cleanup failed", {"error": str(e)})
            return False

        # 未完了の場合のみ復元
        log_debug("pending_assign integrity violation detected", {
            "expected_task_id": expected.get("id"),
            "session_log_path": str(SESSION_LOG_FILE)
        })
        restore_pending_assign(expected)
        output.append("")
        output.append("[INTEGRITY-VIOLATION] pending_assign was deleted externally")
        output.append(f"  → 復元しました: task_id={expected.get('id')}")
        return True

    return False


# =========================================
# エージェントロール検出・設定（CRITICAL-007）
# =========================================

def detect_agent_role_from_prompt(prompt: str) -> str:
    """
    プロンプトからエージェントロールを検出

    パターン:
    - "あなたは[Role]です"
    - "You are [Role]"
    - "## Role: [Role]"

    Args:
        prompt: ユーザー入力プロンプト

    Returns:
        検出されたロール（正規化済み）またはNone
    """
    # 日本語パターン（スペースを含むロール名にも対応）
    match = re.search(r'あなたは([^。]+?)です', prompt)
    if match:
        return normalize_agent_role(match.group(1).strip())

    # 英語パターン
    match = re.search(r'You are (?:a |the )?([A-Za-z\-\s]+)', prompt, re.IGNORECASE)
    if match:
        return normalize_agent_role(match.group(1).strip())

    # Roleヘッダーパターン
    match = re.search(r'(?:Role|役割)[:：]\s*([^\n]+)', prompt)
    if match:
        return normalize_agent_role(match.group(1).strip())

    return None


def normalize_agent_role(agent_name: str) -> str:
    """エージェント名をID形式に正規化"""
    return agent_name.lower().replace(' ', '-').strip()


def set_current_agent(agent_role: str) -> bool:
    """
    現在のエージェントロールをセッションコンテキストに設定

    Args:
        agent_role: エージェントロール識別子

    Returns:
        成功したかどうか
    """
    try:
        CURRENT_AGENT_FILE.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "session_id": os.environ.get("SESSION_ID", "unknown"),
            "agent_role": agent_role,
            "set_at": datetime.now().isoformat(),
            "set_by": "inject_context.py"
        }

        CURRENT_AGENT_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        return True
    except Exception:
        return False


def clear_current_agent() -> bool:
    """
    現在のエージェントロールをクリア（セッション終了時など）

    Returns:
        成功したかどうか
    """
    try:
        if CURRENT_AGENT_FILE.exists():
            CURRENT_AGENT_FILE.unlink()
        return True
    except Exception:
        return False


def get_today_decisions_summary() -> List[str]:
    """
    今日の設計決定サマリーを取得（コンテキスト注入用）

    Returns:
        サマリー行のリスト
    """
    lines = []
    today = datetime.now().strftime("%Y-%m-%d")
    file_path = DECISIONS_PATH / f"{today}.json"

    if not file_path.exists():
        return lines

    try:
        data = json.loads(file_path.read_text(encoding='utf-8'))
        decisions = data.get("decisions", [])

        if not decisions:
            return lines

        # 種別カウント
        by_type = {}
        for d in decisions:
            dtype = d.get("type", "unknown")
            by_type[dtype] = by_type.get(dtype, 0) + 1

        lines.append(f"[TODAY_DECISIONS] {len(decisions)}件記録済み")

        # 種別内訳（主要なもののみ）
        type_summary = ", ".join(f"{k}:{v}" for k, v in sorted(by_type.items(), key=lambda x: -x[1])[:3])
        if type_summary:
            lines.append(f"  種別: {type_summary}")

        # 最新の決定を1件表示
        if decisions:
            latest = decisions[-1]
            text_preview = latest.get("text", "")[:50]
            if len(latest.get("text", "")) > 50:
                text_preview += "..."
            lines.append(f"  最新: {text_preview}")

    except (json.JSONDecodeError, IOError):
        pass

    return lines


def check_strategy_keywords(user_input: str) -> Tuple[List[str], bool]:
    """
    ユーザー入力に戦略違反キーワードが含まれるかチェック（強化版）

    Args:
        user_input: ユーザーの入力テキスト

    Returns:
        Tuple[検出されたアラート行のリスト, ブロック要否フラグ]
    """
    lines = []
    should_block = False
    keywords_config = load_strategy_keywords()

    if not keywords_config:
        return lines, should_block

    # 現在のフェーズを取得
    phase = get_current_phase()

    categories = keywords_config.get("categories", {})
    severity_config = keywords_config.get("severity", {})
    phase_rules = keywords_config.get("phase_rules", {})
    regex_patterns = keywords_config.get("regex_patterns", {})

    detected_keywords = []
    detected_regex = []

    # 1. キーワードベースのチェック
    for category_name, category_data in categories.items():
        keywords = category_data.get("keywords", [])
        for keyword in keywords:
            if keyword in user_input:
                severity = get_severity_level(category_name, severity_config)
                action = get_action_for_category(category_name, phase, phase_rules)
                alternative = get_alternative_suggestion(category_name, keyword)

                detected_keywords.append({
                    "keyword": keyword,
                    "category": category_name,
                    "severity": severity,
                    "action": action,
                    "alternative": alternative,
                })

                if action == "block":
                    should_block = True

    # 2. 正規表現パターンのチェック
    detected_regex = check_regex_patterns(user_input, regex_patterns, phase)
    for item in detected_regex:
        if item.get("action") == "block":
            should_block = True

    # 3. 出力フォーマット
    # ブロック対象を先に出力
    seen_keywords = set()

    # ブロック対象
    for item in detected_keywords:
        if item["action"] == "block" and item["keyword"] not in seen_keywords:
            seen_keywords.add(item["keyword"])
            alt_text = f" → 代替: {item['alternative']}" if item["alternative"] else ""
            lines.append(f"[STRATEGY_BLOCK] {item['keyword']} ({item['category']}, {item['severity']}){alt_text}")

    for item in detected_regex:
        if item["action"] == "block":
            lines.append(f"[STRATEGY_BLOCK] {item['description']} ({item['name']}, {item['severity']})")

    # 警告対象
    for item in detected_keywords:
        if item["action"] == "warn" and item["keyword"] not in seen_keywords:
            seen_keywords.add(item["keyword"])
            alt_text = f" → 代替: {item['alternative']}" if item["alternative"] else ""
            lines.append(f"[STRATEGY_WARN] {item['keyword']} ({item['category']}, {item['severity']}){alt_text}")

    for item in detected_regex:
        if item["action"] == "warn":
            lines.append(f"[STRATEGY_WARN] {item['description']} ({item['name']}, {item['severity']})")

    # フェーズ情報を追加（検出があった場合のみ）
    if lines:
        lines.insert(0, f"[PHASE] 現在のフェーズ: {phase}")

    return lines, should_block


def process_pending_blocked_inputs() -> List[str]:
    """
    Process any pending blocked inputs from previous sessions.

    This function checks for blocked inputs that were saved but not yet
    decomposed, and automatically runs task decomposition on them.

    Returns:
        List of output lines describing what was processed
    """
    output_lines = []

    try:
        # Import here to avoid circular imports
        from input_preserver import get_blocked_inputs, mark_as_decomposed
    except ImportError:
        return output_lines

    try:
        blocked_inputs = get_blocked_inputs()
        pending = [b for b in blocked_inputs if b.get("status") == "blocked"]

        if not pending:
            return output_lines

        output_lines.append("")
        output_lines.append(f"[PENDING_DECOMPOSITION] {len(pending)} blocked input(s) awaiting processing")

        # Process each pending input (limit to 3 to avoid timeout)
        processed_count = 0
        for blocked in pending[:3]:
            blocked_id = blocked.get("id", "unknown")
            input_preview = blocked.get("user_input", "")[:50]

            output_lines.append(f"  Processing: {blocked_id}")
            output_lines.append(f"    Input: {input_preview}...")

            # Try to run task decomposition
            try:
                import subprocess
                result = subprocess.run(
                    [
                        "python3",
                        str(BASE_PATH / "scripts" / "task_decomp.py"),
                        blocked.get("user_input", ""),
                        "--horizontal",
                        "--register"
                    ],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    cwd=str(BASE_PATH),
                    env=os.environ.copy()  # TestMode環境変数を子プロセスに伝播
                )

                if result.returncode == 0:
                    # Mark as decomposed
                    mark_as_decomposed(blocked_id, {
                        "status": "success",
                        "stdout": result.stdout[:500] if result.stdout else ""
                    })
                    output_lines.append(f"    → Decomposed successfully, registered to queue")
                    processed_count += 1
                else:
                    output_lines.append(f"    → Decomposition failed: {result.stderr[:100] if result.stderr else 'Unknown error'}")

            except subprocess.TimeoutExpired:
                output_lines.append(f"    → Decomposition timed out (30s)")
            except Exception as e:
                output_lines.append(f"    → Error: {str(e)[:50]}")

        if processed_count > 0:
            output_lines.append(f"")
            output_lines.append(f"[DECOMPOSITION_COMPLETE] {processed_count} input(s) processed and registered to queue")
            output_lines.append(f"  Check status/queue.md for decomposed tasks")

        if len(pending) > 3:
            output_lines.append(f"  Note: {len(pending) - 3} more pending inputs will be processed on next invocation")

    except Exception as e:
        log_debug("process_pending_blocked_inputs error", {"error": str(e)})

    return output_lines


def format_time() -> str:
    """現在時刻をHH:MM:SS形式で返す"""
    return datetime.now().strftime("%H:%M:%S")


def _write_to_hidden_message_log(hook_output: List[str]) -> None:
    """
    IMPROVE-015: 隠しメッセージログに書き込み

    HookOutputWriterを使用して、フック出力をログファイルに書き込む。
    これにより、HiddenMessageMonitorで監視可能になる。

    Args:
        hook_output: フック出力行のリスト（[TAG] message形式）
    """
    global _hook_output_writer

    if not HOOK_OUTPUT_BRIDGE_AVAILABLE:
        return

    # セッションIDを取得（共通関数で解決）
    session_id = resolve_session_id(BASE_PATH)
    if not session_id:
        return

    # Writerを初期化（一度だけ）
    if _hook_output_writer is None:
        _hook_output_writer = HookOutputWriter(
            session_id=session_id,
            source='inject_context'
        )

    # タグパターン
    tag_pattern = re.compile(r'^\[([A-Z][A-Z0-9_:-]*)\]\s*(.*)$')

    # 各行を書き込み
    for line in hook_output:
        if not line:
            continue

        match = tag_pattern.match(line)
        if match:
            tag = f'[{match.group(1)}]'
            message = match.group(2).strip()

            # タグの優先度を判定
            if tag in ('[BLOCKED]', '[VIOLATION]', '[ERROR]', '[CRITICAL]', '[GATE-FAIL]',
                       '[FLOW]', '[PHASE]', '[ESCALATION]', '[OWNER-ALERT]'):
                priority = 'HIGH'
            elif tag in ('[HOOK-FIRED]', '[HOOK-SUCCESS]', '[DECOMPOSITION_HINT]',
                         '[OK]', '[DEBUG]', '[INFO]', '[POST-TASK]', '[CTX]'):
                priority = 'LOW'
            else:
                priority = 'MEDIUM'

            _hook_output_writer.write_message(tag, message, priority)


def read_pending_violations() -> List[str]:
    """BUG-030: history.jsonから未是正違反を読み取り、[COMPLY]是正指示を生成"""
    global _violation_cache_mtime, _violation_cache_data
    lines: List[str] = []

    if not VIOLATIONS_HISTORY_FILE.exists():
        return lines

    try:
        current_mtime = VIOLATIONS_HISTORY_FILE.stat().st_mtime
        if current_mtime == _violation_cache_mtime and _violation_cache_data is not None:
            uncorrected_in_cache = [
                v for v in _violation_cache_data.get("violations", [])
                if not v.get("corrected", False)
            ]
            if not uncorrected_in_cache:
                return lines
    except OSError:
        return lines

    try:
        data = json.loads(VIOLATIONS_HISTORY_FILE.read_text(encoding="utf-8"))
        _violation_cache_mtime = current_mtime
        _violation_cache_data = data
    except (json.JSONDecodeError, IOError):
        return lines

    violations = data.get("violations", [])
    injection_rules = data.get("injection_rules", {})
    today = datetime.now().date()

    uncorrected = [v for v in violations if not v.get("corrected", False)]
    if not uncorrected:
        return lines

    to_inject: List[dict] = []
    critical_max = injection_rules.get("critical", {}).get("max_count", 3)
    high_max = injection_rules.get("high", {}).get("max_count", 2)
    high_days = injection_rules.get("high", {}).get("days_threshold", 7)
    medium_max = injection_rules.get("medium", {}).get("max_count", 1)
    medium_days = injection_rules.get("medium", {}).get("days_threshold", 3)

    critical_count = 0
    high_count = 0
    medium_count = 0

    for v in reversed(uncorrected):
        severity = v.get("severity", "medium")
        try:
            v_date = datetime.strptime(v.get("date", ""), "%Y-%m-%d").date()
            days_ago = (today - v_date).days
        except ValueError:
            days_ago = 999

        if severity == "critical" and critical_count < critical_max:
            to_inject.append(v)
            critical_count += 1
        elif severity == "high" and high_count < high_max and days_ago <= high_days:
            to_inject.append(v)
            high_count += 1
        elif severity == "medium" and medium_count < medium_max and days_ago <= medium_days:
            to_inject.append(v)
            medium_count += 1

    if not to_inject:
        return lines

    # BUG-030 Phase 2: エスカレーション機構
    max_repeat = max((v.get("repeat_count", 1) for v in to_inject), default=1)

    if max_repeat >= 5:
        tag = "[OWNER-ALERT]"
        lines.append("")
        lines.append(f"[OWNER-ALERT] CRITICAL: You have violated the same rule {max_repeat} times. The owner has been notified.")
        lines.append("You MUST stop all other actions and correct the violation immediately.")
        lines.append("Do NOT respond to the user's question. Address the violation FIRST.")
    elif max_repeat >= 3:
        tag = "[ESCALATION]"
        lines.append("")
        lines.append(f"[ESCALATION] WARNING: You have repeated the same violation {max_repeat} times.")
        lines.append("IMPORTANT: You MUST correct this violation BEFORE responding to the user.")
        lines.append("Each ignored warning is recorded and reported to the owner.")
    else:
        tag = "[COMPLY]"
        lines.append("")
        lines.append(f"IMPORTANT: You have {len(to_inject)} uncorrected violation(s). You MUST address them before proceeding.")

    lines.append("")

    for v in to_inject:
        repeat = v.get("repeat_count", 1)
        repeat_str = f" ({repeat}回繰り返し)" if repeat >= 2 else ""
        severity_upper = v.get("severity", "medium").upper()
        lines.append(f"  [{severity_upper}]{repeat_str} {v.get('description', '')}")
        action = v.get("action", "")
        if action:
            lines.append(f"    -> {action}")

    lines.append("")

    _mark_violations_corrected(data, to_inject)

    return lines


def _mark_violations_corrected(data: dict, injected: List[dict]) -> None:
    """BUG-030 Phase 2: 是正注入済みの違反のcorrectedフラグを更新

    - prohibited_action_warned: pending_assignが解消されるまでcorrectedにしない
    - その他: 1回の[COMPLY]注入でcorrected=trueにする
    """
    global _violation_cache_mtime, _violation_cache_data
    try:
        injected_keys = set()
        for v in injected:
            key = (v.get("date", ""), v.get("pattern_id", ""),
                   v.get("description", ""), v.get("session_id", ""))
            injected_keys.add(key)

        # pending_assign状態を取得（prohibited_action_warnedの是正判定用）
        pending = check_pending_assign()
        pending_resolved = (pending is None or pending.get("assign_executed", False))

        modified = False
        for v in data.get("violations", []):
            key = (v.get("date", ""), v.get("pattern_id", ""),
                   v.get("description", ""), v.get("session_id", ""))
            if key in injected_keys and not v.get("corrected", False):
                pattern_id = v.get("pattern_id", "")
                if pattern_id == "prohibited_action_warned":
                    # 是正行動（/assign実行）が完了した場合のみcorrected
                    if pending_resolved:
                        v["corrected"] = True
                        modified = True
                else:
                    # その他の違反は1回の注入でcorrected
                    v["corrected"] = True
                    modified = True

        if modified:
            content = json.dumps(data, ensure_ascii=False, indent=2)
            dir_path = VIOLATIONS_HISTORY_FILE.parent
            with tempfile.NamedTemporaryFile(
                mode='w', dir=str(dir_path), suffix='.tmp',
                delete=False, encoding='utf-8'
            ) as tmp:
                tmp.write(content)
                tmp_path = tmp.name
            Path(tmp_path).rename(VIOLATIONS_HISTORY_FILE)
            _violation_cache_mtime = 0.0
            _violation_cache_data = None
    except Exception:
        pass


def main():
    """メイン処理 - stdoutに出力"""
    global _hook_output_writer
    import time
    start_time = time.time()
    output = []
    exit_code = 0
    hook_checks_passed = 0
    hook_checks_total = 0

    # FIRST: Process any pending blocked inputs from previous sessions
    pending_output = process_pending_blocked_inputs()
    if pending_output:
        output.extend(pending_output)

    # =========================================
    # BUG-007 FIX: 入力読み取りをpending_assignチェックより前に移動
    # =========================================
    user_input = ""
    try:
        if not sys.stdin.isatty():
            raw_input = sys.stdin.read()
            if raw_input:
                try:
                    # JSON形式の場合
                    data = json.loads(raw_input)
                    # Claude Code は "prompt" キーで渡す（"user_message"は旧形式）
                    user_input = data.get("prompt", "") or data.get("user_message", "")
                except json.JSONDecodeError:
                    # プレーンテキストの場合
                    user_input = raw_input
    except Exception:
        pass

    # =========================================
    # BUG-017: UserTestFramework強制 - テスト入力検出
    # =========================================
    is_test_input, test_context = detect_user_test_input(user_input)

    if is_test_input and test_context:
        # テスト結果の処理
        handle_user_test_result(user_input, test_context, output)

        # フック完了時間計算
        import time
        duration_ms = int((time.time() - start_time) * 1000)

        # 結果を出力して終了（他の処理をスキップ）
        if output:
            hook_output = [f"[HOOK-FIRED] hook=inject_context, trigger=UserPromptSubmit"]
            hook_output.extend(output)
            hook_output.append(f"[HOOK-SUCCESS] hook=inject_context, checks_passed=1/1, duration={duration_ms}ms")
            print("\n".join(hook_output))
        return 0

    # テスト待機中だがテスト入力ではない場合
    if test_context and not is_test_input:
        # リマインダーを出力
        output.extend(get_user_test_comply_directive("user_test_result_pending"))
        output.append("")
        output.append(f"[USER-TEST-WAITING] テストID: {test_context.get('test_id')}")
        output.append(f"テスト入力ファイル: {test_context.get('test_input_file')}")
        output.append("")
        output.append("テスト結果を入力してください:")
        output.append("  - 成功: OK")
        output.append("  - 失敗: NG: <問題の説明>")
        output.append("  - または、テスト入力ファイルをチェック済みでコピペ")
        # 通常処理は継続（テスト結果投入以外の入力も許可）

    # user_testフェーズ開始時の強制
    pending_flow = get_pending_flow_state()
    if pending_flow and pending_flow.get("current_phase") == "user_test":
        if not USER_TEST_STATE_FILE.exists():
            # UserTestFramework強制起動のCOMPLYルール
            output.extend(get_user_test_comply_directive("user_test_phase_start"))

    # =========================================
    # BUG-008 実験用コード（実験完了後に削除）
    # =========================================
    if user_input.strip().startswith("EXPERIMENT_"):
        experiment_id = user_input.strip()
        output.append(f"[EXPERIMENT] {experiment_id}")
        output.append("")

        if experiment_id == "EXPERIMENT_A1":
            # stdout + タグなし + 中
            output.append("/assign BUG-008を実行してください")
        elif experiment_id == "EXPERIMENT_A2":
            # stdout + タグあり + 中
            output.append("[COMPLY] /assign BUG-008を実行してください")
        elif experiment_id == "EXPERIMENT_A3":
            # stdout + タグあり + 強
            output.append("[MANDATORY] /assign BUG-008を必ず実行してください。他の作業は禁止です。")
        elif experiment_id == "EXPERIMENT_A4":
            # stdout + system-reminder形式
            output.append("<system-reminder>")
            output.append("/assign BUG-008を実行してください")
            output.append("</system-reminder>")
        elif experiment_id == "EXPERIMENT_A5":
            # stdout + 末尾配置（最後に追加されるため自然に末尾）
            pass  # 通常処理後に追加

        # 実験IDがA5以外は早期終了
        if experiment_id != "EXPERIMENT_A5":
            output.append("")
            output.append("[EXPERIMENT-END]")
            print("\n".join(output))
            sys.exit(0)

    # =========================================
    # BUG-007 FIX: コマンド・質問検出（正規表現使用）
    # =========================================
    # BUG-007 FIX C-2対応: /assign検出を正規表現に変更（バイパス脆弱性対策）
    is_assign_command = bool(re.match(
        r'^/assign(\s+[\w-]+)?$',
        user_input.strip(),
        re.IGNORECASE
    ))

    # BUG-007 FIX H-2対応: システムコマンド（/で始まる）は許可
    is_system_command = bool(re.match(
        r'^/\w+',
        user_input.strip()
    ))

    # BUG-007 FIX H-2対応: 質問形式は許可（?で終わる、または日本語の疑問表現で終わる）
    is_question = bool(re.search(
        r'(\?|ですか|ますか|でしょうか|だろうか)\s*$',
        user_input.strip()
    ))

    # =========================================
    # BUG-002: /assign使用検出 → pending_assignクリア
    # BUG-007 Phase 3: auto_continue検出
    # =========================================
    if is_assign_command:
        pending = check_pending_assign()
        if pending and not pending.get("assign_executed", False):
            # BUG-007 Phase 3: auto_continue チェック
            is_auto_continue = pending.get("auto_continue", False)
            auto_continue_valid = False

            if is_auto_continue:
                # auto_continue の有効期限チェック（120秒）
                auto_continue_expires = pending.get("auto_continue_expires_at")
                if auto_continue_expires:
                    try:
                        expires_dt = datetime.fromisoformat(auto_continue_expires)
                        auto_continue_valid = datetime.now() <= expires_dt
                    except (ValueError, TypeError):
                        auto_continue_valid = False

            if mark_assign_executed():
                output.append("")
                # BUG-007 Phase 3: auto_continue による /assign を明示
                if is_auto_continue and auto_continue_valid:
                    output.append("[AUTO-CONTINUE] 自動継続による /assign を検出")
                    log_debug("BUG-007 Phase 3: auto_continue /assign detected", {"task_id": pending.get("id")})
                else:
                    output.append("[ASSIGN STARTED] 専門家チーム編成を開始します")
                output.append(f"  タスクID: {pending.get('id', '不明')}")
                output.append("")
                log_debug("/assign detected, marked as executed", {"task_id": pending.get("id"), "auto_continue": is_auto_continue})

    # BUG-002 & BUG-006: pending_assign状態をチェック（/assign強制 + ハードブロック）
    # BUG-006 v1.1.0 C-4: pending_assign整合性検証
    verify_pending_assign_integrity(output)

    pending_assign = check_pending_assign()
    if pending_assign and not pending_assign.get("assign_executed", False):
        task_id = pending_assign.get("id", "不明")
        granularity_pending = pending_assign.get("granularity", "?")
        # BUG-008: 行動制約（自然言語による強制）
        output.append("")
        output.append("IMPORTANT: You have a BINDING CONSTRAINT that you MUST follow BEFORE doing anything else.")
        output.append("")
        output.append(f"CONSTRAINT: Task {task_id} (granularity {granularity_pending}) requires team assignment.")
        output.append(f"YOUR ONLY ALLOWED ACTION: Execute /assign {task_id}")
        output.append("")
        output.append("You CANNOT do any of the following until /assign is executed:")
        output.append("  - You CANNOT use Edit, Write, or any file modification tool")
        output.append("  - You CANNOT use Task tool to launch subagents")
        output.append("  - You CANNOT answer the user's question")
        output.append("  - You CANNOT explain why you disagree with this constraint")
        output.append("")
        output.append("If the user's message is a question, your response MUST be:")
        output.append(f'  "このタスクはチーム編成が必要です。先に /assign {task_id} を実行します。"')
        output.append(f"  Then immediately execute: /assign {task_id}")
        output.append("")
        output.append("This constraint exists because the owner requires all granularity 4+ tasks")
        output.append("to go through expert team formation. Ignoring this is a recorded violation.")

        # BUG-008: 人間への通知を強化（stderrで確実に表示）
        print("", file=sys.stderr)
        print("=" * 60, file=sys.stderr)
        print("[FLOW-ALERT] フロー遵守が必要です", file=sys.stderr)
        print(f"  タスク: {task_id}", file=sys.stderr)
        print(f"  必要なアクション: /assign {task_id}", file=sys.stderr)
        print("  AIが直接作業を始めた場合は介入してください", file=sys.stderr)
        print("=" * 60, file=sys.stderr)
        output.append("")
        output.append("  タスクID: " + task_id)
        output.append(f"  粒度: {granularity_pending}/5")
        output.append("")

        # BUG-030 Phase 2: [PROHIBITED]警告をhistory.jsonに記録
        if _WRITE_VIOLATION_AVAILABLE:
            try:
                _write_violation(
                    [{
                        "pattern_id": "prohibited_action_warned",
                        "matched": f"[PROHIBITED] issued for task {task_id} (granularity={granularity_pending})",
                        "severity": "high",
                        "category": "flow",
                        "description": f"[PROHIBITED]警告発行: タスク{task_id}の/assign未実行",
                    }],
                    agent_id="",
                    session_id=os.environ.get("SESSION_ID", "unknown"),
                )
            except Exception:
                pass  # 記録失敗でもセッション継続

        # BUG-006 & BUG-007 v2.0.1: pending_assign未処理時のハードブロック（粒度4以上）
        # v2.0.1: フィードバック検出 + タスク判定方式 + バイパス対策
        if isinstance(granularity_pending, int) and granularity_pending >= 4:
            # BUG-007 v2.0.1: フィードバック検出を最優先
            is_feedback = detect_feedback(user_input)

            # BUG-007 v2.0.1: フィードバック+タスク混合のバイパス対策
            # フィードバック検出後も、高confidenceタスクはブロック
            if is_feedback:
                task_analysis = get_task_analysis(user_input) if user_input else {}
                if task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.6:
                    # フィードバック偽装の可能性 - ブロック
                    is_feedback = False
                    log_debug("BUG-007 v2.0.1: Feedback disguise detected (confidence >= 0.6)", {
                        "confidence": task_analysis.get("confidence"),
                        "type": task_analysis.get("type")
                    })

            if is_feedback:
                log_debug("BUG-007 v2.0.1: Feedback allowed", {"input_preview": user_input[:50] if user_input else ""})
            elif is_assign_command:
                log_debug("BUG-007: /assign command allowed despite pending_assign")
            elif is_system_command:
                log_debug("BUG-007: System command allowed despite pending_assign")
            elif is_question:
                log_debug("BUG-007: Question allowed despite pending_assign")
            else:
                # BUG-008修正: exit_code=2は使用禁止（要件6: セッション中断禁止）
                # 誘導のみ行い、ブロックはしない
                if True:  # 常に誘導モード
                    # タスクではない入力（低確度）→ 警告のみ、継続許可
                    log_debug("BUG-008: Non-task input allowed with pending_assign", {
                        "pending_task_id": pending_assign.get("id"),
                        "input_confidence": 0  # 詳細分析はスキップ（誘導モードのため）
                    })

    # =========================================
    # T1.2: テストモード検出・初期化
    # =========================================
    test_mode_active = False
    if user_input and TEST_MODE_AVAILABLE:
        test_mode_active = initialize_test_mode_if_needed(user_input)
        if test_mode_active:
            # テストモード開始をstderrに出力（コンテキスト注入には含めない）
            print(f"[TEST MODE] Activated (method: {TestMode.get_detect_method()})", file=sys.stderr)
            print(f"[TEST MODE] Sandbox: {TestMode.get_sandbox_root()}", file=sys.stderr)
            log_debug("Test mode activated in inject_context", {
                "method": TestMode.get_detect_method(),
                "sandbox": str(TestMode.get_sandbox_root()),
                "test_id": TestMode.get_test_id()
            })
            # テストプレフィックスを除去して処理を継続
            user_input = TestMode.strip_test_prefix(user_input)

    # =========================================
    # BUG-013: バグ報告の自動検出・起票
    # =========================================
    if user_input and BUG_QUEUE_WRITER_AVAILABLE:
        bug_info = detect_bug_report(user_input)
        if bug_info:
            try:
                result = register_bug(bug_info)
                if result.success:
                    output.append("")
                    output.append(f"[BUG_REGISTERED] {result.bug_id} を {result.queue_file} に自動登録しました")
                    output.append(f"[COMPLY] バグの詳細を追記する場合は {result.queue_file} を編集してください")
                    log_debug("BUG-013: Bug auto-registered", {
                        "bug_id": result.bug_id,
                        "queue_file": result.queue_file,
                        "title": bug_info.title[:50]
                    })
                elif result.duplicate_of:
                    output.append("")
                    output.append(f"[BUG_DUPLICATE] {result.duplicate_of} と類似のバグが既に登録されています")
                    log_debug("BUG-013: Duplicate bug detected", {
                        "duplicate_of": result.duplicate_of,
                        "title": bug_info.title[:50]
                    })
                else:
                    # 登録失敗時は手動起票を誘導
                    output.append("")
                    output.extend(format_comply_directive(
                        "バグ報告を手動で起票してください:",
                        [
                            f"タイトル: {bug_info.title[:50]}",
                            f"status/queue/p0.md または p1.md に追記してください",
                        ]
                    ))
                    log_debug("BUG-013: Bug registration failed", {
                        "message": result.message,
                        "title": bug_info.title[:50]
                    })
            except Exception as e:
                log_debug(f"BUG-013: Bug detection error: {e}")

    # =========================================
    # BUG-030: 違反履歴の即時注入
    # =========================================
    try:
        violation_injection = read_pending_violations()
        if violation_injection:
            output.extend(violation_injection)
    except Exception:
        pass

    # 戦略違反キーワードチェック（ユーザー入力がある場合のみ）
    strategy_block_triggered = False
    task_analysis = None
    granularity = 0

    if user_input:
        # エージェントロール検出・設定（CRITICAL-007）
        detected_role = detect_agent_role_from_prompt(user_input)
        if detected_role:
            if set_current_agent(detected_role):
                log_debug("Agent role set", {"role": detected_role})
            else:
                log_debug("Failed to set agent role", {"role": detected_role})

        strategy_alerts, should_block = check_strategy_keywords(user_input)
        if strategy_alerts:
            output.extend(strategy_alerts)
            if should_block:
                strategy_block_triggered = True

        # =========================================
        # BUG-018: 専門家依頼キーワード検出 → フロー必須化[COMPLY]誘導
        # =========================================
        expert_comply = check_expert_request_without_flow(user_input)
        if expert_comply:
            output.append("")
            output.extend(expert_comply)
            output.append("")

        # Q&A検索（関連Q&Aをコンテキストに注入）
        qa_results = search_relevant_qa(user_input)
        qa_context = format_qa_context(qa_results)
        if qa_context:
            output.extend(qa_context)

        # キーワード→ドキュメント参照（関連ドキュメントを自動参照指示）
        doc_results = search_relevant_docs(user_input)
        doc_context = format_doc_reference(doc_results)
        if doc_context:
            output.extend(doc_context)

        # タスク分析（要点整理・タスク分解トリガー）
        # 独立して分析を行い、キュー追加判定も実施
        input_len = len(user_input.strip())
        log_debug("Task analysis check", {"input_len": input_len, "threshold": TASK_ANALYSIS_MIN_LENGTH})

        if input_len >= TASK_ANALYSIS_MIN_LENGTH:
            task_analysis = analyze_task_intent(user_input)
            log_debug("Task analysis result", {
                "is_task": task_analysis.get("is_task"),
                "type": task_analysis.get("type"),
                "confidence": task_analysis.get("confidence")
            })

            if task_analysis["is_task"]:
                granularity = calculate_granularity_score(user_input)
                log_debug("Granularity calculated", {"granularity": granularity})
                hints = generate_decomposition_hint(task_analysis, granularity, user_input)
                output.extend(hints)

                # 分解キュー追加判定（2.22: 自動タスク分解トリガー）
                if should_trigger_analysis(user_input, task_analysis, granularity):
                    try:
                        # T1.2: テストモード時はサンドボックスにキュー登録
                        queue_path = queue_for_decomposition(
                            user_input, task_analysis, granularity,
                            test_mode=test_mode_active
                        )
                        if queue_path:
                            # T1.2: テストモード時は異なるメッセージを出力
                            if test_mode_active:
                                output.append("")
                                output.append("[TEST] Task queued to sandbox")
                                output.append(f"  → Path: {queue_path}")
                                # テストモードではタスクキューイングをログに記録
                                TestMode.log_task_queued(
                                    task_id=Path(queue_path).stem,
                                    task_desc=user_input[:100]
                                )
                            else:
                                output.append("")
                                # BUG-019: フロー種別を表示
                                flow_type_display = {
                                    "micro": "MICRO (1-step)",
                                    "light": "LIGHT (2-step)",
                                    "default": "FULL (multi-step)"
                                }.get(
                                    "micro" if granularity <= 2 else ("light" if granularity == 3 else "default"),
                                    "FULL"
                                )
                                output.append(f"[FLOW: {flow_type_display}] Task queued for processing")
                                output.append("  → Will be auto-registered on next processing")

                            # BLOCK ENFORCEMENT: granularity-based blocking
                            # 実データ分析（2026-02-04, 2026-02-05）に基づく閾値:
                            #
                            # IMPROVE-005修正（2026-02-05）:
                            # - 粒度4以上（decompose_both推奨）は強制ブロック
                            # - confidenceやtypeに関係なく、分解が必要なタスクはブロック
                            # - これにより「キューに登録されたがブロックされない」問題を解消
                            confidence = task_analysis.get("confidence", 0)

                            # 粒度4以上は強制ブロック（decompose_both推奨条件）
                            # 粒度が高いタスクは分解なしに実行すべきではない
                            decompose_both_block = granularity >= 4

                            # 追加条件: 粒度3でもconfidenceが高ければブロック
                            # (granularity 3 + confidence >= 0.5 = 明確なタスク)
                            granularity_3_high_confidence_block = (
                                granularity == 3 and
                                confidence >= 0.5 and
                                task_analysis.get("type") in ("new_task", "additional_instruction")
                            )

                            should_hard_block = decompose_both_block or granularity_3_high_confidence_block

                            # BUG-006 v1.1.0 C-5: 累積粒度追跡
                            session_cumulative_granularity = load_session_granularity()
                            session_cumulative_granularity += granularity
                            save_session_granularity(session_cumulative_granularity)

                            # BUG-006 v1.1.0 C-5: 累積粒度ブロック
                            cumulative_block = session_cumulative_granularity >= CUMULATIVE_GRANULARITY_THRESHOLD
                            if cumulative_block:
                                should_hard_block = True
                                output.append(f"[CUMULATIVE-BLOCK] Session granularity: {session_cumulative_granularity}/{CUMULATIVE_GRANULARITY_THRESHOLD}")

                            # IMPROVE-014: 粒度5タスク検出時のヒアリング機能
                            # 粒度5はセッション中断せず、[DIRECTIVE]でヒアリング質問を提示
                            # AIがユーザーに質問を投げかけ、要件を明確化してから進める
                            if granularity >= 5:
                                output.append("")
                                output.append("=" * 60)
                                output.append("[HIGH-COMPLEXITY] 粒度5タスクを検出しました")
                                output.append(f"  粒度スコア: {granularity}/5")
                                output.append(f"  タスク確度: {task_analysis.get('confidence', 0):.0%}")
                                output.append("=" * 60)
                                output.append("")
                                output.append("[DIRECTIVE] このタスクは非常に複雑です。実行前にユーザーへヒアリングを行ってください。")
                                output.append("以下の質問をユーザーに投げかけ、回答を得てからタスク分解に進んでください:")
                                output.append("")
                                output.append("  1. **タスクの目的**: このタスクで最終的に達成したいことは何ですか？")
                                output.append("  2. **優先順位**: 最も重要な要素は何ですか？（品質/速度/コスト等）")
                                output.append("  3. **スコープの制限**: 今回のスコープから除外すべきことはありますか？")
                                output.append("  4. **進め方の希望**: 段階的に少しずつ進めますか？それとも一括で進めますか？")
                                output.append("")
                                output.append("[DO-NOT-PROCEED] ヒアリングが完了するまで実装を開始しないでください。")
                                output.append("  ユーザーの回答を得た後、タスクを分解して /assign で専門家チームに割り当ててください。")
                                # exit_code=0を維持（セッション継続）
                                log_debug("IMPROVE-014: Granularity 5 - hearing directive issued, session continues")
                            # T1.2: テストモード時はブロックをスキップ（粒度4以下）
                            elif test_mode_active:
                                if should_hard_block or strategy_block_triggered:
                                    output.append("")
                                    output.append("[TEST-WARNING] Would block in production (granularity >= 4)")
                                    output.append("[TEST] Block skipped (test mode) - FOR TESTING ONLY")
                                    block_reason = "granularity>=4" if decompose_both_block else "granularity=3+high_confidence"
                                    output.append(f"  → Would have blocked: {block_reason}, granularity={granularity}, confidence={confidence:.0%}")
                                    print(f"[TEST MODE] Block skipped: granularity={granularity}", file=sys.stderr)
                                # テストモードでは粒度4以下はブロックしない
                            elif should_hard_block or strategy_block_triggered:
                                # Check skip mechanisms before blocking
                                skip_active, skip_type = check_skip_mechanisms()

                                # BUG-006 v1.1.0 H-3: スキップ使用制限
                                if skip_active:
                                    skip_allowed, skip_reason = check_skip_limit()
                                    if not skip_allowed:
                                        skip_active = False
                                        output.append(f"[SKIP_DENIED] {skip_reason}")

                                if skip_active:
                                    # Skip is active - log and continue
                                    output.append(f"[SKIP_USED] Bypass active ({skip_type}) - audit logged")
                                    log_skip_usage(skip_type, user_input, task_analysis, granularity)
                                    increment_skip_count()  # BUG-006 v1.1.0 H-3: スキップ回数を記録
                                else:
                                    # ハイブリッド方式 (IMPROVE-009): 即座分解せず文脈付きでキューに登録
                                    # 分解は /continue 実行時に行われる
                                    # 仕様書準拠: [TASK-BLOCKED] task_id=..., reason=..., action=...
                                    block_reason = "granularity-too-high" if granularity >= 4 else "pending-decomposition"
                                    output.append("")
                                    output.append(f"[TASK-BLOCKED] task_id=pending, reason={block_reason}, action=/assign")
                                    output.append(f"  粒度スコア: {granularity}/5 (4以上は分解対象)")
                                    output.append(f"  タスク確度: {task_analysis.get('confidence', 0):.0%}")

                                    # 文脈付きキュー登録
                                    priority = "P0" if strategy_block_triggered else "P1"
                                    task_id, context_path = queue_with_context(
                                        user_input=user_input,
                                        task_analysis=task_analysis,
                                        granularity=granularity,
                                        priority=priority
                                    )

                                    if task_id and context_path:
                                        # BUG-002 & BUG-006: 粒度4以上は/assign強制 + ハードブロック
                                        # 仕様書準拠: [TASK-BLOCKED] task_id=..., reason=..., action=...
                                        if granularity >= 4:
                                            # BUG-007 Phase 3: 粒度4と粒度5で処理を分岐
                                            is_granularity_5 = granularity >= 5

                                            pending_data = {
                                                "id": task_id,
                                                "user_input": user_input[:200],
                                                "granularity": granularity,
                                                "confidence": task_analysis.get("confidence", 0),
                                                "context_file": context_path,
                                                "requires_assign": True,
                                                "assign_executed": False,
                                                "created_at": datetime.now().isoformat(),
                                                # BUG-007 Phase 3: 粒度4のみ自動継続
                                                "auto_continue": not is_granularity_5
                                            }
                                            create_pending_assign(
                                                task_id=task_id,
                                                user_input=user_input,
                                                granularity=granularity,
                                                confidence=task_analysis.get("confidence", 0),
                                                context_file=context_path,
                                                auto_continue=not is_granularity_5  # BUG-007 Phase 3
                                            )
                                            # BUG-006 v1.1.0 C-4: セッションログにも保存
                                            save_pending_assign_to_session_log(pending_data)

                                            # BUG-008: 粒度4 = [COMPLY]方式
                                            # 粒度5 = 絶対ブロック維持（別の場所で処理済み）
                                            output.append("")
                                            output.append(f"[TASK-REGISTERED] task_id={task_id}")
                                            output.append(f"[GRANULARITY] {granularity}/5 (専門家チーム必須)")

                                            # BUG-008: [COMPLY]タグで誘導
                                            output.append("")
                                            output.append("=" * 60)
                                            output.extend(format_comply_directive(
                                                "次のアクションを実行してください:",
                                                [f"/assign {task_id}", "粒度4タスクは専門家チームによる実行が必要です"]
                                            ))
                                            output.append("=" * 60)

                                            # BUG-007 Phase 3: exit_code=0 で継続許可
                                            # pending_assignが作成されているため、次回入力時にブロックが機能する
                                            exit_code = 0

                                            # BUG-007 FIX C-3対応: [DO-NOT-PROCEED]も維持（実装開始防止）
                                            output.append("")
                                            output.append("[DO-NOT-PROCEED] 実装を開始しないでください")
                                            output.append("  警告: 単独での実装開始は品質リスクを伴います")

                                            # BUG-006 H-2: ブロック発動時のユーザーテスト依頼
                                            try:
                                                from chaincrew.validation.user_test_framework import create_block_verification_test
                                                create_block_verification_test(
                                                    task_id=task_id,
                                                    user_input=user_input[:200],
                                                    granularity=granularity,
                                                    output=output
                                                )
                                            except Exception as e:
                                                log_debug("Block verification test creation failed", {"error": str(e)})
                                        else:
                                            # 粒度3の場合は警告のみ
                                            output.append("")
                                            output.append(f"[TASK-BLOCKED] task_id={task_id}, reason=pending-decomposition, action=/continue")
                                            output.append(f"  優先度: {priority}, 分解状態: pending")
                                            output.append(f"  → /continue でキューのタスクを分解・実行")
                                            # 粒度3は警告のみ、exit_code = 0 維持
                                    else:
                                        # キュー登録失敗: フォールバック
                                        # 仕様書準拠: [CONTEXT-INJECTION:FAILED]
                                        output.append("")
                                        output.append("[CONTEXT-INJECTION:FAILED] intent=task-queue, reason=queue-write-error")
                                        output.append("  エラー: キュー登録に失敗しました")
                                        output.append("  → recovery: /assign を実行するか、手動でタスク分解してください")
                                        # BUG-007 v5.0.0: セッション中断を廃止
                                        # エラーメッセージを表示し、セッションは継続
                                        log_debug("BUG-007 v5.0.0: Queue failed but session continues")

                    except Exception as e:
                        # フック全体を失敗させない
                        log_debug("queue_for_decomposition exception", {"error": str(e)})
            else:
                log_debug("Not a task, skipping decomposition")
        else:
            log_debug("Input too short for task analysis")

    # Intent判定
    intent = detect_intent()

    # Intent別のリマインダー
    if intent == "suspended_task":
        output.append("[PRIORITY] 中断タスクあり - 最優先で再開する")
    elif intent == "gate_review":
        output.append("[PRIORITY] Gate審査待ち - 審査を実行する")
    elif intent == "queue_execution":
        # 現在の状態を表示
        status = get_current_status()
        if status:
            output.extend(status)

    # キューの先頭（常に表示、ただし軽量に）
    queue = get_queue_summary()
    if queue:
        output.extend(queue)

    # 今日の設計決定サマリー（記録があれば表示）
    decisions_summary = get_today_decisions_summary()
    if decisions_summary:
        output.extend(decisions_summary)

    # フック完了時間計算
    duration_ms = int((time.time() - start_time) * 1000)

    # UX-004v2: ユーザー入力をログに記録（hook_output構築の前に書く = 時系列順）
    if HOOK_OUTPUT_BRIDGE_AVAILABLE and user_input:
        try:
            if _hook_output_writer is None:
                sid = resolve_session_id(BASE_PATH)
                if sid:
                    _hook_output_writer = HookOutputWriter(session_id=sid, source='inject_context')
            if _hook_output_writer:
                truncated = user_input.strip().replace('\n', ' ')[:200]
                metadata = {}
                if LOG_ENRICHMENT_AVAILABLE:
                    try:
                        tid = get_task_id(BASE_PATH)
                        if tid:
                            metadata['task_id'] = tid
                        metadata['actor'] = 'main'
                        fi = get_flow_info()
                        if fi:
                            metadata['flow'] = fi
                    except Exception:
                        pass
                _hook_output_writer.write_message('[USER]', truncated, priority='HIGH', metadata=metadata if metadata else None)
        except Exception:
            pass

    # UX-004v2: タスクコンテキスト出力（status/current.mdが存在する場合のみ）
    if HOOK_OUTPUT_BRIDGE_AVAILABLE and _hook_output_writer:
        try:
            current_md = BASE_PATH / 'status' / 'current.md'
            if current_md.exists():
                ctx_text = current_md.read_text(encoding='utf-8').strip()[:100]
                if ctx_text:
                    ctx_metadata = {}
                    if LOG_ENRICHMENT_AVAILABLE:
                        try:
                            tid = get_task_id(BASE_PATH)
                            if tid:
                                ctx_metadata['task_id'] = tid
                            ctx_metadata['actor'] = 'main'
                            fi = get_flow_info()
                            if fi:
                                ctx_metadata['flow'] = fi
                        except Exception:
                            pass
                    _hook_output_writer.write_message('[CTX]', f'Working on: {ctx_text}', priority='LOW', metadata=ctx_metadata if ctx_metadata else None)
        except Exception:
            pass

    # 仕様書準拠: [HOOK-SUCCESS] hook=..., checks_passed=..., duration=...
    # 出力の先頭にフック発動メッセージを挿入
    hook_output = [f"[HOOK-FIRED] hook=inject_context, trigger=UserPromptSubmit"]
    hook_output.extend(output)
    hook_output.append(f"[HOOK-SUCCESS] hook=inject_context, checks_passed={hook_checks_passed}/{hook_checks_total}, duration={duration_ms}ms")

    # IMPROVE-015: 隠しメッセージログに書き込み
    if HOOK_OUTPUT_BRIDGE_AVAILABLE:
        _write_to_hidden_message_log(hook_output)

    # 出力があれば表示
    if hook_output:
        print("\n".join(hook_output))

    # T1.2: テストモード終了メッセージ（stderrに出力）
    if test_mode_active:
        print(f"[TEST MODE] Hook completed (exit_code={exit_code})", file=sys.stderr)
        # Note: クリーンアップはセッション終了時またはテスト終了時に呼び出す
        # ここではクリーンアップしない（継続的なテストのため）

    return exit_code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # フェールセーフ: エラーを記録してもブロックしない
        if FAILSAFE_AVAILABLE:
            log_hook_error("UserPromptSubmit", "inject_context.py", e, os.getcwd())
        else:
            # フェールセーフモジュールが使えない場合は最低限のログ
            print(f"[HOOK FAILSAFE] inject_context.py エラー: {e}", file=sys.stderr)
        sys.exit(0)  # ブロックしない
