"""Smoke tests to verify repository and security baseline."""

from pathlib import Path


def test_required_governance_docs_exist() -> None:
    root = Path(__file__).resolve().parent.parent
    assert (root / "docs" / "MASTER_PLAN.md").is_file()
    assert (root / "docs" / "PROGRESS.md").is_file()
    assert (root / "docs" / "DECISIONS.md").is_file()
    assert (root / "docs" / "threat_model.md").is_file()
    assert (root / "SECURITY.md").is_file()
    assert (root / ".env.example").is_file()
