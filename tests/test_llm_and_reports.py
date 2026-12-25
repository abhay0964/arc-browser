"""Tests for LLM JSON parsing, status, and 12-section report generation."""

from pathlib import Path

from arc.llm.client import LocalLLMClient, extract_json_object
from arc.reports.generator import ReportGenerator
from arc.storage.db import ArcStorage


def test_extract_json_object():
    raw = '```json\n{"subtopics": ["A", "B"], "queries": ["q1", "q2"]}\n```'
    parsed = extract_json_object(raw)
    assert parsed is not None
    assert parsed["subtopics"] == ["A", "B"]


def test_llm_status_structure():
    st = LocalLLMClient().status()
    assert "CPU-only" in st["gpu_mode"]
    assert "backend" in st


def test_report_generation_formats(tmp_path: Path):
    storage = ArcStorage(db_path=tmp_path / "rep.db")
    job_id = storage.create_job("How do AI agents work?", depth="deep")
    storage.save_research_result(
        job_id,
        {
            "research_id": job_id,
            "query": "How do AI agents work?",
            "depth": "deep",
            "queries_executed": ["How do AI agents work?"],
            "providers_used": ["wikipedia"],
            "summary": "AI agents perceive environments and take actions toward goals.",
            "findings": {
                "verified": ["Agents use perception-action loops."],
                "single_source": ["Memory modules improve multi-step planning."],
                "conflicting": [],
                "unverified": [],
                "missing": ["Long-term benchmark comparisons."],
            },
            "sources": [
                {
                    "url": "https://en.wikipedia.org/wiki/Intelligent_agent",
                    "title": "Intelligent agent",
                    "provider": "wikipedia",
                    "is_duplicate": False,
                    "key_points": ["Agents perceive environments and act autonomously."],
                }
            ],
            "limitations": ["Single source only."],
        },
    )

    gen = ReportGenerator(storage=storage)
    md, md_path = gen.generate_and_save(job_id, fmt="markdown", export_path=tmp_path / "r.md")
    js, js_path = gen.generate_and_save(job_id, fmt="json", export_path=tmp_path / "r.json")
    tx, tx_path = gen.generate_and_save(job_id, fmt="txt", export_path=tmp_path / "r.txt")

    assert md_path.exists() and js_path.exists() and tx_path.exists()
    assert "## 12. Source List" in md
    assert '"title": "Research Report: How do AI agents work?"' in js
    assert "12. Source List" in tx
