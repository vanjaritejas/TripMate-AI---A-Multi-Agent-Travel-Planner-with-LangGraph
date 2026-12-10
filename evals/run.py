"""TripMate evaluation suite.

  python -m evals.run                      # offline: real graph, no model, no network (what CI runs)
  python -m evals.run --live --limit 8     # live: the deployed site's real model (30 runs/hour limit)
  python -m evals.run --cases edits-rome   # only some cases
  python -m evals.run --judge              # add LLM judge scores (needs a model key where this runs)

Writes evals/results/<mode>-<time>.json and .md, and prints a scorecard.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .checks import expectation_checks, quality_checks

ROOT = Path(__file__).parent
LIVE_URL = "https://tripmate-ai-wje7.onrender.com"


def load_cases(ids: list[str] | None = None) -> list[dict[str, Any]]:
    cases = json.loads((ROOT / "cases.json").read_text())["cases"]
    return [c for c in cases if not ids or c["id"] in ids]


# ------------------------------------------------------------------ status, same rules as the API
def _status(values: dict[str, Any], waiting: bool) -> str:
    g = values.get("guardrail") or {}
    if waiting:
        return "awaiting_review"
    if g and not g.get("allowed"):
        return "needs_info" if g.get("category") in ("missing_info", "budget_too_low") else "blocked"
    return "completed" if values.get("final_response") else "running"


def _extras(state: dict[str, Any]) -> dict[str, Any]:
    """What the API adds when a trip is loaded (packing list, currency info)."""
    from tripmate.packing import packing_list
    from tripmate.tools.fx import money_info
    return {**state, "packing": packing_list(state), "money": money_info(state)}


# ------------------------------------------------------------------ offline runner
class OfflineRunner:
    live = False

    def __init__(self):
        from langgraph.checkpoint.memory import InMemorySaver
        from tripmate.graph import build_graph
        self.graph = build_graph(InMemorySaver())

    def _go(self, payload, cfg) -> dict[str, Any]:
        t0 = time.time()
        nodes = [k for e in self.graph.stream(payload, cfg, stream_mode="updates") for k in e if k != "__interrupt__"]
        snap = self.graph.get_state(cfg)
        waiting = any(i for t in snap.tasks for i in (t.interrupts or []))
        values = dict(snap.values or {})
        return {"status": _status(values, waiting), "state": _extras(values) if values.get("itinerary") else values,
                "nodes": nodes, "seconds": time.time() - t0}

    def plan(self, query: str) -> tuple[str, dict[str, Any]]:
        tid = uuid.uuid4().hex
        return tid, self._go({"user_query": query, "revision_count": 0}, {"configurable": {"thread_id": tid}})

    def revise(self, tid: str, feedback: str) -> dict[str, Any]:
        from langgraph.types import Command
        return self._go(Command(resume={"action": "revise", "feedback": feedback}), {"configurable": {"thread_id": tid}})

    def cleanup(self, tid: str) -> None:
        pass


# ------------------------------------------------------------------ live runner (deployed API)
class LiveRunner:
    live = True

    def __init__(self, url: str):
        self.url, self.owner = url.rstrip("/"), uuid.uuid4().hex

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        t0 = time.time()
        req = urllib.request.Request(self.url + path, json.dumps(body).encode(),
                                     {"content-type": "application/json", "X-TripMate-Owner": self.owner})
        try:
            lines = [json.loads(x) for x in urllib.request.urlopen(req, timeout=300).read().decode().splitlines() if x.strip()]
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise SystemExit("Stopped: the live site's limit of 30 runs per hour was reached. Use --limit.")
            raise
        last = lines[-1]
        if last.get("type") == "error":
            return {"status": "error", "state": {}, "nodes": [], "seconds": time.time() - t0, "error": last["message"],
                    "thread_id": lines[0].get("thread_id")}
        return {"status": last["status"], "state": last["state"], "thread_id": last["thread_id"],
                "nodes": [x["node"] for x in lines if x.get("type") == "node"], "seconds": time.time() - t0}

    def plan(self, query: str) -> tuple[str, dict[str, Any]]:
        obs = self._post("/api/trips", {"query": query})
        return obs.get("thread_id"), obs

    def revise(self, tid: str, feedback: str) -> dict[str, Any]:
        return self._post(f"/api/trips/{tid}/review", {"action": "revise", "feedback": feedback})

    def cleanup(self, tid: str) -> None:
        if tid:
            req = urllib.request.Request(f"{self.url}/api/trips/{tid}", method="DELETE", headers={"X-TripMate-Owner": self.owner})
            try:
                urllib.request.urlopen(req, timeout=60).read()
            except Exception:
                pass


# ------------------------------------------------------------------ suite
def run_case(runner, case: dict[str, Any], judge: bool = False) -> dict[str, Any]:
    expect = {**case.get("expect", {}), **(case.get("expect_live", {}) if runner.live else {})}
    tid, obs = runner.plan(case["query"])
    result = {"id": case["id"], "group": case["group"], "query": case["query"], "seconds": round(obs["seconds"], 2),
              "trace": [{"agent": t.get("agent"), "ms": t.get("ms")} for t in (obs["state"].get("trace") or [])],
              "checks": [], "revisions": []}
    if obs.get("error"):
        result["checks"].append(("run_ok", False, obs["error"]))
    result["checks"] += expectation_checks(obs, expect) + quality_checks(obs, runner.live)
    if judge and obs["status"] == "awaiting_review":
        from .judge import judge_plan
        result["judge"] = judge_plan(case["query"], obs["state"])
    before = obs["state"]
    for rev in case.get("revisions", []):
        if obs["status"] != "awaiting_review":
            break
        r_expect = {**rev.get("expect", {}), **(rev.get("expect_live", {}) if runner.live else {})}
        obs = runner.revise(tid, rev["feedback"])
        obs["before"] = before
        checks = expectation_checks(obs, r_expect) + quality_checks(obs, runner.live)
        result["revisions"].append({"feedback": rev["feedback"], "seconds": round(obs["seconds"], 2),
                                    "nodes": obs["nodes"], "checks": checks})
        before = obs["state"]
    runner.cleanup(tid)
    return result


def all_checks(result: dict[str, Any]):
    yield from result["checks"]
    for r in result["revisions"]:
        yield from r["checks"]


def summarise(results: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    agent_ms: dict[str, list[int]] = defaultdict(list)
    failures = []
    for r in results:
        for name, ok, detail in all_checks(r):
            groups[r["group"]][0] += ok
            groups[r["group"]][1] += 1
            if not ok:
                failures.append(f"{r['id']}: {name} — {detail}")
        for t in r["trace"]:
            if t["agent"] and t["ms"] is not None:
                agent_ms[t["agent"]].append(t["ms"])
    passed, total = sum(g[0] for g in groups.values()), sum(g[1] for g in groups.values())
    judged = [r["judge"] for r in results if r.get("judge")]
    return {"passed": passed, "total": total, "score": round(100 * passed / max(total, 1), 1),
            "groups": {k: {"passed": v[0], "total": v[1]} for k, v in groups.items()},
            "failures": failures,
            "agent_avg_ms": {k: round(sum(v) / len(v)) for k, v in agent_ms.items()},
            "plan_avg_seconds": round(sum(r["seconds"] for r in results) / max(len(results), 1), 2),
            "judge_average": round(sum(j["average"] for j in judged) / len(judged), 2) if judged else None}


def markdown(summary: dict[str, Any], results: list[dict[str, Any]], mode: str) -> str:
    lines = [f"# TripMate eval — {mode} — {datetime.now():%Y-%m-%d %H:%M}", "",
             f"**Score: {summary['score']}%** ({summary['passed']}/{summary['total']} checks) · "
             f"{len(results)} cases · average {summary['plan_avg_seconds']} s per plan"
             + (f" · judge {summary['judge_average']}/5" if summary["judge_average"] else ""), "",
             "| Group | Passed |", "| --- | --- |"]
    lines += [f"| {g} | {v['passed']}/{v['total']} |" for g, v in summary["groups"].items()]
    lines += ["", "| Case | Checks | Seconds |", "| --- | --- | --- |"]
    for r in results:
        cs = list(all_checks(r))
        lines.append(f"| {r['id']} | {sum(ok for _, ok, _ in cs)}/{len(cs)} | {r['seconds']} |")
    if summary["agent_avg_ms"]:
        lines += ["", "| Agent | Average ms |", "| --- | --- |"]
        lines += [f"| {a} | {ms} |" for a, ms in sorted(summary["agent_avg_ms"].items(), key=lambda x: -x[1])]
    lines += ["", "## Failures", ""] + ([f"- {f}" for f in summary["failures"]] or ["None."])
    return "\n".join(lines) + "\n"


def run_suite(live: bool = False, url: str = LIVE_URL, ids: list[str] | None = None, limit: int | None = None,
              judge: bool = False, quiet: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cases = load_cases(ids)[: limit or None]
    results = []
    if live:
        runner = LiveRunner(url)
        for c in cases:
            results.append(run_case(runner, c, judge))
            if not quiet:
                print(f"  {c['id']}: done", flush=True)
    else:
        from .offline import offline
        with offline():
            runner = OfflineRunner()
            results = [run_case(runner, c, judge) for c in cases]
    return summarise(results), results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="run against the deployed site")
    ap.add_argument("--url", default=LIVE_URL)
    ap.add_argument("--cases", help="comma-separated case ids")
    ap.add_argument("--limit", type=int, help="run at most this many cases")
    ap.add_argument("--judge", action="store_true", help="add LLM judge scores (needs a model key here)")
    args = ap.parse_args()
    mode = "live" if args.live else "offline"
    summary, results = run_suite(args.live, args.url, args.cases.split(",") if args.cases else None, args.limit, args.judge)
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    stem = out / f"{mode}-{datetime.now():%Y%m%d-%H%M%S}"
    stem.with_suffix(".json").write_text(json.dumps({"summary": summary, "results": results}, indent=1, default=str))
    md = markdown(summary, results, mode)
    stem.with_suffix(".md").write_text(md)
    print(md)
    print(f"Saved {stem}.md and .json")


if __name__ == "__main__":
    main()
