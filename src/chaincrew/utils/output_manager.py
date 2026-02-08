"""
ChainCrew v3.3 - 中間出力ファイル管理
"""

from datetime import datetime
from pathlib import Path

from .constants import OUTPUTS_PATH


class OutputFileManager:
    """
    中間出力のファイル保存

    コンテキスト逼迫対策:
    - エージェント出力をファイルに保存
    - 次のエージェントはファイル参照 or 要約を受け取る
    """

    def __init__(self, base_path: Path = None):
        self.outputs_dir = base_path / "outputs" / "tasks" if base_path else OUTPUTS_PATH
        self.outputs_dir.mkdir(parents=True, exist_ok=True)

    def save(
        self,
        task_id: str,
        agent_name: str,
        output: str
    ) -> Path:
        """
        中間出力を保存

        Args:
            task_id: タスクID
            agent_name: エージェント名
            output: エージェント出力

        Returns:
            Path: 保存先パス
        """
        task_dir = self.outputs_dir / task_id
        task_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%H%M%S")
        filename = f"{agent_name}_{timestamp}.md"
        output_path = task_dir / filename

        content = f"""# {agent_name} 出力

**タスクID:** {task_id}
**エージェント:** {agent_name}
**生成時刻:** {datetime.now().isoformat()}

---

{output}
"""
        output_path.write_text(content)
        return output_path

    def get_summary(self, task_id: str, max_chars: int = 2000) -> str:
        """
        タスクの中間出力サマリを取得

        コンテキスト逼迫対策として、
        全出力ではなく要約を返す

        Args:
            task_id: タスクID
            max_chars: 最大文字数

        Returns:
            str: 出力サマリ
        """
        task_dir = self.outputs_dir / task_id
        if not task_dir.exists():
            return ""

        outputs = []
        for f in sorted(task_dir.glob("*.md")):
            content = f.read_text()
            outputs.append(f"[{f.stem}]\n{content[:500]}...")

        summary = "\n\n".join(outputs)
        return summary[:max_chars]

    def get_latest_output(self, task_id: str) -> str:
        """
        最新の出力を取得

        Args:
            task_id: タスクID

        Returns:
            str: 最新の出力内容
        """
        task_dir = self.outputs_dir / task_id
        if not task_dir.exists():
            return ""

        files = sorted(task_dir.glob("*.md"))
        if not files:
            return ""

        return files[-1].read_text()

    def list_outputs(self, task_id: str) -> list:
        """
        出力ファイル一覧を取得

        Args:
            task_id: タスクID

        Returns:
            list: ファイルパスのリスト
        """
        task_dir = self.outputs_dir / task_id
        if not task_dir.exists():
            return []

        return sorted(task_dir.glob("*.md"))

    def mark_success(self, task_id: str) -> None:
        """タスク成功マーカーを作成"""
        task_dir = self.outputs_dir / task_id
        task_dir.mkdir(parents=True, exist_ok=True)
        success_marker = task_dir / ".success"
        success_marker.touch()

    def is_successful(self, task_id: str) -> bool:
        """タスクが成功したか確認"""
        success_marker = self.outputs_dir / task_id / ".success"
        return success_marker.exists()
