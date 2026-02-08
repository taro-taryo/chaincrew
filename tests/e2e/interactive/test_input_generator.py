#!/usr/bin/env python3
"""
Interactive E2E Test Input Generator

テストケース定義からユーザーがコピペするための入力ファイルを生成します。

Usage:
  python3 test_input_generator.py [test_case_id]
  python3 test_input_generator.py --all
  python3 test_input_generator.py --suite granularity_block
  python3 test_input_generator.py --list

Output:
  - tests/e2e/interactive/inputs/<test_id>.txt (コピペ用)
  - tests/e2e/interactive/inputs/<test_id>_instructions.md (手順書)
"""

import sys
import json
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional

# YAMLがない環境でも動作するようにフォールバック
try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CASES_DIR = Path(__file__).resolve().parent / "cases"
INPUTS_DIR = Path(__file__).resolve().parent / "inputs"


def parse_yaml_simple(content: str) -> Dict[str, Any]:
    """
    簡易YAMLパーサー（yaml未インストール時のフォールバック）

    制限:
    - ネストは2レベルまで
    - 配列は - で始まる行のみ
    - 複数行文字列は | のみ対応
    """
    result = {}
    current_key = None
    current_list = None
    in_multiline = False
    multiline_key = None
    multiline_content = []
    indent_stack = [0]

    lines = content.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i]

        # コメントをスキップ
        if line.strip().startswith('#'):
            i += 1
            continue

        # 空行
        if not line.strip():
            if in_multiline:
                multiline_content.append('')
            i += 1
            continue

        # マルチライン処理中
        if in_multiline:
            current_indent = len(line) - len(line.lstrip())
            if current_indent > indent_stack[-1] or line.strip() == '':
                multiline_content.append(line.lstrip())
                i += 1
                continue
            else:
                # マルチライン終了
                if multiline_key:
                    if current_list is not None and isinstance(current_list, list) and len(current_list) > 0:
                        current_list[-1][multiline_key] = '\n'.join(multiline_content)
                    elif current_key:
                        if current_key not in result:
                            result[current_key] = {}
                        result[current_key][multiline_key] = '\n'.join(multiline_content)
                in_multiline = False
                multiline_key = None
                multiline_content = []

        stripped = line.strip()

        # キー: 値 の形式
        if ':' in stripped and not stripped.startswith('-'):
            key, _, value = stripped.partition(':')
            key = key.strip()
            value = value.strip()

            if value == '|':
                # マルチライン開始
                in_multiline = True
                multiline_key = key
                indent_stack.append(len(line) - len(line.lstrip()))
            elif value == '':
                # ネストされた辞書または配列の開始
                current_key = key
                result[key] = []
                current_list = result[key]
            elif value.startswith('"') and value.endswith('"'):
                result[key] = value[1:-1]
            elif value.startswith("'") and value.endswith("'"):
                result[key] = value[1:-1]
            else:
                # 数値やブール値の変換
                if value.lower() == 'true':
                    result[key] = True
                elif value.lower() == 'false':
                    result[key] = False
                elif value.isdigit():
                    result[key] = int(value)
                else:
                    try:
                        result[key] = float(value)
                    except ValueError:
                        result[key] = value

        # 配列要素
        elif stripped.startswith('- '):
            item_content = stripped[2:].strip()

            if ':' in item_content:
                # 辞書形式の配列要素
                key, _, value = item_content.partition(':')
                key = key.strip()
                value = value.strip()

                if current_list is not None:
                    new_item = {key: value if value else ''}
                    current_list.append(new_item)

                    if value == '|':
                        in_multiline = True
                        multiline_key = key
                        indent_stack.append(len(line) - len(line.lstrip()))
            else:
                # 単純な配列要素
                if current_list is not None:
                    current_list.append(item_content)

        i += 1

    # 最後のマルチライン処理
    if in_multiline and multiline_key:
        if current_list is not None and isinstance(current_list, list) and len(current_list) > 0:
            current_list[-1][multiline_key] = '\n'.join(multiline_content)

    return result


