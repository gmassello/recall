import pytest

from app.agent import loop, tools
from app.config import settings
from app.providers.base import ToolUse, Turn

TICKET = {
    "id": "ticket-1",
    "title": "[software-pc] endless reboot loop",
    "description": "restarts right after the logo, over and over",
    "service": "software-pc",
    "severity": "high",
}

VALID = {
    "root_cause": "Corrupted update database",
    "mitigation_steps": ["Clear the update cache"],
    "confidence": 0.8,
}


def submit(args: dict, use_id: str = "use-1") -> Turn:
    return Turn(tool_uses=[ToolUse(id=use_id, name="submit_diagnosis", args=args)])


class FakeLLM:
    def __init__(self, turns: list[Turn]) -> None:
        self.turns = turns
        self.calls: list[list] = []
        self.offered: list[tuple[str, list[str]]] = []
        self.forced: list[str | None] = []

    def converse(self, system, messages, tools, force=None) -> Turn:
        self.calls.append(list(messages))
        self.offered.append((system, [tool.name for tool in tools]))
        self.forced.append(force)
        return self.turns[min(len(self.calls) - 1, len(self.turns) - 1)]


@pytest.fixture
def citations(monkeypatch):
    recorded: list[list[str]] = []
    monkeypatch.setattr(tools.memory, "cite", lambda ids: recorded.append(list(ids)))
    return recorded


@pytest.fixture
def fake_llm(monkeypatch):
    def _install(turns: list[Turn]) -> FakeLLM:
        llm = FakeLLM(turns)
        monkeypatch.setattr(loop, "get_llm", lambda: llm)
        return llm

    return _install


@pytest.fixture
def no_early_close(monkeypatch):
    monkeypatch.setattr(settings, "agent_close_after_empty", 99)


def test_valid_diagnosis_on_first_attempt(fake_llm):
    fake_llm([submit(VALID)])

    response = loop.handle(TICKET)

    assert response.diagnosis.root_cause == "Corrupted update database"
    assert response.diagnosis.confidence == 0.8


@pytest.mark.parametrize(
    "invalid_args",
    [
        {"root_cause": 123},
        {"confidence": "high"},
        {"mitigation_steps": "not a list"},
        {},
    ],
    ids=["root_cause-numeric", "confidence-string", "steps-not-a-list", "empty"],
)
def test_invalid_arguments_do_not_propagate_an_exception(fake_llm, invalid_args):
    fake_llm([submit(invalid_args)])

    response = loop.handle(TICKET)

    assert response.diagnosis == loop.NO_DIAGNOSIS
    assert [step.via for step in response.evidence] == ["error"] * len(
        response.evidence
    )
    assert response.evidence, "the failed attempt did not land in the evidence"


def test_does_not_diagnose_in_the_same_turn_it_searches(fake_llm, monkeypatch, citations):
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([{"id": "i1"}], "mcp"))
    mixed_turn = Turn(
        tool_uses=[
            ToolUse(id="search", name="search_memory", args={"symptom": "x"}),
            ToolUse(id="diagnose", name="submit_diagnosis", args=VALID),
        ]
    )
    llm = fake_llm([mixed_turn, submit(VALID, use_id="late")])

    response = loop.handle(TICKET)

    deferred = [
        result
        for message in llm.calls[1]
        for result in message.tool_results
        if result.id == "diagnose"
    ]
    assert deferred, "the premature submit_diagnosis did not get its tool_result"
    assert deferred[0].content == loop.PREMATURE_DIAGNOSIS

    assert response.diagnosis.root_cause == "Corrupted update database"
    assert [step.tool for step in response.evidence] == ["search_memory"]


def test_the_model_receives_the_error_and_corrects_itself(fake_llm):
    llm = fake_llm([submit({"root_cause": 123}), submit(VALID, use_id="use-2")])

    response = loop.handle(TICKET)

    assert response.diagnosis.root_cause == "Corrupted update database"

    second_call = llm.calls[1]
    errors = [
        result
        for message in second_call
        for result in message.tool_results
        if "error" in str(result.content)
    ]
    assert errors, "the validation error did not go back to the model as a tool_result"
    assert errors[0].id == "use-1"


def search(use_id: str) -> Turn:
    return Turn(tool_uses=[ToolUse(id=use_id, name="search_memory", args={"symptom": "x"})])


