---
name: github-search
description: >
  Search GitHub for reference implementations, Anthropic examples, and community patterns.
  Searches Anthropic repos, most-starred repos, and code patterns. Use before implementing
  a new pattern to check how others did it. Trigger on "find example", "how do others",
  "search github", "best library for", "anthropic examples", "trending repos",
  "reference implementation", or when implementing an unfamiliar pattern.
---

# GitHub Search

## Search Anthropic Repos
```bash
python $SKILL_DIR/scripts/github_search.py anthropic --query "tool use function calling"
```

## Find Most-Starred Repos
```bash
python $SKILL_DIR/scripts/github_search.py stars --query "trading bot python" --min-stars 100
```

## Search Code Patterns
```bash
python $SKILL_DIR/scripts/github_search.py code --query "client.messages.create" --language python
```

## Analyze a Repo
```bash
python $SKILL_DIR/scripts/github_search.py analyze --repo "anthropics/anthropic-cookbook"
```

## Full Discovery (all in one pass)
```bash
python $SKILL_DIR/scripts/github_search.py discover --query "streaming tool use" --language python
```

Set `GITHUB_TOKEN` env var for higher rate limits (30 req/min vs 10).