def load_yaml(path: Path) -> Dict[str, Any]:
    """YAMLファイルを読み込み"""
    content = path.read_text(encoding='utf-8')
    if YAML_AVAILABLE:
        return yaml.safe_load(content)
    else:
        return parse_yaml_simple(content)


class TestInputGenerator:
    """テスト入力ファイル生成器"""

    def __init__(self):
        INPUTS_DIR.mkdir(parents=True, exist_ok=True)

    def load_test_suite(self, case_file: Path) -> Dict[str, Any]:
        """テストスイートYAMLを読み込み"""
        return load_yaml(case_file)

    def generate_input_file(self, test_case: Dict[str, Any]) -> Path:
        """単一テストケースの入力ファイルを生成"""
        test_id = test_case.get("id", "unknown")
        input_text = test_case.get("input", "")

        # 入力ファイル（コピペ用）
        input_file = INPUTS_DIR / f"{test_id}.txt"
        input_file.write_text(input_text.strip(), encoding='utf-8')

        # 手順書
        instructions = self._generate_instructions(test_case)
        instructions_file = INPUTS_DIR / f"{test_id}_instructions.md"
        instructions_file.write_text(instructions, encoding='utf-8')

        return input_file

    def _generate_instructions(self, test_case: Dict[str, Any]) -> str:
        """テスト実行手順書を生成"""
        test_id = test_case.get("id", "unknown")
        name = test_case.get("name", "")
        description = test_case.get("description", "")
        expected = test_case.get("expected", {})
        setup = test_case.get("setup", [])
        cleanup = test_case.get("cleanup", [])

        instructions = f"""# {test_id}: {name}

## 概要
{description}

## 実行手順

"""
        # セットアップがある場合
        if setup:
            instructions += """### Step 0: セットアップ
以下のセットアップを実行してください:

```bash
"""
            for s in setup:
                action = s.get("action", "")
                path = s.get("path", "")
                content = s.get("content", "")

                if action == "create_file":
                    instructions += f"# Create {path}\n"
                    instructions += f"mkdir -p $(dirname {path})\n"
                    instructions += f"cat > {path} << 'EOF'\n{content}EOF\n\n"
                elif action == "delete_file":
                    instructions += f"rm -f {path}\n"

            instructions += "```\n\n"

        instructions += f"""### Step 1: 入力をコピー
以下のファイルの内容をコピーしてください:
```bash
cat tests/e2e/interactive/inputs/{test_id}.txt | pbcopy
```

または、以下の内容を直接コピー:
```
{test_case.get('input', '').strip()}
```

### Step 2: Claude Codeで実行
Claude Codeセッションで、コピーした内容をペーストして実行してください。

### Step 3: 結果を確認
以下の検証を行ってください:

"""
        if expected.get("stdout_contains"):
            instructions += "#### 期待するstdout\n"
            for item in expected["stdout_contains"]:
                instructions += f"- [ ] `{item}` が含まれている\n"
            instructions += "\n"

        if expected.get("stdout_not_contains"):
            instructions += "#### 含まれてはいけないstdout\n"
            for item in expected["stdout_not_contains"]:
                instructions += f"- [ ] `{item}` が含まれていない\n"
            instructions += "\n"

        if expected.get("files"):
            instructions += "#### ファイル状態\n"
            for file_check in expected["files"]:
                path = file_check.get("path", "")
                exists = file_check.get("exists", True)
                instructions += f"- [ ] `{path}`: {'存在する' if exists else '存在しない'}\n"

                if file_check.get("json_contains"):
                    for key, value in file_check["json_contains"].items():
                        instructions += f"  - [ ] `{key}` = `{value}`\n"
            instructions += "\n"

        instructions += f"""### Step 4: 結果を記録
以下のコマンドで結果を自動検証・記録してください:
```bash
python3 tests/e2e/interactive/result_validator.py --verify {test_id}
```

または手動で記録:
```bash
python3 tests/e2e/interactive/result_validator.py {test_id} PASS
# または
python3 tests/e2e/interactive/result_validator.py {test_id} FAIL --notes "理由"
```

"""
        # クリーンアップがある場合
        if cleanup:
            instructions += """### Step 5: クリーンアップ
テスト後、以下を実行してください:

```bash
"""
            for c in cleanup:
                action = c.get("action", "")
                path = c.get("path", "")

                if action == "delete_file":
                    instructions += f"rm -f {path}\n"

            instructions += "```\n\n"

        instructions += f"""---
*Generated: {datetime.now().isoformat()}*
"""
        return instructions

    def generate_all(self) -> List[Path]:
        """全テストケースの入力ファイルを生成"""
        generated = []
        for case_file in CASES_DIR.glob("*.yaml"):
            suite = self.load_test_suite(case_file)
            for test_case in suite.get("test_cases", []):
                path = self.generate_input_file(test_case)
                generated.append(path)
        return generated

    def generate_suite(self, suite_name: str) -> List[Path]:
        """特定のテストスイートの入力ファイルを生成"""
        generated = []
        case_file = CASES_DIR / f"test_{suite_name}.yaml"
        if not case_file.exists():
            return generated

        suite = self.load_test_suite(case_file)
        for test_case in suite.get("test_cases", []):
            path = self.generate_input_file(test_case)
            generated.append(path)
        return generated

    def list_test_cases(self) -> List[Dict[str, str]]:
        """全テストケースをリスト"""
        cases = []
        for case_file in CASES_DIR.glob("*.yaml"):
            suite = self.load_test_suite(case_file)
            suite_name = suite.get("test_suite", case_file.stem)
            for test_case in suite.get("test_cases", []):
                cases.append({
                    "id": test_case.get("id", "unknown"),
                    "name": test_case.get("name", ""),
                    "suite": suite_name,
                    "description": test_case.get("description", "")
                })
        return cases


