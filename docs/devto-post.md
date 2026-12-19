---
title: "My AI agent kept searching and never answered. Sentry showed me why"
published: true
# Published 2026-12-15: https://dev.to/gmassello/my-ai-agent-kept-searching-and-never-answered-sentry-showed-me-why-53hp
tags: devchallenge, sentrychallenge, ai, python
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02).*

## What I Built

**recall** helps the person on call fix problems faster.

A ticket comes in, for example "a PC keeps restarting after last night's update". An AI agent looks for similar problems that were already solved and writes a diagnosis: what went wrong, how to fix it, how sure it is, and which past problem it used.

The agent has three tools:

- **search memory:** finds past problems that look like this one;
- **query incidents:** looks up past problems with filters, like "only PCs";
- **submit diagnosis:** gives the final answer. This is the only way to finish.

One rule matters a lot: if nothing similar was ever solved, the agent must say "I don't know" instead of making something up.

**Built before, credited.** I first made recall for the CockroachDB × AWS hackathon: the agent, its memory and the deploy. Everything in this post is new for this challenge:

- tracing the agent with Sentry;
- the two fixes the traces led me to;
- a test of 72 runs, before and after the fixes.

## Demo

{% embed https://youtu.be/EqbpnNzfjaY %}

Try it live: https://d2n13wfb8jv9v.cloudfront.net. No login: open a ticket and press **Diagnose**. Every run shows up in Sentry.

## Code

https://github.com/gmassello/recall

All the tracing code is in one file: [`backend/app/agent/loop.py`](https://github.com/gmassello/recall/blob/main/backend/app/agent/loop.py). The test script is [`backend/scripts/eval_tickets.py`](https://github.com/gmassello/recall/blob/main/backend/scripts/eval_tickets.py), and the results are in [`docs/sentry-eval.md`](https://github.com/gmassello/recall/blob/main/docs/sentry-eval.md).

## How Sentry Helped, in Short

1. Sentry recorded every run of the agent: each call to the AI model, each tool it used, the tokens and the cost.
2. Each ticket became one conversation, so every attempt on the same ticket shows up together.
3. In testing, 5 of 36 runs ended with no answer, and the traces showed why.
4. The agent kept repeating searches that found nothing, the conversation grew to 6.6K tokens, and it ran out of turns.
5. One tool call asked for 50 rows at once and filled the conversation for nothing.
6. Even when I offered only the "give your answer" tool, the model called a different one.
7. So I made the last turn always give an answer, capped lookups at 10 rows, and stop early when there is nothing to find.
8. Running each version under its own Sentry environment let me compare before and after: 36 of 36 answered, 25% fewer tokens, 17% faster, about $0.60 for all the tests.
9. The traces also show what is still expensive: on two tickets the searches find similar but useless problems, so the early stop never kicks in.
10. And Sentry caught a privacy issue: the public demo was storing each visitor's IP address. I turned that off.

## How I Traced My Agent with Sentry

I added the tracing by hand with the Sentry Python SDK. Each run records three kinds of steps:

- **the whole run** (`gen_ai.invoke_agent`). The ticket id is the conversation id, so each ticket is one conversation in Sentry;
- **each call to the AI model** (`gen_ai.chat`): what it was sent, what it answered, which model answered, and how many tokens it used;
- **each tool call** (`gen_ai.execute_tool`): what the agent asked for and what it got back.

This is how a model call is recorded:

```python
with sentry_sdk.start_span(
    name=f"chat {model}",
    parent_span=root,
    attributes={
        "sentry.op": "gen_ai.chat",
        "gen_ai.operation.name": "chat",
        "gen_ai.input.messages": _trace_messages(messages),
    },
) as span:
    turn = llm.converse(system, messages, offered, force=...)
    span.set_attribute("gen_ai.usage.input_tokens", turn.usage.input_tokens)
    span.set_attribute("gen_ai.usage.output_tokens", turn.usage.output_tokens)
```

The agent can run on Gemini, Claude or Bedrock, so all the tracing sits in one place. The model code only reports how many tokens it used.

Two things tripped me up:

- **Every model call showed up twice.** Sentry's own automatic tracing for Gemini and Claude was recording the same call again, so I turned it off.
- **Visitor IPs.** The demo is public, and Sentry was saving each visitor's IP address as the "user". One setting turned it off (`data_collection={"user_info": False}`), and a test makes sure it stays off.

## What the Traces Showed

### 1. How the agent performs

A good run, like the one in the video, takes about 9 seconds:

- 3 calls to the AI model: search memory → query incidents → submit diagnosis;
- 4.3K tokens in total, under one cent.

Sentry's Agents page shows the cost, the runs and the tool calls. Inside a conversation you can watch it grow with each step: 625 → 1.4K → 2.2K tokens.

### 2. What went wrong

To measure the agent, I ran each of my 12 test tickets 3 times. **5 of the 36 runs never gave an answer.** In Sentry, all five looked the same:

- six calls to the AI model and no final answer;
- the conversation getting bigger every step: 643 → 1.4K → 2.2K → 2.7K → 4K → 6.6K tokens;
- searches that found nothing, then rephrased and repeated, once asking for 50 rows;
- the run hitting the limit of 6 steps.

The agent never decided it had enough. For a ticket with no past match, that is the worst behavior: the right answer is "nothing similar in memory", and it should come fast.

My first fix was to offer only the "submit diagnosis" tool on the last step. The traces showed that was not enough: the model called "query incidents" anyway, even though it was not offered.

### 3. How I fixed it

1. **The last step must answer.** On the last step, the model is told it has to call "submit diagnosis". If it asks for any other tool, that tool does not run, and Sentry shows it as `tool_not_offered`.
2. **Stop early when memory is empty.** After 2 searches find nothing, the next step is the last one.
3. **At most 10 rows per lookup**, so one call cannot flood the conversation.

Then I ran the same 36 tests again:

| | before | after | change |
|---|---|---|---|
| runs with a correct answer | 31 of 36 | **36 of 36** | no more runs without an answer |
| tokens sent to the model | 271K | 203K | **25% fewer** |
| tool calls | 112 | 87 | 22% fewer |
| seconds per run | 20.4 | 17.0 | 17% faster |

The tickets that already worked still find the same past problems. All 72 runs cost about $0.60.

## Traces and Screenshots

**The Agents page.** Cost, runs and tool calls, and the conversation for the demo ticket.

![Sentry Agents page](1-agents.png)

**One run, step by step.** The selected model call shows the model (`gemini-3.8-flash`), 533 tokens in, 94 out, and the cost.

![One run with token usage](2-conversation-chat.png)

**A tool call.** "search memory": what the agent asked for and the past problems it got back.

![A tool call and its result](3-tool-call.png)

**Before the fix.** Six model calls, the conversation growing to 6.6K tokens, a lookup asking for 50 rows, and no final answer.

![A run before the fix](4-before-fix.png)

**After the fix.** The same ticket: lookups capped at 10 rows, and the run ends with "submit diagnosis".

![The same ticket after the fix](5-after-fix.png)

## Bonus

- **Conversations:** each ticket is one conversation in Sentry, so all its runs show up together.
- **Broken tool calls:** when the model asks for a tool it was not given, Sentry shows it as `tool_not_offered` instead of the tool running anyway.
- **Wasted tokens:** the traces showed conversations growing to 6.6K tokens on runs that never answered. The fix cut the tokens sent to the model by 25%.

## Update: what the comments changed

Three readers asked good questions in the comments. Each one turned into a test, and Sentry traces answered each test.

1. **One empty search instead of two.** In the traces, a second search never found the real cause. With one, all 36 runs still answered, and tickets with no past match finished in fewer steps.
2. **A wrong category.** Then I filed a ticket under the wrong category on purpose. The agent searched only there, found nothing, and gave up: 0 of 3. Now, if a search inside the category finds nothing, the agent gets one more search across everything, and then it must answer. The misfiled ticket now finds the right past problem 3 of 3 times.
3. **Was the evidence enough?** I now check apart whether the agent found the right past problem and whether it was sure. In 108 runs it was never sure without the right evidence.
4. **"Nothing found" vs. "couldn't search."** I made every search fail on purpose. Before, the agent retried for 5 steps and said "no precedent", which was wrong. Now it stops after 2 failed searches and says it could not read its memory. Sentry shows each case with its own closing reason.

All 36 runs still answer. The details and numbers are in `docs/sentry-eval.md`.
