import json
import logging
from collections.abc import Iterator
from typing import Any

import sentry_sdk
from pydantic import ValidationError

from app.agent.tools import SUBMIT_DIAGNOSIS, TOOLS, cite_recalled, run_tool
from app.config import settings
from app.models import Diagnosis, EvidenceStep, HandleResponse, RelevantIncident
from app.providers.base import Message, ToolResult, ToolUse, Turn
from app.providers.registry import get_llm

log = logging.getLogger(__name__)

SYSTEM = """You are the technician at a computer and phone repair shop. You get the
ticket of a device that came into the shop and you have to diagnose it using the
memory of past repairs.

Procedure:
1. Use search_memory with the symptom from the ticket. It is your main source.
2. If you need to see what was repaired before in that area, use query_incidents.
3. You ALWAYS finish by calling submit_diagnosis.

The rule that never breaks: if memory returned nothing similar, say so in root_cause
and set a low confidence. An "I have no precedent for this" is a correct answer; a
made-up root cause is not. A lookup that returns an error is not "nothing similar":
memory could not be read, and that is what you report. A search filtered by service
that comes back empty does not mean there is no precedent: the ticket may be filed
under the wrong service, so search once more without the service filter. That wider
search is your last one."""

NO_CONTENT = "(no content)"

FINAL_TURN = """

This is your final turn and submit_diagnosis is the only tool left. Call it now
with what you have. If memory had nothing similar, say so in root_cause and set a
low confidence."""

LOOKUP_FAILED = """

Memory could not be read: the lookups failed. Say that in root_cause, do not claim
there is no precedent, and set a low confidence."""

TOOL_NOT_OFFERED = {
    "error": "Only submit_diagnosis was available on the final turn; this call was not run."
}

DIAGNOSIS_REQUEST = (
    "You did not call any tool. If you already have what you need, call "
    "submit_diagnosis; if you are missing context, use search_memory or query_incidents."
)

PREMATURE_DIAGNOSIS = {
    "error": (
        "You called submit_diagnosis in the same turn as other tools, so you have "
        "not seen what they returned yet. The diagnosis was discarded. Review the "
        "results of this turn and call submit_diagnosis again."
    )
}

NO_DIAGNOSIS = Diagnosis(
    root_cause="The agent did not reach a diagnosis within the turn limit.",
    mitigation_steps=["Review the ticket manually."],
    confidence=0.0,
)


def _prompt(ticket: dict) -> str:
    return (
        f"Ticket: {ticket['title']}\n"
        f"Service: {ticket.get('service') or 'unknown'}\n"
        f"Severity: {ticket.get('severity') or 'unknown'}\n"
        f"Symptom: {ticket.get('description') or ticket['title']}"
    )


def _best_incident(evidence: list[EvidenceStep]) -> RelevantIncident | None:
    hits = [
        row
        for step in evidence
        if step.tool == "search_memory" and isinstance(step.returned, list)
        for row in step.returned
        if isinstance(row, dict) and "score" in row
    ]
    if not hits:
        return None
    best = min(hits, key=lambda row: row["score"])
    return RelevantIncident(
        id=best["id"], title=best.get("title", ""), score=best["score"]
    )


AgentEvent = tuple[str, EvidenceStep | HandleResponse]

AGENT_NAME = "recall-triage"


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _trace_parts(text: str | None, uses: list[ToolUse]) -> list[dict]:
    parts: list[dict] = [{"type": "text", "content": text}] if text else []
    parts += [
        {"type": "tool_call", "id": u.id, "name": u.name, "arguments": u.args}
        for u in uses
    ]
    return parts


def _trace_messages(messages: list[Message]) -> str:
    return _dumps(
        [
            {
                "role": "tool" if m.tool_results else m.role,
                "parts": _trace_parts(m.text, m.tool_uses)
                + [
                    {"type": "tool_call_response", "id": r.id, "response": r.content}
                    for r in m.tool_results
                ],
            }
            for m in messages
        ]
    )


