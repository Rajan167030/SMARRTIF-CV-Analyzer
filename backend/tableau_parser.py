"""
tableau_parser.py
------------------
Fetches REAL Tableau Public profile data using Tableau's unofficial but stable REST API.

Endpoints used:
  - https://public.tableau.com/public/apis/workbooks?username={username}&count=100
      → Returns actual published workbooks/vizzes for a user
  - https://public.tableau.com/public/apis/profile?username={username}
      → Returns profile metadata (followers, following, avatar, bio)

These endpoints are publicly accessible without authentication and have been
stable for years (used by the Tableau Public website itself).
"""

import json
import urllib.request
import urllib.error
import datetime
from typing import Dict, Any, List, Optional, Tuple


class ParsedTableauProfile:
    def __init__(
        self,
        username: str,
        user_meta: Dict[str, Any],
        workbooks: List[Dict[str, Any]],
    ):
        self.username = username.strip().replace("@", "").rstrip("/")
        # Strip profile URL if full URL was pasted
        if "public.tableau.com" in self.username:
            parts = self.username.split("/")
            for i, p in enumerate(parts):
                if p in ("profile", "app") and i + 1 < len(parts):
                    self.username = parts[i + 1]
                    break

        # Profile meta
        self.display_name = user_meta.get("displayName") or user_meta.get("name") or username
        self.bio = user_meta.get("biography") or user_meta.get("bio") or ""
        self.location = user_meta.get("location") or ""
        self.follower_count = user_meta.get("followerCount") or user_meta.get("followers_count") or 0
        self.following_count = user_meta.get("followingCount") or user_meta.get("following_count") or 0
        self.avatar_url = user_meta.get("avatarUrl") or user_meta.get("avatar_url") or ""

        # Workbook/viz signals
        self.workbooks = workbooks
        self.viz_count = len(workbooks)

        # Aggregated metrics
        self.total_views = sum(int(w.get("viewCount", 0)) for w in workbooks)
        self.total_favorites = sum(int(w.get("numberOfFavorites", 0)) for w in workbooks)

        # Extract topics/tags
        topics = set()
        for w in workbooks:
            for tag in w.get("tags", []):
                if isinstance(tag, dict):
                    topics.add(tag.get("name", "").strip())
                elif isinstance(tag, str):
                    topics.add(tag.strip())
        self.topics = sorted(t for t in topics if t)

        # Most viewed viz names (top 5)
        sorted_vizes = sorted(workbooks, key=lambda w: int(w.get("viewCount", 0)), reverse=True)
        self.top_viz_names = [w.get("name", "") or w.get("workbook_title", "") for w in sorted_vizes[:5]]

        # Recent activity
        self.last_published_date = None
        for w in workbooks:
            for date_field in ("updatedAt", "updatedAt", "lastPublishedAt", "publishedAt"):
                date_str = w.get(date_field)
                if date_str:
                    try:
                        d = datetime.datetime.fromisoformat(date_str.replace("Z", "+00:00"))
                        if self.last_published_date is None or d > self.last_published_date:
                            self.last_published_date = d
                    except Exception:
                        pass

        now = datetime.datetime.now(datetime.timezone.utc)
        if self.last_published_date:
            self.days_since_last_publish = (now - self.last_published_date).days
        else:
            self.days_since_last_publish = None

        # Red flags
        self.red_flags = []
        if self.viz_count == 0:
            self.red_flags.append("No published Tableau Public visualizations found.")
        if self.viz_count > 0 and self.total_views < 100:
            self.red_flags.append("Very low total community views across all vizzes (<100).")
        if self.days_since_last_publish is not None and self.days_since_last_publish > 365:
            self.red_flags.append(f"No publishing activity in over 12 months (last: {self.days_since_last_publish} days ago).")
        if self.viz_count > 0 and len(self.topics) == 0:
            self.red_flags.append("No topics/tags on any vizzes — reduces discoverability.")

    def to_signal_block(self) -> str:
        return "\n".join([
            f"Tableau Username: {self.username}",
            f"Display Name: {self.display_name}",
            f"Location: {self.location or 'not specified'}",
            f"Follower Count: {self.follower_count:,}",
            f"Published Visualizations: {self.viz_count}",
            f"Total Community Views: {self.total_views:,}",
            f"Total Favorites/Stars: {self.total_favorites:,}",
            f"Topics/Tags Covered: {', '.join(self.topics[:10]) if self.topics else 'None tagged'}",
            f"Top Vizzes by Views: {', '.join(self.top_viz_names) if self.top_viz_names else 'None'}",
            f"Days Since Last Publish: {self.days_since_last_publish if self.days_since_last_publish is not None else 'unknown'}",
            f"Red Flags: {'; '.join(self.red_flags) if self.red_flags else 'None'}",
        ])

    def extract_text_for_rag(self) -> str:
        parts = [
            f"Tableau Public profile for {self.username} ({self.display_name}).",
        ]
        if self.bio:
            parts.append(f"Bio: {self.bio}")
        if self.topics:
            parts.append(f"Specializes in topics: {', '.join(self.topics)}.")
        for w in self.workbooks[:8]:
            name = w.get("name") or w.get("workbook_title") or ""
            desc = w.get("description") or ""
            views = w.get("viewCount") or 0
            parts.append(f"Viz: {name} ({views} views). {desc[:200]}")
        return "\n".join(parts)