def test_cites_once_per_diagnosis_without_repeating_ids(fake_llm, monkeypatch, citations):
    monkeypatch.setattr(
        loop, "run_tool", lambda name, args: ([{"id": "i1"}, {"id": "i2"}], "mcp")
    )
    fake_llm([search("b1"), search("b2"), submit(VALID)])

    loop.handle(TICKET)

    assert citations == [["i1", "i2"]]


def test_without_recalled_memory_it_does_not_cite(fake_llm, citations):
    fake_llm([submit(VALID)])

    loop.handle(TICKET)

    assert citations == [[]]


def test_a_text_only_turn_asks_for_the_diagnosis_instead_of_stopping(fake_llm, citations):
    llm = fake_llm([Turn(text="I am thinking."), submit(VALID)])

    response = loop.handle(TICKET)

    assert response.diagnosis.root_cause == "Corrupted update database"
    texts = [m.text for m in llm.calls[1] if m.text]
    assert loop.DIAGNOSIS_REQUEST in texts


def test_text_only_until_turns_run_out_gives_no_diagnosis(fake_llm, citations):
    llm = fake_llm([Turn(text="Still thinking.")])

    response = loop.handle(TICKET)

    assert response.diagnosis == loop.NO_DIAGNOSIS
    assert len(llm.calls) == settings.agent_max_turns


def test_error_results_are_marked_is_error(fake_llm, monkeypatch, citations):
    def raises(name, args):
        raise RuntimeError("the tool failed")

    monkeypatch.setattr(loop, "run_tool", raises)
    llm = fake_llm([search("b1"), submit(VALID)])

    loop.handle(TICKET)

    flagged = [
        r for m in llm.calls[1] for r in m.tool_results if r.id == "b1"
    ]
    assert flagged and flagged[0].is_error is True


@pytest.fixture
def traced_spans():
    import sentry_sdk
    from sentry_sdk.transport import Transport

    class DropTransport(Transport):
        def capture_envelope(self, envelope) -> None:
            pass

    spans: list[dict] = []
    sentry_sdk.init(
        dsn="https://public@sentry.invalid/1",
        transport=DropTransport,
        traces_sample_rate=1.0,
        before_send_span=lambda span, hint: spans.append(span),
    )
    yield spans
    sentry_sdk.get_client().close()
    sentry_sdk.init()


def test_the_run_is_traced_as_an_agent_with_chat_and_tool_spans(
    fake_llm, monkeypatch, citations, traced_spans
):
    from app.providers.base import Usage

    search = ToolUse(id="use-0", name="search_memory", args={"symptom": "reboot"})
    first = Turn(
        tool_uses=[search],
        usage=Usage(input_tokens=120, output_tokens=30, reasoning_tokens=10),
        response_model="gemini-test-001",
        finish_reason="STOP",
    )
    second = submit(VALID)
    second.usage = Usage(input_tokens=200, output_tokens=40)
    fake_llm([first, second])
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([], "mcp"))

    loop.handle(TICKET)

    by_op = {}
    for span in traced_spans:
        by_op.setdefault(span["attributes"]["sentry.op"], []).append(span)
    root = by_op["gen_ai.invoke_agent"][0]
    chats = by_op["gen_ai.chat"]
    tools_run = [s["attributes"]["gen_ai.tool.name"] for s in by_op["gen_ai.execute_tool"]]

    assert root["name"] == "invoke_agent recall-triage"
    assert {s["parent_span_id"] for s in chats + by_op["gen_ai.execute_tool"]} == {
        root["span_id"]
    }
    assert [c["attributes"]["gen_ai.usage.input_tokens"] for c in chats] == [120, 200]
    assert chats[0]["attributes"]["gen_ai.usage.reasoning.output_tokens"] == 10
    assert chats[0]["attributes"]["gen_ai.response.model"] == "gemini-test-001"
    assert tools_run == ["search_memory", "submit_diagnosis"]
    assert root["attributes"]["recall.input_tokens"] == 320
    assert root["attributes"]["recall.tool_calls"] == 2
    assert root["attributes"]["recall.diagnosed"] is True
    assert {s["attributes"]["gen_ai.conversation.id"] for s in traced_spans if s["attributes"]["sentry.op"].startswith("gen_ai.")} == {"ticket-1"}