def _trace_turn(span, turn: Turn, totals: dict[str, int]) -> None:
    span.set_attribute(
        "gen_ai.output.messages",
        _dumps([{"role": "assistant", "parts": _trace_parts(turn.text, turn.tool_uses)}]),
    )
    if turn.response_model:
        span.set_attribute("gen_ai.response.model", turn.response_model)
    if turn.finish_reason:
        span.set_attribute("gen_ai.response.finish_reasons", [turn.finish_reason])
    if turn.usage is None:
        return
    usage = turn.usage
    span.set_attributes(
        {
            "gen_ai.usage.input_tokens": usage.input_tokens,
            "gen_ai.usage.output_tokens": usage.output_tokens,
            "gen_ai.usage.total_tokens": usage.input_tokens + usage.output_tokens,
            "gen_ai.usage.reasoning.output_tokens": usage.reasoning_tokens,
            "gen_ai.usage.cache_read.input_tokens": usage.cached_tokens,
        }
    )
    totals["recall.input_tokens"] += usage.input_tokens
    totals["recall.output_tokens"] += usage.output_tokens
    totals["recall.reasoning_tokens"] += usage.reasoning_tokens


def _tool_span(base: dict, parent, use: ToolUse):
    return sentry_sdk.start_span(
        name=f"execute_tool {use.name}",
        attributes={
            **base,
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": use.name,
            "gen_ai.tool.call.arguments": _dumps(use.args),
        },
        parent_span=parent,
    )


def _fail(span, error_type: str, result: Any) -> None:
    span.status = "error"
    span.set_attribute("error.type", error_type)
    span.set_attribute("gen_ai.tool.call.result", _dumps(result))


def handle(ticket: dict) -> HandleResponse:
    *_, (_, result) = handle_events(ticket)
    return result


def handle_events(ticket: dict) -> Iterator[AgentEvent]:
    llm = get_llm()
    model = getattr(llm, "model", "unknown")
    base = {
        "gen_ai.agent.name": AGENT_NAME,
        "gen_ai.provider.name": getattr(llm, "provider", "unknown"),
        "gen_ai.request.model": model,
        "gen_ai.conversation.id": str(ticket["id"]),
    }
    root = sentry_sdk.start_span(
        name=f"invoke_agent {AGENT_NAME}",
        attributes={
            **base,
            "sentry.op": "gen_ai.invoke_agent",
            "gen_ai.operation.name": "invoke_agent",
            "recall.ticket.service": ticket.get("service") or "unknown",
        },
        active=False,
    )
    totals = {
        "recall.input_tokens": 0,
        "recall.output_tokens": 0,
        "recall.reasoning_tokens": 0,
        "recall.turns": 0,
        "recall.tool_calls": 0,
    }
    try:
        yield from _run(ticket, llm, model, base, root, totals)
    except Exception as exc:
        root.status = "error"
        root.set_attribute("error.type", type(exc).__name__)
        raise
    finally:
        root.set_attributes(totals)
        root.end()
        # ponytail: blocking flush so a frozen Lambda does not keep the spans; up to 2 s at stream end, move to a Lambda extension if it shows
        sentry_sdk.flush(timeout=2)


