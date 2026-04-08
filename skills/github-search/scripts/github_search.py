#!/usr/bin/env python3
"""
github_search.py — Search GitHub for reference implementations and patterns.

Usage:
    python github_search.py anthropic --query "tool use"
    python github_search.py stars --query "trading bot python" --min-stars 100
    python github_search.py code --query "client.messages.create" --language python
    python github_search.py analyze --repo "anthropics/anthropic-cookbook"
    python github_search.py discover --query "streaming tool use" --language python

Set GITHUB_TOKEN env var for higher rate limits (30 req/min vs 10).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta


API_BASE = "https://api.github.com"
ANTHROPIC_ORG = "anthropics"

# Key Anthropic repos to always check
ANTHROPIC_KEY_REPOS = [
    "anthropic-sdk-python",
    "anthropic-cookbook",
    "courses",
    "anthropic-tools",
]


def github_request(endpoint: str, params: dict | None = None) -> dict | list:
    """Make a GitHub API request with optional auth."""
    url = f"{API_BASE}{endpoint}"
    if params:
        url += "?" + urllib.parse.urlencode(params)

    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "claude-github-search/1.0",
    }

    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"token {token}"

    req = urllib.request.Request(url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            # Check rate limit
            remaining = resp.headers.get("X-RateLimit-Remaining", "?")
            if remaining != "?" and int(remaining) < 3:
                reset_time = resp.headers.get("X-RateLimit-Reset", "")
                if reset_time:
                    wait = int(reset_time) - int(time.time())
                    if wait > 0:
                        print(f"⚠️  Rate limit low ({remaining} left), waiting {wait}s...",
                              file=sys.stderr)
                        time.sleep(min(wait + 1, 60))
            return data
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print("❌ Rate limited. Set GITHUB_TOKEN env var for higher limits.",
                  file=sys.stderr)
            print("   export GITHUB_TOKEN=ghp_your_token_here", file=sys.stderr)
            sys.exit(1)
        elif e.code == 422:
            print(f"❌ Invalid search query: {e.read().decode()}", file=sys.stderr)
            sys.exit(1)
        else:
            print(f"❌ GitHub API error {e.code}: {e.read().decode()}", file=sys.stderr)
            sys.exit(1)
    except urllib.error.URLError as e:
        print(f"❌ Network error: {e.reason}", file=sys.stderr)
        sys.exit(1)


def format_number(n: int) -> str:
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)


def print_repo(repo: dict, index: int = 0):
    """Pretty-print a repo result."""
    stars = format_number(repo.get("stargazers_count", 0))
    forks = format_number(repo.get("forks_count", 0))
    lang = repo.get("language", "?")
    updated = repo.get("updated_at", "")[:10]
    desc = repo.get("description", "No description") or "No description"
    if len(desc) > 100:
        desc = desc[:97] + "..."

    print(f"  {index}. ⭐ {stars} | 🍴 {forks} | {lang} | updated {updated}")
    print(f"     {repo['full_name']}")
    print(f"     {desc}")
    print(f"     🔗 {repo['html_url']}")
    print()


def print_code_result(item: dict, index: int = 0):
    """Pretty-print a code search result."""
    repo = item.get("repository", {}).get("full_name", "?")
    path = item.get("path", "?")
    score = item.get("score", 0)

    print(f"  {index}. 📄 {repo}/{path}")
    print(f"     Score: {score:.1f} | {item.get('html_url', '')}")

    # Show text matches if available
    matches = item.get("text_matches", [])
    for match in matches[:2]:
        fragment = match.get("fragment", "")
        if fragment:
            lines = fragment.strip().split("\n")[:3]
            for line in lines:
                print(f"     │ {line.strip()[:80]}")
    print()


# ── Commands ─────────────────────────────────────────────

def cmd_anthropic(query: str, max_results: int = 10):
    """Search within Anthropic's repositories."""
    print(f"\n{'='*60}")
    print(f"  Searching Anthropic repos: '{query}'")
    print(f"{'='*60}\n")

    # Search repos
    params = {
        "q": f"org:{ANTHROPIC_ORG} {query}",
        "sort": "stars",
        "order": "desc",
        "per_page": min(max_results, 30),
    }
    results = github_request("/search/repositories", params)
    repos = results.get("items", [])

    if repos:
        print(f"  📦 Repositories ({results.get('total_count', 0)} total):\n")
        for i, repo in enumerate(repos[:max_results], 1):
            print_repo(repo, i)

    # Also search code within Anthropic org
    code_params = {
        "q": f"org:{ANTHROPIC_ORG} {query}",
        "per_page": min(max_results, 30),
    }
    # GitHub code search needs text-match media type for fragments
    try:
        code_url = f"{API_BASE}/search/code?" + urllib.parse.urlencode(code_params)
        headers = {
            "Accept": "application/vnd.github.text-match+json",
            "User-Agent": "claude-github-search/1.0",
        }
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"token {token}"

        req = urllib.request.Request(code_url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            code_results = json.loads(resp.read().decode())

        code_items = code_results.get("items", [])
        if code_items:
            print(f"  📝 Code matches ({code_results.get('total_count', 0)} total):\n")
            for i, item in enumerate(code_items[:max_results], 1):
                print_code_result(item, i)
    except Exception as e:
        print(f"  ℹ️  Code search skipped: {e}", file=sys.stderr)

    if not repos:
        print("  No results found. Try broader terms.")


def cmd_stars(query: str, min_stars: int = 50, max_results: int = 10, sort: str = "stars"):
    """Search for most-starred repos by topic."""
    print(f"\n{'='*60}")
    print(f"  Top repos: '{query}' (min ⭐ {min_stars})")
    print(f"{'='*60}\n")

    params = {
        "q": f"{query} stars:>={min_stars}",
        "sort": sort,
        "order": "desc",
        "per_page": min(max_results, 30),
    }
    results = github_request("/search/repositories", params)
    repos = results.get("items", [])

    print(f"  Found {results.get('total_count', 0)} repos:\n")
    for i, repo in enumerate(repos[:max_results], 1):
        print_repo(repo, i)

    if not repos:
        print("  No results. Try lowering --min-stars or broadening the query.")


def cmd_code(query: str, language: str | None = None, max_results: int = 10):
    """Search for code patterns across GitHub."""
    print(f"\n{'='*60}")
    print(f"  Code search: '{query}'" + (f" [{language}]" if language else ""))
    print(f"{'='*60}\n")

    q = query
    if language:
        q += f" language:{language}"

    code_url = f"{API_BASE}/search/code?" + urllib.parse.urlencode({
        "q": q,
        "per_page": min(max_results, 30),
    })
    headers = {
        "Accept": "application/vnd.github.text-match+json",
        "User-Agent": "claude-github-search/1.0",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"token {token}"

    req = urllib.request.Request(code_url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            results = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print("❌ Rate limited or auth required for code search.", file=sys.stderr)
            print("   Set GITHUB_TOKEN: export GITHUB_TOKEN=ghp_...", file=sys.stderr)
            sys.exit(1)
        raise

    items = results.get("items", [])
    print(f"  Found {results.get('total_count', 0)} code matches:\n")
    for i, item in enumerate(items[:max_results], 1):
        print_code_result(item, i)


def cmd_analyze(repo_full_name: str):
    """Quick analysis of a repo's structure and quality."""
    print(f"\n{'='*60}")
    print(f"  Analyzing: {repo_full_name}")
    print(f"{'='*60}\n")

    # Repo info
    repo = github_request(f"/repos/{repo_full_name}")

    print(f"  📦 {repo['full_name']}")
    print(f"  ⭐ {format_number(repo.get('stargazers_count', 0))} stars"
          f" | 🍴 {format_number(repo.get('forks_count', 0))} forks"
          f" | 👁️ {format_number(repo.get('watchers_count', 0))} watchers")
    print(f"  📝 {repo.get('description', 'No description')}")
    print(f"  🔗 {repo['html_url']}")
    print(f"  📅 Created: {repo.get('created_at', '?')[:10]}"
          f" | Updated: {repo.get('updated_at', '?')[:10]}")
    print(f"  📄 License: {repo.get('license', {}).get('spdx_id', 'None')}")
    print(f"  🔤 Language: {repo.get('language', '?')}")

    # Topics
    topics = repo.get("topics", [])
    if topics:
        print(f"  🏷️ Topics: {', '.join(topics)}")

    # Quality signals
    print(f"\n  Quality Signals:")
    has_issues = repo.get("has_issues", False)
    open_issues = repo.get("open_issues_count", 0)
    print(f"    Issues: {'enabled' if has_issues else 'disabled'} ({open_issues} open)")

    # Check for key files
    key_files = ["README.md", "LICENSE", "CONTRIBUTING.md", ".github/workflows"]
    print(f"    Key files: ", end="")
    found = []
    for kf in key_files:
        try:
            github_request(f"/repos/{repo_full_name}/contents/{kf}")
            found.append(kf)
        except Exception:
            pass
        time.sleep(0.2)  # Rate limit courtesy
    print(", ".join(found) if found else "none checked")

    # Recent activity
    print(f"\n  Recent Commits:")
    try:
        commits = github_request(f"/repos/{repo_full_name}/commits", {"per_page": 5})
        for c in commits[:5]:
            msg = c.get("commit", {}).get("message", "").split("\n")[0][:60]
            date = c.get("commit", {}).get("author", {}).get("date", "")[:10]
            author = c.get("commit", {}).get("author", {}).get("name", "?")
            print(f"    • {date} [{author}] {msg}")
    except Exception:
        print("    (could not fetch)")

    # Languages breakdown
    try:
        langs = github_request(f"/repos/{repo_full_name}/languages")
        if langs:
            total = sum(langs.values())
            print(f"\n  Language Breakdown:")
            for lang, bytes_count in sorted(langs.items(), key=lambda x: -x[1])[:8]:
                pct = bytes_count / total * 100
                bar = "█" * int(pct / 5)
                print(f"    {lang:15s} {pct:5.1f}% {bar}")
    except Exception:
        pass

    print()


def cmd_discover(query: str, language: str | None = None, max_results: int = 5):
    """Full discovery: Anthropic + stars + code in one pass."""
    print(f"\n{'='*60}")
    print(f"  Full Discovery: '{query}'")
    print(f"{'='*60}")

    # 1. Anthropic repos
    print(f"\n  ── Anthropic Official ──\n")
    params = {
        "q": f"org:{ANTHROPIC_ORG} {query}",
        "sort": "stars",
        "order": "desc",
        "per_page": max_results,
    }
    try:
        results = github_request("/search/repositories", params)
        for i, repo in enumerate(results.get("items", [])[:max_results], 1):
            print_repo(repo, i)
        if not results.get("items"):
            print("    No Anthropic repos matched.\n")
    except Exception as e:
        print(f"    Error: {e}\n")

    time.sleep(1)  # Rate limit

    # 2. Top starred
    print(f"  ── Most Starred ──\n")
    q = query
    if language:
        q += f" language:{language}"
    params = {
        "q": f"{q} stars:>=50",
        "sort": "stars",
        "order": "desc",
        "per_page": max_results,
    }
    try:
        results = github_request("/search/repositories", params)
        for i, repo in enumerate(results.get("items", [])[:max_results], 1):
            print_repo(repo, i)
        if not results.get("items"):
            print("    No starred repos matched.\n")
    except Exception as e:
        print(f"    Error: {e}\n")

    time.sleep(1)

    # 3. Code search
    print(f"  ── Code Patterns ──\n")
    code_q = query
    if language:
        code_q += f" language:{language}"
    try:
        code_url = f"{API_BASE}/search/code?" + urllib.parse.urlencode({
            "q": code_q,
            "per_page": max_results,
        })
        headers = {
            "Accept": "application/vnd.github.text-match+json",
            "User-Agent": "claude-github-search/1.0",
        }
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"token {token}"
        req = urllib.request.Request(code_url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            code_results = json.loads(resp.read().decode())
        for i, item in enumerate(code_results.get("items", [])[:max_results], 1):
            print_code_result(item, i)
        if not code_results.get("items"):
            print("    No code matches found.\n")
    except Exception as e:
        print(f"    Code search: {e}\n")


# ── Main ─────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Search GitHub for reference implementations")
    sub = parser.add_subparsers(dest="command", required=True)

    # anthropic
    p = sub.add_parser("anthropic", help="Search Anthropic's repos")
    p.add_argument("--query", "-q", required=True)
    p.add_argument("--max-results", "-n", type=int, default=10)

    # stars
    p = sub.add_parser("stars", help="Search by stars/trending")
    p.add_argument("--query", "-q", required=True)
    p.add_argument("--min-stars", type=int, default=50)
    p.add_argument("--max-results", "-n", type=int, default=10)
    p.add_argument("--sort", choices=["stars", "forks", "updated"], default="stars")

    # code
    p = sub.add_parser("code", help="Search code patterns")
    p.add_argument("--query", "-q", required=True)
    p.add_argument("--language", "-l")
    p.add_argument("--max-results", "-n", type=int, default=10)

    # analyze
    p = sub.add_parser("analyze", help="Analyze a repo")
    p.add_argument("--repo", "-r", required=True, help="owner/repo format")

    # discover
    p = sub.add_parser("discover", help="Full discovery pass")
    p.add_argument("--query", "-q", required=True)
    p.add_argument("--language", "-l")
    p.add_argument("--max-results", "-n", type=int, default=5)

    # output format
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    if args.command == "anthropic":
        cmd_anthropic(args.query, args.max_results)
    elif args.command == "stars":
        cmd_stars(args.query, args.min_stars, args.max_results, args.sort)
    elif args.command == "code":
        cmd_code(args.query, args.language, args.max_results)
    elif args.command == "analyze":
        cmd_analyze(args.repo)
    elif args.command == "discover":
        cmd_discover(args.query, args.language, args.max_results)


if __name__ == "__main__":
    main()
