# Design review

Reviewer: Claude, reviewing its own draft 1. Dates: 24 and 25 December 2026.

To keep a self-review honest, claims were checked against real code where possible. The sample is 19 installed packages from PyPI (requests, click, flask, httpx, fastapi, starlette, urllib3, werkzeug, jinja2, pydantic, rich, typer, uvicorn, marshmallow, celery, langgraph, langchain-core, boto3, botocore) with 3,615 `raise` statements.

Outcome: **draft 1 rejected**. Ten changes are required, listed as R1 to R10. One suspected problem (R11) turned out to be wrong and the draft's rule stays. R12 to R18 were found later, while building and testing.

## Changes required

### R1. Guessing passes too often
Two right answers out of three is a pass in the draft. With four suspects, pure guessing passes 15.6% of messages. A model that always answers "A" also passes 15.6%, measured over 200,000 simulated messages, because shuffles are random.

**Change:** ask four rounds and rotate the suspects so each one stands in each position exactly once. A model that always gives the same letter then scores exactly 1 of 4, never more. The pass mark becomes 3 of 4, which a guesser reaches 5.1% of the time.

### R2. A weak model would blame good messages
Small local models are often bad at this task. The draft would report their confusion as if your messages were at fault. This is the most serious flaw, because the tool would look as if it worked.

**Change:** qualify the model first. It gets 12 control lineups whose messages are clear, and must get 9 right. A guesser manages that 0.04% of the time, and a reader who is right 90% of the time passes 97% of the time. A model that fails is refused, and no verdicts are given. (R17 replaced these controls and numbers.)

### R3. The prompt leaks what a real reader wouldn't have
The draft shows `invalid port {port}`. The variable name is a hint that nobody sees in production.

**Change:** show `invalid port <value>`. The prompt also never contains file names, line numbers or the message of any other suspect.

### R4. "Not sure" hides information
With an opt-out, a cautious model fails messages it could have identified, and we lose the most useful output, which is what the message was confused with.

**Change:** forced choice. The report names the suspect picked most often by mistake.

### R5. A fifth of messages would be missed
762 of 3,615 raises (21%) pass a variable, as in `msg = "..."; raise ValueError(msg)`. Ruff's EM101 rule tells people to write it this way.

**Change:** the scanner follows simple assignments, `+=`, module constants, and messages defined inside the project's own exception classes. If a message still can't be worked out, it is counted as "not judged" and never blamed.

### R6. Errors that never reach a reader
Some raises are caught by a `try` in the same function (13 in the sample). Others are protocol signals such as `StopIteration`, or `NotImplementedError` in abstract methods.

**Change:** skip them. Also skip `logger.exception(...)` and `exc_info=True`, because those print the traceback and the reader isn't blind.

### R7. Advice that leaks secrets
`withheld` tells people to put a tested value into the message. For `if token != expected`, that advice would write credentials to logs.

**Change:** names that look sensitive are never suggested.

### R8. AI opinion mixed with proof
The draft exits with code 1 when the AI fails a message. A model's opinion shouldn't break a build by default, and `withheld` is advice rather than proof.

**Change:** only `silent` and `twin` fail the build by default. `--strict` opts in to the rest. Reports keep "proven" and "AI verdict" apart.

### R9. Source code leaving the machine
The model URL is configurable, so a typo or a copied config could send your code's conditions to a remote host.

**Change:** refuse any host that isn't this machine unless `--allow-remote` is passed. Hosts on a private Docker network count as remote too, so the compose file passes the flag explicitly.

### R10. The dashboard is a web server on localhost
Any website open in your browser can send requests to localhost. Messages from scanned code are shown on the page, so a hostile string could become script.

**Change:** bind to 127.0.0.1, check the `Host` header (stops DNS rebinding), check `Origin` on writes, cap the body size, send a strict Content-Security-Policy, and insert all scanned text with `textContent`.

## Found while building

### R12. `twin` overclaimed, and this review missed it
The approved rule was "one statement, two or more different causes". Running it on the 19 sample packages in phase 2 gave 154 findings, and reading them showed that most were not problems. "END cannot be a start node" comes from two checks in langgraph and is a clear message. A rule that fails builds can't be that noisy.

**Change:** `twin` now stays quiet when

- the text names what was checked,
- the text contains a run-time value, which may tell the cases apart,
- the checks are near copies, such as a sync and an async version,
- the text has no words, such as a bare HTTP 404.

