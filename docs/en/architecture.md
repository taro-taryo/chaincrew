# ChainCrew Architecture

## Overview

ChainCrew uses Claude Code's hook system to inject context and manage state
across sessions.

## Core Components

- **Engine**: Orchestrates agent execution
- **Hooks**: Entry points for Claude Code integration
- **Agents**: Markdown-defined AI agents with specific roles

## Directory Structure

```
src/chaincrew/     # Core framework
hooks/             # User-configurable entry points
examples/          # Reference implementations
```
