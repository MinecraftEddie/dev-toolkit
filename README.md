# dev-toolkit

Claude Code plugin with 4 skills for serious development:

- **context-guard** — Anti-hallucination: validates file/function/import refs against actual repo
- **terminal-sync** — Multi-session coordination with file locks and shared state
- **github-search** — Search Anthropic repos, starred repos, and code patterns
- **skill-creator** — Extract project patterns into reusable SKILL.md files

## Install

```
/plugin marketplace add edouard667/dev-toolkit
/plugin install dev-toolkit
```

Or load locally for testing:

```bash
claude --plugin-dir /path/to/dev-toolkit
```
