# ChainCrew

Multi-agent orchestration powered by Claude Code [Hooks](https://docs.anthropic.com/en/docs/claude-code/hooks).

> **[Blog Post (Zenn, Japanese)](https://zenn.dev/zaico/articles/d6b882c78fe4b3)** — Design philosophy, implementation details, and operational results

## Quick Setup

**Prerequisites**: Python 3.10+ / [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code)

```bash
# 1. Fork and clone
git clone https://github.com/YOUR_USERNAME/chaincrew.git
cd chaincrew
./setup.sh

# 2. Start a session
claude

# 3. Monitor (in a separate terminal)
./monitor.sh
```

## Hooks

Four hooks manage session state and autonomous task control.

| Hook | Implementation | Role |
|------|---------------|------|
| **SessionStart** | [`session_start.py`](src/chaincrew/hooks/session_start.py) | Restore mission, pending tasks, violation history |
| **UserPromptSubmit** | [`inject_context.py`](src/chaincrew/hooks/inject_context.py) | Input analysis, task decomposition, context injection |
| **PostToolUse** | [`post_edit.py`](src/chaincrew/hooks/post_edit.py) / [`post_task.py`](src/chaincrew/hooks/post_task.py) | Auto-commit, subagent quality verification |
| **Stop** | [`session_end.py`](src/chaincrew/hooks/session_end.py) | Session state persistence |

> Details: [Hooks Implementation Guide](docs/en/hooks.md) — processing flow, function list, output examples

## Customization

Edit `config/mission.json` to adapt ChainCrew to your project.

```json
{
  "mission": "Your mission here",
  "kpis": { "primary_metric": "Key metric", "target_value": 100 }
}
```

To integrate into an existing project:

```bash
pip install git+https://github.com/taro-taryo/chaincrew.git
```

## Documentation

- [Hooks Implementation Guide](docs/en/hooks.md)
- [Exit Code Specification](docs/designs/exit-code-specification.md)
- [Architecture](docs/en/architecture.md)

## License

MIT
