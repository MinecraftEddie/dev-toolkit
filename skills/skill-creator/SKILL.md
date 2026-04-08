---
name: skill-creator
description: >
  Analyzes an existing project and extracts its architecture, conventions, patterns, and
  workflows into a reusable SKILL.md file. Use when a project is mature and its patterns
  are worth capturing. Trigger on "make a skill from this", "capture this workflow",
  "extract patterns", "create a skill", "make this reusable", or when the user wants
  to codify project conventions into a portable format.
---

# Skill Creator from Context

## Analyze the Project

```bash
python $SKILL_DIR/scripts/analyze_project.py --root . --output project-analysis.json
```

This extracts:
- Architecture: directory structure, module organization
- Conventions: naming patterns, import style, type hints usage
- Testing patterns: framework, fixtures, assertion style
- Config files: CLAUDE.md, pyproject.toml, CI configs
- Workflow signals: Makefile targets, CLI entry points

## After Analysis

The script outputs skill candidates with reasons. Use the analysis to build a SKILL.md that captures:

1. **Architecture** — directory structure, key modules, how they connect
2. **Conventions** — naming rules, import style, error handling
3. **Step-by-Step** — how to apply this pattern to a new project
4. **Anti-Patterns** — what NOT to do, extracted from lessons learned
5. **Examples** — concrete code snippets from the source project

## Key Principles

- Extract patterns, not code
- Be specific: "Use ATR-based exits" not "use good exits"
- Include anti-patterns — what failed matters
- Keep SKILL.md under 500 lines, use references/ for overflow
