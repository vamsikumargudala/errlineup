# errlineup design (draft 1)

Status: draft, not reviewed yet.

## Problem

People often meet an error message without its traceback: in an API response, a log line, an alert title, a customer's screenshot. "ValueError: invalid input" is useless there, and nobody notices until the night it matters. Linters check how a message is written. Nothing checks whether it can be understood.

## Idea

Treat the message as a witness statement and the places that could have raised it as suspects. Show a reader the message and four suspects from the same codebase. If the reader can't pick the right one, the message doesn't say what went wrong.

The reader is a local AI model, or you.

## Parts

1. **Scanner.** Reads Python source with `ast`. For each `raise` it records the message and the condition that leads to it.
2. **Provable findings.** No AI needed:
   - `silent`: the error has no message.
   - `twin`: the same message is raised for different conditions. Two errors with the same condition text count as the same cause.
   - `withheld`: the condition tests a value that the message never mentions.
3. **Lineup.** For each message, pick the three most similar other errors as decoys and ask the model which of the four caused it. Three rounds, shuffled at random. The model may answer "not sure". Two right answers out of three is a pass.
4. **AI.** One HTTP call to Ollama per question. The reply is a letter.
5. **Dashboard.** A local web page with the results, plus a page where you play the lineup yourself.
6. **Storage.** SQLite, so unchanged questions aren't asked twice.

## What the model sees

The message with its placeholders, for example `invalid port {port}`, and four cards such as "In `Server.bind`, when `port > 65535`".

## Interfaces

- `errlineup scan PATH`: provable findings, exit code 1 if there are any.
- `errlineup lineup PATH --model NAME`: runs the AI lineup, exit code 1 if any message fails.
- `errlineup serve PATH`: the dashboard.

## Principles

- No runtime dependencies. It reads your source, so there should be little to audit.
- Everything runs on your machine.
- Python only in the first version.