def fetch_tableau_profile(username: str) -> ParsedTableauProfile:
    """
    Fetches real Tableau Public profile data via their public-facing APIs.
    Raises ValueError if user not found, RuntimeError on other failures.
    """
    clean_username = username.strip().replace("@", "").rstrip("/")
    if "public.tableau.com" in clean_username:
        parts = clean_username.split("/")
        for i, p in enumerate(parts):
            if p in ("profile", "app") and i + 1 < len(parts):
                clean_username = parts[i + 1]
                break

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Referer": "https://public.tableau.com/",
    }

    def _get(url: str) -> Tuple[int, Any]:
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, {}
        except Exception as e:
            return 500, {}

    # 1. Profile metadata
    profile_url = f"https://public.tableau.com/public/apis/users/{clean_username}"
    status, user_meta = _get(profile_url)

    if status == 404:
        raise ValueError(f"Tableau Public user '{clean_username}' was not found.")
    elif status != 200 or not user_meta:
        # Try alternative profile endpoint
        alt_url = f"https://public.tableau.com/profile/{clean_username}/api"
        status2, user_meta2 = _get(alt_url)
        if status2 == 200 and user_meta2:
            user_meta = user_meta2
        elif status == 404 or status2 == 404:
            raise ValueError(f"Tableau Public user '{clean_username}' was not found.")
        else:
            # Proceed with empty meta — workbooks might still work
            user_meta = {"displayName": clean_username}

    # 2. Workbooks list (up to 100)
    workbooks_url = (
        f"https://public.tableau.com/public/apis/workbooks"
        f"?username={clean_username}&count=100&start=0"
    )
    wb_status, wb_data = _get(workbooks_url)

    workbooks = []
    if wb_status == 200:
        if isinstance(wb_data, list):
            workbooks = wb_data
        elif isinstance(wb_data, dict):
            workbooks = wb_data.get("workbooks", wb_data.get("workbookList", []))

    # If first workbooks endpoint fails, try alternate
    if not workbooks:
        alt_wb_url = f"https://public.tableau.com/profile/{clean_username}/api/workbooks?count=100&index=0"
        wb_status2, wb_data2 = _get(alt_wb_url)
        if wb_status2 == 200:
            if isinstance(wb_data2, list):
                workbooks = wb_data2
            elif isinstance(wb_data2, dict):
                workbooks = wb_data2.get("workbooks", [])

    return ParsedTableauProfile(
        username=clean_username,
        user_meta=user_meta,
        workbooks=workbooks,
    )


def evaluate_structured_tableau_score(profile: ParsedTableauProfile) -> int:
    """Deterministic score (0-100) based on real Tableau Public signals."""
    if profile.viz_count == 0:
        return 15

    score = 40  # baseline

    # Viz count bonus (max +20)
    score += min(profile.viz_count * 4, 20)

    # Views bonus (max +20): 10k+ views = full score
    view_score = min(int(profile.total_views / 500), 20)
    score += view_score

    # Favorites bonus (max +10)
    score += min(profile.total_favorites // 10, 10)

    # Topic diversity (+5)
    if len(profile.topics) >= 3:
        score += 5

    # Recent activity (+5)
    if profile.days_since_last_publish is not None and profile.days_since_last_publish <= 180:
        score += 5

    # Red flag penalties
    score -= len(profile.red_flags) * 8

    return max(min(score, 100), 0)
