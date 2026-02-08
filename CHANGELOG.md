# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.1] - 2026-02-03

### Changed
- Renamed from "Brutal Critic" to "Critical Quality Auditor"
- Unified tone: imperative form to polite form

### Fixed
- ISSUE-001: Task dependencies ignored
- ISSUE-002: Task stack depth limit reached
- ISSUE-006: Session restart does not load pending tasks from current.md
- ISSUE-007: Task auto-registration not implemented
- ISSUE-008: Bash errors not auto-filed as bugs
- ISSUE-009: task_decomp.py does not exist
- ISSUE-010: Can complete tasks without testing

### Added
- post_bash.py: Bash error auto-detection hook
- task_decomp.py: Task decomposition CLI
- Test existence checking in post_edit.py
- Untested file warning in session_end.py

## [1.0.0] - 2026-01-29

### Added
- Initial public release
- 111 AI agent definitions
- 6-gate review system (Gate 0-5)
- ChainCrew autonomous execution framework
- Claude Code Hooks integration
- Session management (current.md, queue.md, completed.md)
- Multiple workflow flows (content, research, launch, qa, infra)
- Triple instance review system
- Critical Quality Auditor agent for quality assurance
- Security scanner for pre-commit checks
- Setup script for easy initialization

### Documentation
- README with quick start guide
- Organization structure documentation
- Agent template guide
- Session management rules

## [Unreleased]

### Planned
- CI/CD pipeline improvements
- Additional agent definitions
- Enhanced monitoring capabilities