def test_a_failing_tool_marks_its_span_as_error(fake_llm, monkeypatch, citations, traced_spans):
    search = ToolUse(id="use-0", name="search_memory", args={})
    fake_llm([Turn(tool_uses=[search]), submit(VALID)])

    def boom(name, args):
        raise RuntimeError("db down")

    monkeypatch.setattr(loop, "run_tool", boom)

    loop.handle(TICKET)

    failed = [s for s in traced_spans if s["attributes"].get("gen_ai.tool.name") == "search_memory"]
    assert failed[0]["status"] == "error"
    assert failed[0]["attributes"]["error.type"] == "RuntimeError"


def test_the_suite_never_reaches_the_real_sentry_project():
    import app.main  # noqa: F401
    from app.config import Settings

    assert Settings().sentry_dsn == ""


def test_the_final_turn_only_offers_submit_diagnosis(fake_llm, monkeypatch, citations, no_early_close):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    llm = fake_llm([search])
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([], "mcp"))

    loop.handle(TICKET)

    *earlier, (final_system, final_tools) = llm.offered
    assert final_tools == ["submit_diagnosis"]
    assert loop.FINAL_TURN in final_system
    assert all(len(tools) == len(loop.TOOLS) for _, tools in earlier)
    assert all(loop.FINAL_TURN not in system for system, _ in earlier)


def test_a_diagnosis_on_the_final_turn_is_kept(fake_llm, monkeypatch, citations, no_early_close):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    fake_llm([search] * (settings.agent_max_turns - 1) + [submit(VALID)])
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([], "mcp"))

    response = loop.handle(TICKET)

    assert response.diagnosis.root_cause == "Corrupted update database"


def test_query_incidents_caps_the_limit_the_model_asks_for(monkeypatch):
    seen: list[int] = []

    def fake_query(service, severity, limit):
        seen.append(limit)
        return [], "mcp"

    monkeypatch.setattr(tools.memory, "query_incidents", fake_query)

    tools.run_tool("query_incidents", {"limit": 50})
    tools.run_tool("query_incidents", {})

    assert seen == [tools.QUERY_LIMIT_MAX, tools.QUERY_LIMIT_MAX]
    assert tools.QUERY_INCIDENTS.input_schema["properties"]["limit"]["maximum"] == tools.QUERY_LIMIT_MAX


def test_the_final_turn_forces_submit_diagnosis(fake_llm, monkeypatch, citations, no_early_close):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    llm = fake_llm([search])
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([], "mcp"))

    loop.handle(TICKET)

    assert llm.forced == [None] * (settings.agent_max_turns - 1) + ["submit_diagnosis"]


def test_the_final_turn_keeps_the_diagnosis_and_skips_other_tools(
    fake_llm, monkeypatch, citations, no_early_close):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    final = Turn(
        tool_uses=[
            ToolUse(id="use-9", name="query_incidents", args={}),
            ToolUse(id="use-10", name="submit_diagnosis", args=VALID),
        ]
    )
    fake_llm([search] * (settings.agent_max_turns - 1) + [final])
    ran: list[str] = []
    monkeypatch.setattr(loop, "run_tool", lambda name, args: (ran.append(name) or [], "mcp"))

    response = loop.handle(TICKET)

    assert response.diagnosis.root_cause == "Corrupted update database"
    assert "query_incidents" not in ran
    assert all(step.tool != "query_incidents" for step in response.evidence)


def test_a_tool_on_the_final_turn_is_not_run_and_is_traced(
    fake_llm, monkeypatch, citations, traced_spans, no_early_close):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    fake_llm([search])
    ran: list[str] = []
    monkeypatch.setattr(loop, "run_tool", lambda name, args: (ran.append(name) or [], "mcp"))

    response = loop.handle(TICKET)

    assert response.diagnosis == loop.NO_DIAGNOSIS
    assert len(ran) == settings.agent_max_turns - 1
    skipped = [s for s in traced_spans if s["attributes"].get("error.type") == "tool_not_offered"]
    assert len(skipped) == 1