def _run(ticket, llm, model, base, root, totals) -> Iterator[AgentEvent]:
    messages = [Message(role="user", text=_prompt(ticket))]
    evidence: list[EvidenceStep] = []
    diagnosis: Diagnosis | None = None

    def emit(use, returned, via: str, results: list[ToolResult]) -> EvidenceStep:
        step = EvidenceStep(tool=use.name, via=via, args=use.args, returned=returned)
        evidence.append(step)
        results.append(
            ToolResult(id=use.id, content=returned, is_error=via == "error")
        )
        return step

    empty = failed = narrow_empty = 0
    last = early = failing = empty_close = widened = False
    for turn_index in range(settings.agent_max_turns):
        totals["recall.turns"] += 1
        last = turn_index == settings.agent_max_turns - 1
        failing = not last and failed >= settings.agent_close_after_failed
        empty_close = not last and empty >= settings.agent_close_after_empty
        early = not last and (failing or empty_close or widened)
        final = last or early
        system = SYSTEM + FINAL_TURN + (LOOKUP_FAILED if failing else "") if final else SYSTEM
        offered = [SUBMIT_DIAGNOSIS] if final else TOOLS
        with sentry_sdk.start_span(
            name=f"chat {model}",
            attributes={
                **base,
                "sentry.op": "gen_ai.chat",
                "gen_ai.operation.name": "chat",
                "gen_ai.request.max_tokens": settings.max_tokens,
                "gen_ai.system_instructions": system,
                "gen_ai.tool.definitions": _dumps(
                    [{"name": t.name, "description": t.description} for t in offered]
                ),
                "gen_ai.input.messages": _trace_messages(messages),
                "recall.final_turn": final,
                "recall.forced_tool": SUBMIT_DIAGNOSIS.name if final else "",
            },
            parent_span=root,
        ) as span:
            turn = llm.converse(
                system, messages, offered, force=SUBMIT_DIAGNOSIS.name if final else None
            )
            _trace_turn(span, turn, totals)
        if turn.truncated:
            log.warning(
                "The provider truncated the turn at max_tokens=%s: the tool_use may be missing",
                settings.max_tokens,
            )
        if not turn.tool_uses:
            messages.append(Message(role="assistant", text=turn.text or NO_CONTENT))
            messages.append(Message(role="user", text=DIAGNOSIS_REQUEST))
            continue

        messages.append(
            Message(role="assistant", text=turn.text or None, tool_uses=turn.tool_uses)
        )
        results: list[ToolResult] = []
        uses = turn.tool_uses
        if final:
            for use in uses:
                if use.name != SUBMIT_DIAGNOSIS.name:
                    totals["recall.tool_calls"] += 1
                    with _tool_span(base, root, use) as span:
                        _fail(span, "tool_not_offered", TOOL_NOT_OFFERED)
            uses = [use for use in uses if use.name == SUBMIT_DIAGNOSIS.name]
        has_other_tools = any(use.name != SUBMIT_DIAGNOSIS.name for use in uses)
        for use in uses:
            totals["recall.tool_calls"] += 1
            if use.name == SUBMIT_DIAGNOSIS.name:
                with _tool_span(base, root, use) as span:
                    if has_other_tools:
                        _fail(span, "premature_diagnosis", PREMATURE_DIAGNOSIS)
                        results.append(
                            ToolResult(
                                id=use.id,
                                content=PREMATURE_DIAGNOSIS,
                                is_error=True,
                            )
                        )
                        continue
                    try:
                        diagnosis = Diagnosis.model_validate(use.args)
                    except ValidationError as exc:
                        log.warning("submit_diagnosis with invalid arguments: %s", exc)
                        returned = {"error": str(exc)}
                        _fail(span, "invalid_diagnosis", returned)
                        step = emit(use, returned, "error", results)
                    else:
                        root.set_attribute("recall.confidence", diagnosis.confidence)
                        continue
                yield ("evidence", step)
                continue
            with _tool_span(base, root, use) as span:
                try:
                    returned, via = run_tool(use.name, use.args)
                except Exception as exc:
                    log.exception("Tool %s failed", use.name)
                    returned, via = {"error": str(exc)}, "error"
                    _fail(span, type(exc).__name__, returned)
                else:
                    span.set_attribute("gen_ai.tool.call.result", _dumps(returned))
                span.set_attribute("recall.read_path", via)
                if via == "error":
                    failed += 1
                elif returned == [] and use.args.get("service"):
                    narrow_empty += 1
                elif returned == []:
                    empty += 1
                if via != "error" and narrow_empty and not use.args.get("service"):
                    widened = True
                step = emit(use, returned, via, results)
            yield ("evidence", step)

        if diagnosis is not None:
            break
        messages.append(Message(role="user", tool_results=results))

    root.set_attribute("recall.diagnosed", diagnosis is not None)
    root.set_attribute("recall.empty_results", empty)
    root.set_attribute("recall.failed_lookups", failed)
    root.set_attribute("recall.narrow_empty_results", narrow_empty)
    root.set_attribute(
        "recall.close_reason",
        "turn_limit"
        if diagnosis is None or last
        else "lookup_failed"
        if failing
        else "empty_memory"
        if empty_close
        else "widened_search"
        if early
        else "diagnosis",
    )
    cite_recalled(evidence)
    yield (
        "result",
        HandleResponse(
            ticket_id=ticket["id"],
            diagnosis=diagnosis or NO_DIAGNOSIS,
            most_relevant_incident=_best_incident(evidence),
            evidence=evidence,
        ),
    )
