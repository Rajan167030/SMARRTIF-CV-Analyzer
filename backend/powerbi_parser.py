"""
powerbi_parser.py
------------------
Power BI Portfolio Analysis — User-Declared Mode.

WHY NOT REAL API:
Power BI REST API requires Azure AD OAuth2 with a registered enterprise tenant
app and client credentials — this is not viable for an open-source local tool.
The Microsoft Power BI Embedded API also requires paid Azure subscriptions.

WHAT WE DO INSTEAD:
We ask the user to describe their Power BI work in a structured form (report names,
KPIs tracked, data sources, DAX complexity level). The AI then evaluates these
declarations against domain-specific Power BI rules from the knowledge base.
All outputs are clearly flagged as "user-declared" to be honest about verification.

This is still useful and realistic: interview panels and screening forms routinely
ask candidates to self-declare their Power BI experience, and the rubric-based
AI evaluation surfaces specific gaps and strengths based on known best practices.
"""

from typing import List


class ParsedPowerBIProfile:
    def __init__(
        self,
        workspace_name: str,
        report_names: List[str] = None,
        kpis_tracked: List[str] = None,
        data_sources: List[str] = None,
        dax_level: str = "intermediate",
        has_rls: bool = False,
        has_incremental_refresh: bool = False,
        shared_publicly: bool = False,
        description: str = "",
    ):
        self.workspace_name = workspace_name.strip()
        self.report_names = report_names or []
        self.kpis_tracked = kpis_tracked or []
        self.data_sources = data_sources or []
        self.dax_level = dax_level.lower().strip() if dax_level else "intermediate"
        self.has_rls = has_rls
        self.has_incremental_refresh = has_incremental_refresh
        self.shared_publicly = shared_publicly
        self.description = description.strip()

        self.reports_count = len(self.report_names)
        self.data_source: str = "user_declared"  # Always honest about source

        # Infer signals from description if structured fields are sparse
        if description and not self.report_names:
            import re
            possible_reports = re.findall(r'"([^"]+)"|\'([^\']+)\'|([A-Z][A-Za-z\s]{3,30}(?:Report|Dashboard|Analysis|Tracker|Overview|Scorecard|Summary))', description)
            for match in possible_reports:
                name = next((m for m in match if m), "")
                if name:
                    self.report_names.append(name)
            self.reports_count = len(self.report_names)

        # Red flags
        self.red_flags = []
        if self.reports_count == 0:
            self.red_flags.append("No report names provided — cannot assess portfolio depth.")
        if not self.kpis_tracked and not self.description:
            self.red_flags.append("No KPIs or description provided — very limited evaluation possible.")
        if self.dax_level == "none":
            self.red_flags.append("No DAX experience declared — Power BI without DAX is very limited.")

    def to_signal_block(self) -> str:
        return "\n".join([
            f"[USER-DECLARED] Power BI Workspace / Portfolio: {self.workspace_name}",
            f"Data Source: {self.data_source} — not auto-verified via API",
            f"Number of Reports: {self.reports_count}",
            f"Report Names: {', '.join(self.report_names) if self.report_names else 'Not specified'}",
            f"KPIs Tracked: {', '.join(self.kpis_tracked) if self.kpis_tracked else 'Not specified'}",
            f"Data Sources Used: {', '.join(self.data_sources) if self.data_sources else 'Not specified'}",
            f"DAX Complexity Level (self-declared): {self.dax_level}",
            f"Row-Level Security (RLS) implemented: {'yes' if self.has_rls else 'no'}",
            f"Incremental Refresh configured: {'yes' if self.has_incremental_refresh else 'no'}",
            f"Reports shared publicly: {'yes' if self.shared_publicly else 'no'}",
            f"Additional description: {self.description[:500] if self.description else 'None'}",
            f"Red Flags: {'; '.join(self.red_flags) if self.red_flags else 'None'}",
        ])

    def extract_text_for_rag(self) -> str:
        parts = [f"Power BI portfolio: {self.workspace_name}."]
        if self.report_names:
            parts.append(f"Reports: {', '.join(self.report_names)}.")
        if self.kpis_tracked:
            parts.append(f"KPIs tracked: {', '.join(self.kpis_tracked)}.")
        if self.data_sources:
            parts.append(f"Data sources: {', '.join(self.data_sources)}.")
        parts.append(f"DAX level: {self.dax_level}.")
        if self.description:
            parts.append(self.description[:800])
        return "\n".join(parts)


def parse_powerbi_from_request(data: dict) -> ParsedPowerBIProfile:
    """
    Build a ParsedPowerBIProfile from the incoming API request JSON body.
    Accepts both structured fields and a free-form description field.
    """
    workspace = data.get("workspace", "").strip()
    report_names_raw = data.get("report_names", data.get("reports", ""))
    kpis_raw = data.get("kpis_tracked", data.get("kpis", ""))
    data_sources_raw = data.get("data_sources", "")

    def _to_list(val):
        if isinstance(val, list):
            return [str(v).strip() for v in val if str(v).strip()]
        if isinstance(val, str) and val.strip():
            return [x.strip() for x in val.replace(";", ",").split(",") if x.strip()]
        return []

    return ParsedPowerBIProfile(
        workspace_name=workspace or "Unnamed Workspace",
        report_names=_to_list(report_names_raw),
        kpis_tracked=_to_list(kpis_raw),
        data_sources=_to_list(data_sources_raw),
        dax_level=data.get("dax_level", "intermediate"),
        has_rls=bool(data.get("has_rls", False)),
        has_incremental_refresh=bool(data.get("has_incremental_refresh", False)),
        shared_publicly=bool(data.get("shared_publicly", False)),
        description=data.get("description", "").strip(),
    )


def evaluate_structured_powerbi_score(profile: ParsedPowerBIProfile) -> int:
    """Deterministic base score from user-declared signals."""
    score = 40  # reasonable baseline for declared experience

    # Report depth
    score += min(profile.reports_count * 8, 24)

    # KPI coverage
    score += min(len(profile.kpis_tracked) * 3, 12)

    # Data source breadth
    score += min(len(profile.data_sources) * 4, 12)

    # DAX level
    dax_bonuses = {"none": -15, "basic": 0, "intermediate": 5, "advanced": 10, "expert": 15}
    score += dax_bonuses.get(profile.dax_level, 0)

    # Advanced features
    if profile.has_rls:
        score += 5
    if profile.has_incremental_refresh:
        score += 5

    # Red flag penalties
    score -= len(profile.red_flags) * 8

    return max(min(score, 100), 0)