def test_one_empty_lookup_makes_the_next_turn_final(fake_llm, monkeypatch, citations, traced_spans):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    llm = fake_llm([search, submit(VALID)])
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([], "mcp"))

    response = loop.handle(TICKET)

    assert llm.forced == [None, "submit_diagnosis"]
    assert response.diagnosis.root_cause == "Corrupted update database"
    root = next(s for s in traced_spans if s["attributes"].get("sentry.op") == "gen_ai.invoke_agent")
    assert root["attributes"]["recall.close_reason"] == "empty_memory"
    assert root["attributes"]["recall.empty_results"] == 1


def test_an_empty_search_filtered_by_service_does_not_close(fake_llm, monkeypatch, citations, traced_spans):
    narrow = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={"service": "software-laptop"})])
    wide = Turn(tool_uses=[ToolUse(id="use-1", name="search_memory", args={})])
    llm = fake_llm([narrow, wide, submit(VALID)])
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([], "mcp"))

    loop.handle(TICKET)

    assert llm.forced == [None, None, "submit_diagnosis"]
    root = next(s for s in traced_spans if s["attributes"].get("sentry.op") == "gen_ai.invoke_agent")
    assert root["attributes"]["recall.close_reason"] == "empty_memory"
    assert root["attributes"]["recall.narrow_empty_results"] == 1
    assert root["attributes"]["recall.empty_results"] == 1


def test_a_wider_search_after_a_narrow_empty_one_is_the_last(fake_llm, monkeypatch, citations, traced_spans):
    narrow = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={"service": "software-laptop"})])
    wide = Turn(tool_uses=[ToolUse(id="use-1", name="search_memory", args={})])
    llm = fake_llm([narrow, wide, submit(VALID)])
    monkeypatch.setattr(
        loop, "run_tool", lambda name, args: ([] if args.get("service") else [{"id": "inc-1", "score": 0.3}], "mcp")
    )

    loop.handle(TICKET)

    assert llm.forced == [None, None, "submit_diagnosis"]
    root = next(s for s in traced_spans if s["attributes"].get("sentry.op") == "gen_ai.invoke_agent")
    assert root["attributes"]["recall.close_reason"] == "widened_search"
    assert root["attributes"]["recall.narrow_empty_results"] == 1


def test_lookups_with_rows_do_not_close_early(fake_llm, monkeypatch, citations):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    llm = fake_llm([search])
    monkeypatch.setattr(loop, "run_tool", lambda name, args: ([{"id": "inc-1", "score": 0.3}], "mcp"))

    loop.handle(TICKET)

    assert llm.forced == [None] * (settings.agent_max_turns - 1) + ["submit_diagnosis"]


def test_a_failing_lookup_does_not_count_as_empty(fake_llm, monkeypatch, citations):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    llm = fake_llm([search])

    def boom(name, args):
        raise RuntimeError("db down")

    monkeypatch.setattr(loop, "run_tool", boom)

    loop.handle(TICKET)

    assert llm.forced[:2] == [None, None]


def test_two_failed_lookups_close_early_and_say_so(fake_llm, monkeypatch, citations, traced_spans):
    search = Turn(tool_uses=[ToolUse(id="use-0", name="search_memory", args={})])
    llm = fake_llm([search, search, submit(VALID)])

    def timeout(name, args):
        raise TimeoutError("lookup timed out")

    monkeypatch.setattr(loop, "run_tool", timeout)

    loop.handle(TICKET)

    assert llm.forced == [None, None, "submit_diagnosis"]
    root = next(s for s in traced_spans if s["attributes"].get("sentry.op") == "gen_ai.invoke_agent")
    assert root["attributes"]["recall.close_reason"] == "lookup_failed"
    assert root["attributes"]["recall.failed_lookups"] == 2
    assert root["attributes"]["recall.empty_results"] == 0
    final = [s for s in traced_spans if s["attributes"].get("recall.final_turn")]
    assert loop.LOOKUP_FAILED in final[-1]["attributes"]["gen_ai.system_instructions"]


def test_sentry_never_collects_the_visitor_ip(monkeypatch):
    import importlib

    import sentry_sdk

    import app.main

    seen: dict = {}
    monkeypatch.setattr(app.main.settings, "sentry_dsn", "https://public@sentry.invalid/1")
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: seen.update(kw))
    importlib.reload(app.main)

    assert seen["data_collection"]["user_info"] is False
