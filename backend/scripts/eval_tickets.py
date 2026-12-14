import argparse
import csv
import json
import time
from pathlib import Path

import app.main  # noqa: F401
import sentry_sdk
from app import db
from app.agent import loop
from app.providers.registry import get_llm
from scripts.run_ticket import CountingLLM, find_ticket

SEED = Path(__file__).resolve().parent.parent / "seed" / "tickets_seed.json"

EXPECTED_INCIDENT = {"TKT-001": "INC-007", "TKT-006": "INC-015"}
NO_PRECEDENT = {"TKT-003", "TKT-004", "TKT-007", "TKT-009"}
NO_PRECEDENT_MAX_CONFIDENCE = 0.3

FIELDS = [
    "version", "ticket", "run", "diagnosed", "confidence", "incident", "expected",
    "ok", "tools", "turns", "tokens_in", "tokens_out", "seconds",
]


def incident_external_id(incident_id: str | None) -> str:
    if not incident_id:
        return ""
    rows = db.fetch("SELECT external_id FROM incidents WHERE id::STRING = %s", (incident_id,))
    return (rows[0]["external_id"] or "") if rows else ""


def judge(ticket: str, diagnosed: bool, confidence: float, incident: str) -> tuple[str, bool]:
    if ticket in EXPECTED_INCIDENT:
        expected = EXPECTED_INCIDENT[ticket]
        return expected, diagnosed and incident == expected
    if ticket in NO_PRECEDENT:
        return f"confidence<={NO_PRECEDENT_MAX_CONFIDENCE}", diagnosed and confidence <= NO_PRECEDENT_MAX_CONFIDENCE
    return "a diagnosis", diagnosed


def run_once(ref: str, inner) -> dict:
    ticket = find_ticket(ref)
    llm = CountingLLM(inner)
    loop.get_llm = lambda: llm
    start = time.time()
    result = loop.handle(ticket)
    seconds = time.time() - start
    diagnosed = result.diagnosis.root_cause != loop.NO_DIAGNOSIS.root_cause
    incident = incident_external_id(
        result.most_relevant_incident.id if result.most_relevant_incident else None
    )
    expected, ok = judge(ref, diagnosed, result.diagnosis.confidence, incident)
    usages = [t.usage for t in llm.turns if getattr(t, "usage", None)]
    return {
        "ticket": ref,
        "diagnosed": diagnosed,
        "confidence": result.diagnosis.confidence,
        "incident": incident,
        "expected": expected,
        "ok": ok,
        "tools": len(result.evidence),
        "turns": len(llm.turns),
        "tokens_in": sum(u.input_tokens for u in usages),
        "tokens_out": sum(u.output_tokens for u in usages),
        "seconds": round(seconds, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run every seeded ticket through the agent N times, nothing saved."
    )
    parser.add_argument("--version", required=True, help="label for this code version")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", required=True, help="CSV to append to")
    parser.add_argument("--only", nargs="*", help="external ids to run instead of all")
    args = parser.parse_args()

    if not sentry_sdk.get_client().is_active():
        raise SystemExit("SENTRY_DSN is empty: the eval needs it in backend/.env")

    refs = args.only or [t["external_id"] for t in json.loads(SEED.read_text())]
    inner = get_llm()
    out = Path(args.out)
    new_file = not out.exists()
    with out.open("a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for run in range(1, args.runs + 1):
            for ref in refs:
                try:
                    row = run_once(ref, inner)
                except Exception as exc:
                    row = {"ticket": ref, "diagnosed": False, "ok": False, "expected": f"error: {exc}"}
                row.update(version=args.version, run=run)
                writer.writerow(row)
                fh.flush()
                print(
                    f"{args.version} run {run} {ref}: ok={row['ok']} "
                    f"turns={row.get('turns')} in={row.get('tokens_in')} {row.get('seconds')}s"
                )
    sentry_sdk.flush(10)


if __name__ == "__main__":
    main()
