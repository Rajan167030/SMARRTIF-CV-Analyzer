"""
github_parser.py
------------------
Platform-Specific Signal Extractor for GitHub Profiles.

Fetches user profile, public repositories, language distribution, and README contents
via GitHub REST API. Extracts structured signals and aggregates text content for RAG.
"""

import re
import urllib.request
import json
from typing import Dict, Any, List, Optional, Tuple


class ParsedGitHubProfile:
    def __init__(self, username: str, user_meta: Dict[str, Any], repos: List[Dict[str, Any]], readmes: Dict[str, str]):
        self.username = username
        self.user_meta = user_meta
        self.repos = repos
        self.readmes = readmes  # repo_name -> raw readme text snippet

        self.total_repos = len(repos)
        self.original_repos = [r for r in repos if not r.get("fork", False)]
        self.forked_repos = [r for r in repos if r.get("fork", False)]
        self.original_count = len(self.original_repos)
        self.forked_count = len(self.forked_repos)

        # Star count
        self.total_stars = sum(r.get("stargazers_count", 0) for r in repos)

        # Languages breakdown
        languages = {}
        for r in repos:
            lang = r.get("language")
            if lang:
                languages[lang] = languages.get(lang, 0) + 1
        self.languages_map = languages
        self.primary_languages = sorted(languages.keys(), key=lambda l: languages[l], reverse=True)

        # README completeness check among top original repos
        repos_with_readme = len(readmes)
        self.readme_completeness = (
            round(repos_with_readme / float(self.original_count), 2)
            if self.original_count > 0 else 0.0
        )

        # Recent activity indicator (has push within 180 days)
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc)
        self.recent_push = False
        for r in repos:
            pushed_at_str = r.get("pushed_at")
            if pushed_at_str:
                try:
                    pushed_dt = datetime.datetime.fromisoformat(pushed_at_str.replace("Z", "+00:00"))
                    if (now - pushed_dt).days <= 180:
                        self.recent_push = True
                        break
                except Exception:
                    pass

        # Red flag checks
        self.red_flags = []
        if self.total_repos > 0 and self.original_count == 0:
            self.red_flags.append("Profile consists entirely of forked repositories with no original projects.")
        if self.total_repos == 0:
            self.red_flags.append("Public GitHub profile has zero public repositories.")
        if self.original_count > 0 and self.readme_completeness < 0.3:
            self.red_flags.append("Majority of original repositories lack documentation/README files.")
        if not self.recent_push and self.total_repos > 0:
            self.red_flags.append("No public commit or repository push activity in the last 6 months.")

    def to_signal_block(self) -> str:
        """FACTUAL summary of measured GitHub profile signals for LLM prompt."""
        lines = [
            f"GitHub Username: {self.username}",
            f"Total public repositories: {self.total_repos}",
            f"Original repositories: {self.original_count}",
            f"Forked repositories: {self.forked_count}",
            f"Total stars earned: {self.total_stars}",
            f"Primary languages detected: {', '.join(self.primary_languages[:5]) if self.primary_languages else 'None'}",
            f"README documentation ratio (top original repos): {int(self.readme_completeness * 100)}%",
            f"Recent activity in last 6 months: {'YES' if self.recent_push else 'NO'}",
            f"Red flags triggered: {'; '.join(self.red_flags) if self.red_flags else 'None'}",
        ]
        return "\n".join(lines)

    def extract_text_for_rag(self) -> str:
        """Concatenates repository names, descriptions, topics, and README excerpts for RAG matching."""
        parts = [f"GitHub profile for {self.username}."]
        if self.user_meta.get("bio"):
            parts.append(f"Bio: {self.user_meta['bio']}")

        for r in self.original_repos[:6]:
            r_name = r.get("name", "")
            r_desc = r.get("description", "") or ""
            r_topics = " ".join(r.get("topics", []))
            r_lang = r.get("language", "")
            parts.append(f"Repository {r_name} ({r_lang}): {r_desc}. Topics: {r_topics}")
            if r_name in self.readmes:
                parts.append(f"README for {r_name}: {self.readmes[r_name][:500]}")

        return "\n".join(parts)


