# Field test

Does the idea work on code it wasn't written for? Date: 24 December 2026.

## Blind trial of the lineup

**Method.** Messages were sampled at random from well-known libraries. Some kept their real text. The others had it replaced by "invalid input". The questions were shown without answers, in random order, one round each. All answers were fixed before the key was opened.

**Reader.** Claude Opus 5.6, which also wrote this tool and knows these libraries. No capable open model could be downloaded where this was built, so this shows what a strong reader does, not what a small local model does.

| Sample | Libraries | Decoys | Real messages placed | Vague messages placed |
| --- | --- | --- | --- | --- |
| 1 | requests, httpx, click, starlette, langgraph, werkzeug, celery, botocore | closest cards | 44 of 44 | 7 of 13 with a built-in type, 6 of 7 with a telling type |
| 2 | the same eight, other messages | same type first | 19 of 20 | 7 of 24 |
| 3 | flask, jinja2, urllib3, rich, uvicorn, marshmallow, langchain-core, fastapi | same type first | 20 of 20 | 9 of 20 |

Samples 2 and 3 only use built-in exception types. Together they give **39 of 40 real messages (98%) and 16 of 44 vague ones (36%)**. Guessing gives 25%.

Sample 1 led to a change in how decoys are chosen (R16). Samples 2 and 3 were drawn after it, from messages not used before. The [code review](CODE_REVIEW.md) changed a few details later: 38 of the 40 questions in sample 3 are still word for word the same, and one decoy differs in the other two.

Every answer and the key are in [evidence/blind-trial.csv](evidence/blind-trial.csv).

**What this means**

- A strong reader rarely fails a clear message, so a failed lineup deserves a look.
- A passed lineup is weaker evidence. The reader placed about a third of the vague messages by judging which cause was most plausible.
- The samples are small and the reader isn't independent. Treat the numbers as rough.

## The no-AI findings on real code

19 installed packages with 1,132 files and 3,135 error sites, each scanned on its own:

| Finding | Count | Reading them |
| --- | --- | --- |
| `twin` | 11 | 6 need work, 5 are arguable |
| `silent` | 13 | All real. Some are signals between functions that a user never sees |
| `withheld` | 339 | Advice. A sample of 40 was read and most were fair, such as "SameSite must be 'Strict', 'Lax', or 'None'" without saying what it got |
| not judged | 464 | The text can't be read from the code |

A twin that needs work, in requests 2.34.2: `InvalidURL: URL has an invalid label.` It means either that a host with non-ASCII letters can't be encoded, or that the host starts with `*` or `.`. In pydantic's v1 module, "invalid time format" also covers a number that is simply too large.

## Exception classes

The scanner has to know what `raise SoldOut("tea")` really shows. So every exception class that could be imported from 37 libraries was created with several kinds of arguments, and its text was compared with the prediction. See the [code review](CODE_REVIEW.md) and the [full table](evidence/real-exceptions.md).

## Scale

| Input | Files | Error sites | Time | Peak memory |
| --- | --- | --- | --- | --- |
| 19 packages | 1,132 | 3,135 | 8 s | 50 MB |
| A whole Python 3.13 installation with its packages | 9,898 | 37,417 | 108 s | 520 MB |

No file crashed the scanner. Measured on two cores.

## A real model server

Both adapters were tested against Ollama 0.40.25 with SmolLM2-135M, a very small model. It answered every question with a valid letter, solved 2 of 12 control lineups and was turned away, as intended.
