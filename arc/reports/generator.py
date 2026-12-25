"""Research report generator supporting Markdown, JSON, and TXT outputs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from arc.storage.db import ArcStorage
from arc.utils.config import get_settings
from arc.utils.security import sanitize_filename


class ReportGenerator:
    """Generates and persists structured 12-section research reports."""

    def __init__(self, storage: ArcStorage | None = None) -> None:
        self.storage = storage or ArcStorage()
        self.settings = get_settings()

    def build_report_data(self, result: dict[str, Any]) -> dict[str, Any]:
        """Normalize a research result into the 12-section report structure."""
        findings = result.get("findings", {})
        sources = result.get("sources", [])
        independent_count = sum(1 for s in sources if not s.get("is_duplicate") and not s.get("error"))
        limitations = result.get("limitations", [])

        return {
            "research_id": result.get("research_id", ""),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "title": f"Research Report: {result.get('query', 'Untitled')}",
            "research_question": result.get("query", ""),
            "executive_summary": result.get("summary", ""),
            "methodology": (
                f"Depth: {result.get('depth', 'basic')}. "
                f"Queries executed: {len(result.get('queries_executed', []))}. "
                f"Providers used: {', '.join(result.get('providers_used', [])) or 'none'}. "
                f"Independent sources analyzed: {independent_count}."
            ),
            "important_findings": {
                "verified_claims": findings.get("verified", []),
                "single_source_claims": findings.get("single_source", []),
                "unverified_claims": findings.get("unverified", []),
            },
            "detailed_explanations": [
                {
                    "title": s.get("title") or s.get("url"),
                    "url": s.get("url"),
                    "key_points": s.get("key_points", []),
                    "is_duplicate": s.get("is_duplicate", False),
                }
                for s in sources
                if s.get("key_points")
            ],
            "evidence_and_references": [
                {"url": s["url"], "title": s.get("title", ""), "provider": s.get("provider", "")}
                for s in sources
                if not s.get("error")
            ],
            "comparisons": (
                f"Analyzed {independent_count} independent sources "
                f"({sum(1 for s in sources if s.get('is_duplicate'))} duplicate(s) excluded)."
            ),
            "contradictions_and_uncertainties": {
                "conflicting_claims": findings.get("conflicting", []),
                "missing_information": findings.get("missing", []),
            },
            "limitations": limitations,
            "conclusion": result.get("summary", ""),
            "sources": [
                {
                    "url": s["url"],
                    "title": s.get("title", ""),
                    "provider": s.get("provider", ""),
                    "is_duplicate": s.get("is_duplicate", False),
                    "error": s.get("error"),
                }
                for s in sources
            ],
        }

    def render_markdown(self, report: dict[str, Any]) -> str:
        lines: list[str] = [
            f"# 1. {report['title']}",
            f"_Generated: {report['generated_at']} | Research ID: `{report['research_id']}`_",
            "",
            "## 2. Research Question",
            report["research_question"],
            "",
            "## 3. Executive Summary",
            report["executive_summary"] or "_No summary available._",
            "",
            "## 4. Research Methodology",
            report["methodology"],
            "",
            "## 5. Important Findings",
            "### Verified (2+ Independent Sources)",
        ]
        verified = report["important_findings"]["verified_claims"]
        lines.extend([f"- {c}" for c in verified] or ["- _None identified._"])

        lines.extend(["", "### Single-Source Findings"])
        single = report["important_findings"]["single_source_claims"]
        lines.extend([f"- {c}" for c in single] or ["- _None identified._"])

        lines.extend(["", "### Unverified Claims"])
        unver = report["important_findings"]["unverified_claims"]
        lines.extend([f"- {c}" for c in unver] or ["- _None._"])

        lines.extend(["", "## 6. Detailed Explanations"])
        if report["detailed_explanations"]:
            for item in report["detailed_explanations"]:
                lines.append(f"### [{item['title']}]({item['url']})")
                for pt in item["key_points"]:
                    lines.append(f"- {pt}")
                lines.append("")
        else:
            lines.append("_No detailed source extractions available._")

        lines.extend(["", "## 7. Evidence and Source References"])
        for ref in report["evidence_and_references"]:
            lines.append(f"- [{ref['title'] or ref['url']}]({ref['url']}) ({ref['provider']})")
        if not report["evidence_and_references"]:
            lines.append("- _No references retrieved._")

        lines.extend(["", "## 8. Comparisons", report["comparisons"], ""])

        lines.append("## 9. Contradictions and Uncertainties")
        conflicts = report["contradictions_and_uncertainties"]["conflicting_claims"]
        missing = report["contradictions_and_uncertainties"]["missing_information"]
        lines.append("### Conflicting Information")
        lines.extend([f"- {c}" for c in conflicts] or ["- _None detected._"])
        lines.append("### Missing Evidence")
        lines.extend([f"- {m}" for m in missing] or ["- _None noted._"])

        lines.extend(["", "## 10. Limitations"])
        lines.extend([f"- {lim}" for lim in report["limitations"]] or ["- _None._"])

        lines.extend(["", "## 11. Conclusion", report["conclusion"] or "_No conclusion available._", ""])

        lines.append("## 12. Source List")
        for idx, s in enumerate(report["sources"], start=1):
            status = " (duplicate)" if s.get("is_duplicate") else ""
            err = f" [error: {s['error']}]" if s.get("error") else ""
            lines.append(f"{idx}. [{s.get('title') or s['url']}]({s['url']}){status}{err}")

        return "\n".join(lines).strip() + "\n"

    def render_txt(self, report: dict[str, Any]) -> str:
        md = self.render_markdown(report)
        # Clean markdown headers for plain terminal/text reading
        return md.replace("# ", "").replace("## ", "").replace("### ", "")

    def generate_and_save(
        self,
        research_id: str,
        fmt: str = "markdown",
        export_path: Path | str | None = None,
    ) -> tuple[str, Path]:
        result = self.storage.get_research_result(research_id)
        if not result:
            raise ValueError(f"Research job '{research_id}' not found.")

        fmt_norm = fmt.lower()
        if fmt_norm in ("md", "markdown"):
            fmt_norm = "markdown"
            ext = "md"
        elif fmt_norm == "json":
            ext = "json"
        elif fmt_norm == "txt":
            ext = "txt"
        else:
            raise ValueError("Report format must be 'markdown' (md), 'json', or 'txt'.")

        report_data = self.build_report_data(result)
        if fmt_norm == "markdown":
            rendered = self.render_markdown(report_data)
        elif fmt_norm == "json":
            rendered = json.dumps(report_data, indent=2, ensure_ascii=False)
        else:
            rendered = self.render_txt(report_data)

        self.settings.reports_dir.mkdir(parents=True, exist_ok=True)
        slug = sanitize_filename(result.get("query", research_id), max_len=40)
        default_file = self.settings.reports_dir / f"{research_id}_{slug}.{ext}"
        target = Path(export_path) if export_path else default_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")

        self.storage.save_report(research_id, fmt_norm, rendered, file_path=str(target))
        return rendered, target