def fetch_github_profile(username: str, token: Optional[str] = None) -> ParsedGitHubProfile:
    """
    Fetches real public GitHub profile data using Python's standard urllib library.
    Optionally accepts a GitHub OAuth or Personal Access Token for higher rate limits.
    """
    clean_username = username.strip().replace("@", "").rstrip("/")
    if "github.com/" in clean_username:
        clean_username = clean_username.split("github.com/")[-1].split("/")[0]

    headers = {
        "User-Agent": "SMARRTIF-CV-Analyzer/2.0",
        "Accept": "application/vnd.github.v3+json",
    }
    if token:
        headers["Authorization"] = f"token {token}"

    def make_request(url: str) -> Tuple[int, Any]:
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
                return response.status, data
        except urllib.error.HTTPError as e:
            return e.code, {}
        except Exception:
            return 500, {}

    # 1. User Metadata
    user_status, user_meta = make_request(f"https://api.github.com/users/{clean_username}")
    if user_status == 404:
        raise ValueError(f"GitHub user '{clean_username}' was not found.")
    elif user_status != 200:
        raise RuntimeError(f"GitHub API request failed with status code {user_status}.")

    # 2. Public Repositories (up to 100 sorted by updated)
    repos_status, repos_data = make_request(
        f"https://api.github.com/users/{clean_username}/repos?per_page=100&sort=updated"
    )
    if repos_status != 200:
        repos_data = []

    # 3. Readme excerpts for up to 5 top original repos
    readmes = {}
    original_repos = [r for r in repos_data if not r.get("fork", False)]
    for repo in original_repos[:5]:
        repo_name = repo.get("name")
        if not repo_name:
            continue
        readme_status, readme_data = make_request(
            f"https://api.github.com/repos/{clean_username}/{repo_name}/readme"
        )
        if readme_status == 200 and "download_url" in readme_data:
            # Download raw readme content snippet
            try:
                raw_req = urllib.request.Request(readme_data["download_url"], headers={"User-Agent": "SMARRTIF-CV-Analyzer/2.0"})
                with urllib.request.urlopen(raw_req, timeout=5) as raw_resp:
                    raw_text = raw_resp.read().decode("utf-8", errors="ignore")
                    readmes[repo_name] = raw_text[:1500]  # First 1500 chars
            except Exception:
                pass

    return ParsedGitHubProfile(
        username=clean_username,
        user_meta=user_meta,
        repos=repos_data,
        readmes=readmes
    )


def evaluate_structured_github_score(parsed: ParsedGitHubProfile) -> int:
    """
    Computes a deterministic base score (0-100) based on factual metrics.
    """
    if parsed.total_repos == 0:
        return 20

    score = 50  # Baseline

    # Original repos bonus (max +20)
    score += min(parsed.original_count * 4, 20)

    # Documentation completeness bonus (max +15)
    score += int(parsed.readme_completeness * 15)

    # Language diversity bonus (max +10)
    score += min(len(parsed.primary_languages) * 3, 10)

    # Recent push bonus (+5)
    if parsed.recent_push:
        score += 5

    # Red flags penalties
    if "Profile consists entirely of forked repositories" in str(parsed.red_flags):
        score -= 25
    if "No public commit or repository push activity" in str(parsed.red_flags):
        score -= 10

    return max(min(score, 100), 0)


if __name__ == "__main__":
    # Quick sanity test on a public profile
    print("Testing GitHub Signal Extractor on 'pallets'...")
    try:
        profile = fetch_github_profile("pallets")
        print(profile.to_signal_block())
        print(f"Calculated Structured Score: {evaluate_structured_github_score(profile)}/100")
    except Exception as err:
        print(f"Fetch test notice: {err}")
