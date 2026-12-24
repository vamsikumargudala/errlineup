# Field test

Does the idea work on code it wasn't written for? Date: 24 December 2026.

## Blind trial of the lineup

**Method.** Messages were sampled at random from requests, httpx, click, starlette, langgraph, werkzeug, celery and botocore. Some kept their real text. The others had it replaced by "invalid input". The questions were shown without answers, in random order, one round each. All answers were fixed before the key was opened.

**Reader.** Claude Opus 5.6, which also wrote this tool and knows these libraries. No capable open model could be downloaded where this was built, so this shows what a strong reader does, not what a small local model does.

| Sample | Decoys | Real messages identified | Vague messages identified |
| --- | --- | --- | --- |
| 1 | closest cards | 44 of 44 (100%) | 7 of 13 with a built-in type (54%), 6 of 7 with a telling type |
| 2 | same type first | 19 of 20 (95%) | 7 of 24 (29%), all with a built-in type |

Guessing gives 25%. Sample 1 led to the change in decoys (R16), and sample 2 was drawn afterwards from sites not used before.

Every question, answer and key entry is in [evidence/blind-trial.csv](evidence/blind-trial.csv).

**What this means.** With a strong reader, clear messages pass and vague ones drop to guesswork. A sample of 20 to 44 is small, so treat the percentages as rough.
