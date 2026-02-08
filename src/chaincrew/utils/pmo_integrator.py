"""
ChainCrew v3.8.2 - タスク分解専門家連携

v3.8.2修正（2026-01-13）:
- content_contains条件の生成ロジックを修正
- 問題: ファイル作成タスクでcontent_contains条件が出力に一致せず失敗
- 修正: ファイル作成タスクはfile_exists条件のみで判定
- 追加: content_containsは明示的に「含む」「存在」がない場合のみ追加

v3.7.2更新（2026-01-12）:
- subtasks_to_configs()でfile_exists条件を自動追加
- コピペディレクトリ作成タスクで必須5ファイルの存在チェック追加
- Vol.5問題（不完全なのに成功判定）の修正

v3.4更新（2026-01-12）:
- チーム別タスク分解専門家を使用
- ドメイン検出によるルーティング
- ルールベース判定を廃止
"""

import json
import re
from typing import List, Optional, TYPE_CHECKING

from .constants import BASE_PATH
from .models import SubTask

if TYPE_CHECKING:
    from chaincrew.agents.agent_runner import AgentRunner


# チーム別タスク分解専門家マッピング
DOMAIN_DECOMPOSERS = {
    "exec": "exec-task-decomposer",           # 経営レイヤー
    "market-intel": "market-intel-task-decomposer",  # マーケットインテリジェンス部
    "product": "product-task-decomposer",     # プロジェクト企画部
    "content": "content-task-decomposer",     # コンテンツ制作部
    "marketing": "marketing-task-decomposer", # マーケティング部
    "sales": "sales-task-decomposer",         # デリバリー部
    "operations": "operations-task-decomposer", # オペレーション部
    "analytics": "analytics-task-decomposer", # データ分析部
    "qa": "qa-task-decomposer",               # 品質管理部
    "knowledge": "knowledge-task-decomposer", # ナレッジマネジメント部
    "pmo": "pmo-task",                        # PMO（既存）
}

# ドメイン検出用キーワード
DOMAIN_KEYWORDS = {
    "exec": ["経営", "戦略", "CEO", "CFO", "CMO", "CPO", "CSO", "投資", "撤退", "参入"],
    "market-intel": ["市場調査", "競合分析", "トレンド", "ニッチ", "リサーチ"],
    "product": ["プロジェクト企画", "プロジェクト設計", "プロダクト", "価格設定", "バンドル"],
    "content": ["記事", "コンテンツ", "執筆", "LP", "コピー", "原稿", "ブログ", "動画", "サムネイル", "デザイン"],
    "marketing": ["広告", "SEO", "集客", "外部プラットフォーム", "メール配信", "キャンペーン", "リターゲティング"],
    "sales": ["公開", "デリバリー", "ワークフロー", "CV", "成長戦略", "オファー", "ローンチ"],
    "operations": ["自動化", "ツール", "プロセス", "オペレーション", "システム構築"],
    "analytics": ["分析", "ダッシュボード", "KPI", "顧客分析", "データ"],
    "qa": ["品質", "QA", "チェック", "検証", "テスト", "監査", "レビュー"],
    "knowledge": ["ナレッジ", "SOP", "テンプレート", "ベストプラクティス", "マニュアル"],
}


