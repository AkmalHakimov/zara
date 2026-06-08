"""
GitHub tool for Zara.
Read: list repos, list issues (no key for public repos, token for private).
Write: create issue (requires confirmation).
"""
from __future__ import annotations
import os
from typing import Optional

import httpx

from zara.tools.base import BaseTool, AccessLevel, ToolResult, register_tool
from zara.tools.audit import log_action
from zara.tools.permissions import is_enabled

_TOKEN = os.getenv("GITHUB_TOKEN", "")
_OWNER = os.getenv("GITHUB_OWNER", "")   # default repo owner (your username)

_ENABLED_DEFAULT = os.getenv("GITHUB_ENABLED", "true").lower() != "false"

_HEADERS = {
    "Accept": "application/vnd.github.v3+json",
    **({"Authorization": f"Bearer {_TOKEN}"} if _TOKEN else {}),
}


# ── API helpers ────────────────────────────────────────────────────────────────

def _get(path: str, params: dict | None = None) -> dict | list:
    r = httpx.get(f"https://api.github.com{path}", headers=_HEADERS, params=params, timeout=8)
    r.raise_for_status()
    return r.json()


def _post(path: str, body: dict) -> dict:
    r = httpx.post(f"https://api.github.com{path}", headers=_HEADERS, json=body, timeout=8)
    r.raise_for_status()
    return r.json()


def list_repos(owner: str, limit: int = 10) -> list[dict]:
    data = _get(f"/users/{owner}/repos", {"sort": "pushed", "per_page": limit})
    return [
        {
            "name":        r["name"],
            "description": r.get("description", ""),
            "url":         r.get("html_url", ""),
            "stars":       r.get("stargazers_count", 0),
            "open_issues": r.get("open_issues_count", 0),
            "language":    r.get("language", ""),
            "updated":     r.get("updated_at", "")[:10],
        }
        for r in data
    ]


def list_issues(owner: str, repo: str, state: str = "open", limit: int = 10) -> list[dict]:
    data = _get(f"/repos/{owner}/{repo}/issues", {"state": state, "per_page": limit})
    return [
        {
            "number": i["number"],
            "title":  i["title"],
            "state":  i["state"],
            "url":    i.get("html_url", ""),
            "labels": [l["name"] for l in i.get("labels", [])],
            "created": i.get("created_at", "")[:10],
        }
        for i in data
        if "pull_request" not in i   # skip PRs
    ]


def create_issue(owner: str, repo: str, title: str, body: str = "") -> dict:
    return _post(f"/repos/{owner}/{repo}/issues", {"title": title, "body": body})


# ── Tool ──────────────────────────────────────────────────────────────────────

class GitHubTool(BaseTool):
    name = "github"
    description = "Browse GitHub repos/issues; create issues with confirmation"
    access_level = AccessLevel.READ
    setup_hint = "Add GITHUB_TOKEN and GITHUB_OWNER to .env. Token only needed for private repos."

    def is_configured(self) -> bool:
        return bool(_OWNER)   # need at least a default owner

    def run(
        self,
        message: str = "",
        action: str = "list_repos",
        repo: Optional[str] = None,
        issue_title: Optional[str] = None,
        issue_body: str = "",
        confirmed: bool = False,
        **kwargs,
    ) -> ToolResult:
        if not is_enabled(self.name, default=_ENABLED_DEFAULT):
            return ToolResult(success=False, error="github tool is disabled")

        owner = _OWNER
        if not owner:
            return ToolResult(
                success=False,
                formatted="set GITHUB_OWNER in .env so i know whose repos to look at.",
            )

        # Auto-detect action from message if not explicit
        if message and action == "list_repos":
            msg = message.lower()
            if "issue" in msg and repo:
                action = "list_issues"
            elif "create issue" in msg or "open issue" in msg:
                action = "create_issue"

        try:
            if action == "list_repos":
                repos = list_repos(owner)
                if not repos:
                    return ToolResult(success=True, formatted="no repos found.", tool_name="github")
                lines = [f"**{owner}'s repos:**"]
                for r in repos:
                    stars = f"⭐{r['stars']} " if r["stars"] else ""
                    issues = f"🐛{r['open_issues']} " if r["open_issues"] else ""
                    lang = f"[{r['language']}] " if r["language"] else ""
                    desc = f" — {r['description']}" if r["description"] else ""
                    lines.append(f"- **{r['name']}** {lang}{stars}{issues}{desc}")
                log_action("github", "list_repos", result=f"{len(repos)} repos")
                return ToolResult(success=True, formatted="\n".join(lines), tool_name="github")

            elif action == "list_issues":
                if not repo:
                    return ToolResult(success=False, formatted="which repo? e.g. 'show issues for zara'")
                issues = list_issues(owner, repo)
                if not issues:
                    return ToolResult(success=True, formatted=f"no open issues in {owner}/{repo}.", tool_name="github")
                lines = [f"**open issues in {owner}/{repo}:**"]
                for i in issues:
                    labels = f" [{', '.join(i['labels'])}]" if i["labels"] else ""
                    lines.append(f"- #{i['number']} {i['title']}{labels}")
                log_action("github", "list_issues", params={"repo": repo})
                return ToolResult(success=True, formatted="\n".join(lines), tool_name="github")

            elif action == "create_issue":
                if not repo or not issue_title:
                    return ToolResult(
                        success=False,
                        formatted="need a repo name and issue title to create an issue.",
                    )
                if not confirmed:
                    preview = f"**create GitHub issue**\nrepo: {owner}/{repo}\ntitle: {issue_title}"
                    if issue_body:
                        preview += f"\nbody: {issue_body[:200]}"
                    from zara.tools.router import store_pending
                    action_id = store_pending("github", {
                        "action": "create_issue",
                        "repo": repo,
                        "issue_title": issue_title,
                        "issue_body": issue_body,
                    })
                    return ToolResult(
                        success=True,
                        requires_confirmation=True,
                        confirmation_prompt=preview,
                        action_id=action_id,
                        action_summary=f"create issue '{issue_title}' in {owner}/{repo}",
                        tool_name="github",
                    )
                # confirmed — create it
                created = create_issue(owner, repo, issue_title, issue_body)
                url = created.get("html_url", "")
                log_action("github", "create_issue",
                           params={"repo": repo, "title": issue_title},
                           result=url, confirmed=True)
                return ToolResult(
                    success=True,
                    formatted=f"issue created: [{issue_title}]({url})",
                    tool_name="github",
                )

        except Exception as e:
            log_action("github", action, error=str(e))
            return ToolResult(success=False, error=f"github error: {e}")

        return ToolResult(success=False, error=f"unknown action: {action}")


register_tool(GitHubTool())
