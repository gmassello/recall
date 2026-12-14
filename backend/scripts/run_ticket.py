import argparse
import time

import sentry_sdk

from app import db, tickets
from app.agent import loop
from app.providers.registry import get_llm


class CountingLLM:
    def __init__(self, llm) -> None:
        self.llm = llm
        self.model = getattr(llm, "model", "unknown")
        self.provider = getattr(llm, "provider", "unknown")
        self.turns = []

    def converse(self, system, messages, tools, force=None):
        turn = self.llm.converse(system, messages, tools, force=force)
        self.turns.append(turn)
        return turn


def find_ticket(ref: str) -> dict:
    rows = db.fetch(
        "SELECT id::STRING AS id FROM tickets WHERE external_id = %s OR id::STRING = %s",
        (ref, ref),
    )
    if not rows:
        raise SystemExit(f"Ticket not found: {ref}")
    return tickets.source.get(rows[0]["id"])


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run one ticket through the agent without saving anything."
    )
    parser.add_argument("ticket", help="external id (TKT-003) or UUID")
    parser.add_argument("--sentry", action="store_true", help="send the trace to Sentry")
    args = parser.parse_args()

    if args.sentry:
        import app.main  # noqa: F401

        if not sentry_sdk.get_client().is_active():
            raise SystemExit("SENTRY_DSN is empty: --sentry needs it in backend/.env")

    ticket = find_ticket(args.ticket)
    llm = CountingLLM(get_llm())
    loop.get_llm = lambda: llm

    print(f"{args.ticket}: {ticket['title']}")
    start = time.time()
    for kind, event in loop.handle_events(ticket):
        elapsed = time.time() - start
        if kind == "evidence":
            print(f"{elapsed:6.1f}s  {event.tool:<17} {event.via:<8} {event.args}")
            continue
        usages = [t.usage for t in llm.turns if t.usage]
        print(
            f"{elapsed:6.1f}s  done: confidence {event.diagnosis.confidence}, "
            f"{len(event.evidence)} tools, {len(llm.turns)} model turns"
        )
        if usages:
            print(
                f"tokens: in {sum(u.input_tokens for u in usages)}, "
                f"out {sum(u.output_tokens for u in usages)} "
                f"(reasoning {sum(u.reasoning_tokens for u in usages)})"
            )
        print(f"root cause: {event.diagnosis.root_cause}")

    if args.sentry:
        sentry_sdk.flush(10)


if __name__ == "__main__":
    main()
