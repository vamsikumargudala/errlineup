# Field test

Does the idea work on code it wasn't written for? Dates: 24 and 25 December 2026.

## Blind trial of the lineup

**Method.** Messages were drawn at random from other people's packages. Some kept their real text. The others had it replaced by "invalid input". The questions were shown without answers, in random order, one round each. All answers were written down before the key was opened.

**Reader.** Claude Opus 5.6, which also wrote this tool. It knows the libraries in samples 1 to 3, so sample 4 was drawn from packages first published after its knowledge ends.

| Sample | Drawn from | Decoys | Real messages placed | Vague messages placed |
| --- | --- | --- | --- | --- |
| 1 | requests, httpx, click, starlette, langgraph, werkzeug, celery, botocore | closest cards | 44 of 44 | 13 of 20 |
| 2 | the same eight, other messages | same type first | 19 of 20 | 7 of 24 |
| 3 | flask, jinja2, urllib3, rich, uvicorn, marshmallow, langchain-core, fastapi | same type first | 20 of 20 | 9 of 20 |
| **4** | **60 packages first published between 1 November and 24 December 2026, one message from each** | final version | **39 of 40** | **4 of 20** |

Guessing gives a quarter. Samples 2 to 4 only use built-in exception types. For sample 4 a package needed an open licence and at least 12 messages that can be judged. Nothing else was looked at, and no package's code was run.

Sample 1 led to a change in how decoys are chosen (R16), and real models led to another (CR-26). Sample 4 was drawn after both, so it is the one to trust. Every question, every answer and the key are in [evidence/blind-trial.csv](evidence/blind-trial.csv), and the packages with their licences in [evidence/blind-trial-packages.csv](evidence/blind-trial-packages.csv).

**What this means**

- A strong reader rarely fails a clear message, so a failed lineup deserves a look.
- A passed lineup is weaker evidence. In samples 2 to 4 the reader placed 20 of 64 vague messages by judging which cause was most plausible.
- The samples are small, and one reader isn't many. Treat the numbers as rough.

## Real models

Four open models were given the same questions as the reader, through the same code that users run. `python scripts/measure_model.py` repeats this with any model.

| Reader | Control lineups, needs 21 of 24 | Real messages, well-known libraries | Real messages, new packages | Vague messages |
| --- | --- | --- | --- | --- |
| Claude Opus 5.6, blind trial | its right answers became the controls | 39 of 40 | 39 of 40 | 20 of 64 |
| Gemma 4 E2B (2.6 GB) | 19 | 21 of 40 | 28 of 40 | 15 of 64 |
| Qwen2.5-Coder 1.5B (Q4_K_M) | 14 | 17 of 40 | 21 of 40 | 12 of 64 |
| Qwen3 0.6B (Q4_K_M) | 15 | 16 of 40 | 22 of 40 | 18 of 64 |
| SmolLM2 135M | 4 | 8 of 40 | 13 of 40 | 15 of 64 |
| Matching words, no model | 13 | 20 of 40 | 20 of 40 | 12 of 64 |
| Guessing | 6 | 10 of 40 | 10 of 40 | 16 of 64 |

All four are turned away, as they should be. A model that places only half of the good messages would call many of the others unclear.

- **The old entrance test let one through.** That is how its weakness was found, see R17 in the [design review](DESIGN_REVIEW.md).
- **Other wordings didn't help.** With Gemma 4 E2B and the 40 messages from well-known libraries, explaining the cards gave 21 right again, and asking for a reason before the answer gave 20. Letting it think first gave 6 of 9, against 5 of 9 without, and took over a minute per question on two CPU cores. So the question stays short.
- **Not seen yet:** a model that passes. None larger than these could be downloaded where this was built, so the only strong reader so far is the one above.

The models ran in Ollama 0.40.25 and, for Gemma, in Google's LiteRT-LM 0.21.0. The files of the three larger ones match the checksums published on Hugging Face.

## The no-AI findings on real code

| | 19 well-known packages | 197 packages from November and December 2026 |
| --- | --- | --- |
| Files | 1,132 | 6,315 |
| Error sites | 3,135 | 32,003 |
| `silent` | 13 | 43 |
| `twin` that fails a scan | 4 | 41 |
| `twin` as advice | 7 | 102 |
| `withheld` (advice) | 335 | 6,330 |
| Packages that fail a scan | 9 | 30 |

No file crashed the scanner. Three couldn't be read because they use syntax that only Python 3.14 knows, and the report says so.

- **Failing twins.** All 4 on the left need work. In requests 2.34.2, `InvalidURL: URL has an invalid label.` means either that a host with non-ASCII letters can't be encoded, or that the host starts with `*` or `.`. On the right, 22 were read at random: 13 hide different causes, 9 are arguable.
- **`silent`** is right by definition, but some are signals between functions that a user never sees.
- **`withheld`** is advice. A sample of 40 was read and most were fair, such as "SameSite must be 'Strict', 'Lax', or 'None'" without saying what it got. It is weaker when a message shows some other value: 4 of 22 such hints were false. The two most common reasons are fixed, for example `a.shape` in the message now covers `a.ndim` in the check.

## Exception classes

The scanner has to know what `raise SoldOut("tea")` really shows. So every exception class that could be imported from 37 libraries was created with several kinds of arguments, and its text was compared with the prediction. See the [code review](CODE_REVIEW.md) and the [full table](evidence/real-exceptions.md).

## Scale

| Input | Files | Error sites | Time | Peak memory |
| --- | --- | --- | --- | --- |
| 19 packages | 1,132 | 3,135 | 8 s | 50 MB |
| A whole Python 3.13 installation with its packages | 9,898 | 37,417 | 109 s | 520 MB |

Measured on two cores. Preparing the lineups for the second one takes another 109 seconds.
