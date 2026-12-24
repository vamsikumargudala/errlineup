# errlineup design (version 2)

Status: approved after [review](DESIGN_REVIEW.md). Changes from draft 1 are tagged R1 to R18.

## Problem

People often meet an error message without its traceback: in an API response, a log line, an alert title, a customer's screenshot. "ValueError: invalid input" is useless there, and nobody notices until the night it matters. Linters check how a message is written. Nothing checks whether it can be understood.

## Idea

Treat the message as a witness statement and the places that could have raised it as suspects. Show a reader the message and four suspects from the same codebase. If the reader can't pick the right one, the message doesn't say what went wrong.

The reader is a local AI model, or you.

## Flow

```
source files
    |  scanner.py      finds every error and its trigger
    |  errortext.py    works out the text its class shows
    v
  sites  ----------->  findings.py    silent, twin, withheld  (proven or advice, no AI)
    |
    |  lineup.py       truth + 3 most confusable others, 4 rotations
    v
 questions --------->  witness.py     Ollama or OpenAI-compatible
    |                      ^
    |  trial.py            |  controls.py: 24 questions the model must pass first
    v
 verdicts  --------->  store.py (SQLite cache and history)
    |
    v
 report.py, cli.py, web/
```

## Terms

| Term | Meaning |
| --- | --- |
| Site | One place that raises or logs an error |
| Statement | What a reader sees: `ValueError: invalid port <value>` |
| Card | What the lineup shows for a suspect: ``In `Server.bind`, when `port > 65535` `` |
| Cause | The nearest condition that leads to the error |
| Witness | Whoever picks a suspect |

## Scanner

Uses `ast` only and never imports or runs your code.

**Messages.** Literals, f-strings, `%`, `.format()`, `+`, `msg = ...` before the raise, `+=`, module constants, and `detail=`/`message=` keywords. Values become `<value>` (R3). When a text only sometimes gets something added, as in `if hint: msg += hint`, the certain part is kept and ends in `<value>`. A message without any known words, such as `ValueError(str(exc))`, is "dynamic": it is counted and not judged (R14).

**Exception classes.** Many projects decide the text inside the class (R5), so its `__init__` and `__str__` are followed the way Python would: parents in Python's order, `super()`, `*args`, `self.args`, attributes, and any `if` whose outcome is certain from the arguments. Names are looked up through the file's imports. A library's class can't be seen into, so its first sentence and HTTP status are a guess, and without arguments its text counts as unknown.

**Conditions.** Enclosing `if`/`elif`/`else`, `while`, `match`, `except`, `for ... else`, and `assert`. If there are none, earlier exits in the function are used: "none of these was true: ...".

**Skipped (R6).** Bare re-raise, errors caught in the same function, `NotImplementedError` and iteration or exit signals, built-ins raised without a message inside dunder methods, `logger.exception`, test files, and lines marked `# errlineup: ignore`.

## Findings without AI

| Code | Meaning | Fails the build |
| --- | --- | --- |
| `silent` | Built-in exception or log call with no message. Overlaps with flake8-errmsg EM105 | yes |
| `twin` | One fixed text for unrelated checks, and the text names none of them (R12) | when the text only says that something went wrong, such as "invalid input" (R18) |
| `withheld` | The condition compares a value the message never mentions | with `--strict` |

Two sites have the same cause when their nearest condition is the same text and they either say the same thing (R11) or sit in the same function, such as a log call followed by a raise. `withheld` only looks at comparisons where the value can't be known from the condition: `<`, `>`, `!=`, `not in`, `not isinstance`. A message that already states the limit is left alone. It never suggests a name that looks like a secret (R7).

## Lineup

- Four suspects: the true site and three decoys. Errors of the same type come first (R16), then those whose cards fit the message best. A site with the same cause or the same message is never used as a decoy, because that would make the question impossible.
- Four rounds. The order is fixed by the site's fingerprint and rotated once per round, so every suspect stands in every position exactly once (R1).
- Forced choice (R4). Pass mark 3 of 4.
- Silent errors, and twins that fail the build, are already proven. No question is asked about them.
- Fewer than four distinct causes in a project means no lineup. It is reported as "not judged".

## Witnesses

A witness is anything with an `identity` and a `pick(question) -> letter` method.

| Witness | How |
| --- | --- |
| `ollama` (default) | `POST /api/chat` with a JSON schema that only allows A to D, temperature 0, fixed seed |
| `openai` | `POST /v1/chat/completions`, for llama.cpp, LM Studio, vLLM and similar |

Both must first solve 21 of 24 control lineups (R2). These are real messages from packages that no model knows yet, and a strong reader placed every one of them blind (R17). A witness that only matches words is turned away (R13). Non-local hosts are refused without `--allow-remote` (R9).

An answer is cached under a hash of the prompt version, the witness identity (with the model digest for Ollama) and the full question. Decoys are chosen by their cards alone, so editing one message only re-asks that message's four questions.

## Commands

| Command | Purpose | Exit codes |
| --- | --- | --- |
| `errlineup scan` | Findings without AI | 0 clean, 1 findings, 2 usage or file problem |
| `errlineup lineup` | AI verdicts | as above, plus 3 when the model isn't qualified or can't be reached |
| `errlineup show FILE:LINE` | The exact question the model gets | 0 or 2 |
| `errlineup serve` | Dashboard and playable lineup | 0 or 2 |

`--baseline` accepts today's findings so only new ones fail.

## Dashboard

Standard library HTTP server with one static page, no build step and no external assets. It has two views: results, and a lineup you play yourself, which gives a human score to compare with the model's. Security rules are in R10.

## Constraints

- No runtime dependencies. It reads your source, so there should be little to audit.
- Python 3.11 or newer. 3.10 is past its end of life.
- Nothing leaves the machine by default.
