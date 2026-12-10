"""The evaluation suite runs offline on every pull request: every check must pass."""
from evals import judge
from evals.checks import expectation_checks, quality_checks
from evals.run import markdown, run_suite


def test_offline_suite_passes_every_check():
    summary, results = run_suite(live=False)
    assert len(results) >= 25
    assert summary["failures"] == [], "\n".join(summary["failures"])
    assert summary["score"] == 100.0
    assert "Score: 100.0%" in markdown(summary, results, "offline")


def test_checks_report_failures():
    obs = {"status": "blocked", "state": {"guardrail": {"allowed": False, "category": "off_topic"}}, "nodes": []}
    checks = expectation_checks(obs, {"status": "awaiting_review", "category": "off_topic", "mystery": 1})
    assert [(n, ok) for n, ok, _ in checks] == [("status", False), ("category", True), ("mystery", False)]
    assert quality_checks(obs, live=True) == []  # no plan, nothing to score


def test_judge_skipped_without_model(monkeypatch):
    monkeypatch.setattr(judge.llm, "get_llm", lambda: None)
    assert judge.judge_plan("3 days in Rome", {}) is None


def test_judge_averages_rubric(monkeypatch):
    monkeypatch.setattr(judge.llm, "get_llm", lambda: object())
    monkeypatch.setattr(judge.llm, "structured", lambda schema, system, user: schema(
        relevance=5, feasibility=4, specificity=3, constraints=4, notes="Day 3 is rushed."))
    out = judge.judge_plan("3 days in Rome", {"itinerary": {"days": []}})
    assert out["average"] == 4.0 and out["notes"] == "Day 3 is rushed."