That leaves 6 findings in 3,136 error sites. Three clearly need work, for example uvicorn's "Got invalid state transition on lifespan protocol." for three different failures. The other three are arguable. The `# errlineup: ignore` comment and the baseline cover those.

The same exercise found three scanner bugs, all fixed with tests:

- Errors built by a helper (`raise self.make_error()`) were called silent.
- Exceptions that take a code first and a sentence second showed the code.
- A subclass that overrides its parent's message template showed the parent's text. This one made botocore look terrible (21 extra findings) until it was fixed.

### R13. The controls were too easy, and one witness wasn't a reader
Version 2 of the design had a third witness, `words`, which picked the card sharing the most words with the message. It passed 10 of 12 controls, then missed 44 of 56 messages in requests and 188 of 290 in botocore. Many of those are fine, such as "You can only send PreparedRequests." It would have blamed good messages, which is exactly what R2 exists to stop.

**Change:** the control messages were rewritten so they are clear but share few words with the code. Word matching then scored 4 of 12. The `words` witness is gone from the product and lives in the tests, where it must be refused. People without a model can still use `scan` and play the lineups themselves.

### R14. Messages that are all run-time value can't be judged
`raise InvalidURL(exc)` shows whatever `exc` says. The draft judged it by its type name alone, which is unfair. These are now "not judged": 545 of 3,136 sites in the sample.

### R15. Rewording one message disturbed other lineups
Decoys were ranked by their own messages as well as their cards, so editing one message could change another message's decoys and score.

**Change:** rank decoys by their cards alone. A card is all the reader sees of a decoy, so this is also the more honest measure.

### R16. The type gave vague messages away
A blind trial (see [FIELD_TEST.md](FIELD_TEST.md)) replaced real messages with "invalid input". The reader still found the right cause 54% of the time when the type was a built-in, because an `ImportError` next to three cards that import nothing solves itself.

**Change:** decoys of the same type come first. In two fresh blind samples, vague messages with a built-in type fell from 54% to 36%, while 39 of 40 real messages were still identified. Guessing gives 25%.

### R17. The controls were still too easy
The first real model that passed proved it. Qwen3 0.6B solved 9 of the 12 controls, which was enough, and then called 4 of 13 good messages in the sample shop unclear. In the blind trial it placed 16 of 40 real messages, where a strong reader placed 39. The controls had been written by hand to be clear, and that made them easier than real code.

**Change:** the controls are now 24 real messages, drawn at random from those that a strong reader placed in the last sample of the blind trial. Their packages are younger than any model tested here, so nobody can know them by heart. The pass mark is 21. All four small models that could be tried are turned away. The best of them, Gemma 4 E2B, gets 19 and placed only 21 of 40 messages from well-known libraries.

### R18. Half of the twins were fine
`twin` fired 143 times in 197 packages it had never seen. Of 16 read at random, 6 hid different causes. The other 10 state one clear fact that the code checks in more than one way, such as "Call reset() before starting a new episode." A rule that fails builds has to be better than that.

**Change:** a twin only fails the build when its text merely says that something went wrong, such as "Invalid controls file" for 8 different reasons. The others are advice, and a model may judge them like any other message. That leaves 41 failing twins. Of 22 read at random, 13 hide different causes. In the 19 sample packages it leaves 4, and all of them need work.

Two finer rules were tried and dropped. Treating checks as one when the first contains or implies the second removed only 5 or 6 of 154 twins, and two of those were real.

## Checked and kept

### R11. "Same message, same condition" counts as one cause
The worry was that this rule would excuse the worst offenders, such as `if not ok: raise RuntimeError("failed")` in five functions.

The data says otherwise. The sample has 36 cases where differently named functions share both message and condition. All 36 were read, and every one is the same guard repeated on purpose, for example `if self.closed: raise ValueError("I/O operation on closed file")`. Flagging those would be noise. A vague "failed" is still caught by the lineup, where it competes with the other errors in the project.

## Accepted limits

- **Prompt injection.** Scanned code could contain text aimed at the model. The model can only return a letter, so the worst case is a wrong score. No tool is called and nothing is executed.
- **Path conditions are approximate.** The scanner reads the enclosing `if`, `except`, `match` and early exits. It does not evaluate the program.
- **Vague messages can pass.** A witness that guesses passes 1 in 20. A strong reader passes more, because it can judge what is plausible: 20 of 64 in the [field test](FIELD_TEST.md). An earlier version of this page only gave the first number, which was misleading.
- **Python only.** Other languages need another scanner. The lineup itself doesn't care.