def main():
    generator = TestInputGenerator()

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python3 test_input_generator.py --all          # Generate all")
        print("  python3 test_input_generator.py --list         # List all tests")
        print("  python3 test_input_generator.py --suite NAME   # Generate suite")
        print("  python3 test_input_generator.py TEST_ID        # Generate specific")
        sys.exit(1)

    if sys.argv[1] == "--all":
        files = generator.generate_all()
        print(f"Generated {len(files)} input files:")
        for f in files:
            print(f"  - {f.name}")
        print(f"\nFiles saved to: {INPUTS_DIR}")

    elif sys.argv[1] == "--list":
        cases = generator.list_test_cases()
        print(f"Available test cases ({len(cases)} total):\n")
        current_suite = None
        for case in cases:
            if case["suite"] != current_suite:
                current_suite = case["suite"]
                print(f"\n## {current_suite}")
            print(f"  {case['id']}: {case['name']}")
            if case['description']:
                print(f"    {case['description'][:60]}...")

    elif sys.argv[1] == "--suite":
        if len(sys.argv) < 3:
            print("Missing suite name")
            sys.exit(1)
        suite_name = sys.argv[2]
        files = generator.generate_suite(suite_name)
        if files:
            print(f"Generated {len(files)} input files for suite '{suite_name}':")
            for f in files:
                print(f"  - {f.name}")
        else:
            print(f"Suite not found: {suite_name}")
            sys.exit(1)

    else:
        test_id = sys.argv[1]
        # 特定のテストケースを探して生成
        for case_file in CASES_DIR.glob("*.yaml"):
            suite = generator.load_test_suite(case_file)
            for tc in suite.get("test_cases", []):
                if tc.get("id") == test_id:
                    path = generator.generate_input_file(tc)
                    print(f"Generated: {path}")
                    print(f"Instructions: {path.parent / f'{test_id}_instructions.md'}")
                    return
        print(f"Test case not found: {test_id}")
        sys.exit(1)


if __name__ == "__main__":
    main()