class PMOTaskIntegrator:
    """
    タスク分解専門家との連携

    v3.4更新:
    - チーム別タスク分解専門家を使用
    - タスクのドメインを検出し、適切な専門家にルーティング
    """

    def __init__(self, base_path=None):
        self.base_path = base_path or BASE_PATH
        # 遅延インポートで循環インポートを回避
        from chaincrew.agents.agent_runner import AgentRunner
        self.agent_runner = AgentRunner(self.base_path)

    def _detect_domain(self, task: str) -> str:
        """
        タスクのドメインを検出

        Args:
            task: タスク内容

        Returns:
            str: ドメイン名（マッチしなければ "pmo"）
        """
        task_lower = task.lower()

        # キーワードマッチング（最も多くマッチしたドメインを選択）
        domain_scores = {}
        for domain, keywords in DOMAIN_KEYWORDS.items():
            score = sum(1 for kw in keywords if kw in task or kw.lower() in task_lower)
            if score > 0:
                domain_scores[domain] = score

        if domain_scores:
            # 最高スコアのドメインを返す
            return max(domain_scores, key=domain_scores.get)

        # マッチしなければPMO（汎用）
        return "pmo"

    def _get_decomposer(self, domain: str) -> str:
        """
        ドメインに対応する分解専門家を取得

        Args:
            domain: ドメイン名

        Returns:
            str: 専門家エージェント名
        """
        return DOMAIN_DECOMPOSERS.get(domain, "pmo-task")

    async def decompose(self, task: str, domain: Optional[str] = None) -> List[SubTask]:
        """
        タスク分解専門家にタスク分解を依頼

        Args:
            task: 分解対象のタスク
            domain: ドメイン名（省略時は自動検出）

        Returns:
            List[SubTask]: 分解されたサブタスク
        """
        # ドメイン検出
        if domain is None:
            domain = self._detect_domain(task)

        # 該当する専門家を取得
        decomposer = self._get_decomposer(domain)

        prompt = f"""
以下のタスクを分解してください。

【タスク】
{task}

【指示】
- 上流→下流、概念→実装の順で段階的に分解
- 各サブタスクは15-30分で完了できる粒度に
- 依存関係を明確に
- 担当エージェントを具体的に指定

【出力形式】
JSON形式で出力してください:
{{
  "subtasks": [
    {{
      "task": "サブタスク内容",
      "agent": "担当エージェント名",
      "completion_conditions": ["完了条件1", "完了条件2"],
      "dependencies": [],
      "estimated_minutes": 15
    }}
  ],
  "decomposition_level": 2,
  "domain": "{domain}"
}}
"""

        output = await self.agent_runner.run(
            agent_name=decomposer,
            task=prompt,
            context="",
            max_turns=10
        )

        return self._parse_subtasks(output)

    async def estimate_decomposition_level(self, task: str) -> int:
        """
        タスクの分解度数を推定

        v3.4: 専門家に判定を委ねる（ルールベース廃止）

        分解度数:
        1: これ以上分解不要、即実行可
        2: 分解済み、実行可
        3: 中程度、必要に応じて追加分解
        4: まだ大きい、追加分解推奨
        5: 非常に大きい、必ず追加分解

        Args:
            task: 評価対象のタスク

        Returns:
            int: 分解度数（1-5）
        """
        # ドメイン検出
        domain = self._detect_domain(task)
        decomposer = self._get_decomposer(domain)

        prompt = f"""
以下のタスクの分解度数を判定してください。

【タスク】
{task}

【分解度数の基準】
1: これ以上分解不要、即実行可（15分以内）
2: 分解済み、実行可（30分以内）
3: 中程度、必要に応じて追加分解
4: まだ大きい、追加分解推奨
5: 非常に大きい、必ず追加分解

【出力形式】
数字のみ（1-5）を出力してください。
"""

        output = await self.agent_runner.run(
            agent_name=decomposer,
            task=prompt,
            context="",
            max_turns=3  # 短く
        )

        # 数字を抽出
        match = re.search(r'[1-5]', output)
        if match:
            return int(match.group())

        # 抽出できなければデフォルト
        return 3

    def _parse_subtasks(self, output: str) -> List[SubTask]:
        """出力からサブタスクをパース"""
        # JSON部分を抽出
        json_match = re.search(r'\{[\s\S]*\}', output)
        if not json_match:
            return []

        try:
            data = json.loads(json_match.group())
            subtasks = []
            for st in data.get("subtasks", []):
                subtasks.append(SubTask(
                    task=st.get("task", ""),
                    agent=st.get("agent", ""),
                    completion_conditions=st.get("completion_conditions", []),
                    dependencies=st.get("dependencies", []),
                    estimated_minutes=st.get("estimated_minutes", 10)
                ))
            return subtasks
        except json.JSONDecodeError:
            return []

    def subtasks_to_configs(self, subtasks: List[SubTask], parent_task_id: str) -> list:
        """
        サブタスクをTaskConfigに変換

        v3.8.2: ファイル作成タスクはfile_exists条件のみで判定
        v3.7.2: ファイル作成タスクの場合、file_exists条件を自動追加

        Args:
            subtasks: サブタスクリスト
            parent_task_id: 親タスクID

        Returns:
            list: TaskConfigのリスト
        """
        from .models import TaskConfig, CompletionCondition
        import uuid

        configs = []
        for st in subtasks:
            conditions = []
            has_file_conditions = False

            # v3.7.2: ファイルパスが含まれている場合、file_exists条件を追加
            file_patterns = re.findall(r'(/[^\s]+\.(txt|md|json|py))', st.task)
            for file_path, _ in file_patterns:
                # プロジェクト相対パスを絶対パスに変換
                if file_path.startswith('/'):
                    full_path = str(self.base_path) + file_path
                else:
                    full_path = str(self.base_path / file_path)
                conditions.append(CompletionCondition(
                    description=f"ファイル存在: {file_path}",
                    check_type="file_exists",
                    params={"path": full_path}
                ))
                has_file_conditions = True

            # v3.7.2: コピペディレクトリ作成タスクの場合、必須ファイルをチェック
            copypaste_match = re.search(r'([a-z0-9\-]+)-copypaste', st.task)
            if copypaste_match and ('コピペファイル' in st.task or 'ファイル作成' in st.task or 'コピペ' in st.task):
                dir_name = copypaste_match.group(0)
                base_dir = f"/data/delivery/listings/{dir_name}"
                required_files = ['1_canva.txt', '2_title.txt', '3_free.txt', '4_paid.txt', '5_tags.txt']
                for filename in required_files:
                    full_path = str(self.base_path) + f"{base_dir}/{filename}"
                    conditions.append(CompletionCondition(
                        description=f"必須ファイル: {filename}",
                        check_type="file_exists",
                        params={"path": full_path}
                    ))
                has_file_conditions = True

            # v3.8.2: ファイル作成タスクでなければ、content_contains条件を追加
            # ファイル作成タスクはfile_existsで十分（出力にcontent_containsは不要）
            if not has_file_conditions:
                for cc in st.completion_conditions:
                    # ファイル関連の条件文字列はスキップ
                    file_related_keywords = ['存在', '作成', 'ファイル', '.txt', '.md', '.json', '.py']
                    is_file_related = any(kw in cc for kw in file_related_keywords)
                    if not is_file_related:
                        conditions.append(CompletionCondition(
                            description=cc,
                            check_type="content_contains",
                            params={"target": cc[:20]}  # 部分一致
                        ))

            configs.append(TaskConfig(
                task_id=str(uuid.uuid4())[:8],
                task=st.task,
                flow_name="content",  # デフォルト
                completion_conditions=conditions,
                decomposition_level=1,  # 分解後は1
                max_retries=2,
                parent_task_id=parent_task_id
            ))

        return configs

    def list_decomposers(self) -> dict:
        """
        利用可能なタスク分解専門家一覧

        Returns:
            dict: ドメイン→専門家のマッピング
        """
        return DOMAIN_DECOMPOSERS.copy()
