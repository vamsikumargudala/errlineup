# errlineup

**Can anyone tell what broke from the error message alone?**

`ValueError: invalid input` made sense when you wrote it. Then it turns up in an API response, a log line or a customer's screenshot, without a traceback, and nobody knows which of your twelve checks it came from.

errlineup finds those messages before you need them. It works like a police lineup. It takes one of your error messages, hides where it came from, and shows a local AI model four possible causes from your own code. If the model can't pick the right one, the message doesn't say what went wrong.

![The dashboard with sample data: five figures against a height chart show how many messages were recognised](docs/dashboard.png)

- **Runs on your machine.** The model runs in [Ollama](https://ollama.com) or any OpenAI-compatible server. Your code never leaves your computer unless you allow it.
- **No dependencies.** Python 3.11 or newer and nothing else.
- **Checks the model first.** It has to solve 21 of 24 control lineups before it may judge your messages. Small models don't get through, see [which model](#which-model).
- **Useful without AI too.** `errlineup scan` needs no model and is fast enough for CI.

## Try it

```bash
pip install git+https://github.com/vamsikumargudala/errlineup

errlineup scan src                         # no AI needed
errlineup serve src                        # play the lineups yourself
ollama pull gemma4:12b
errlineup lineup src --model gemma4:12b    # or let a local model play them
```

This is the question a model gets. `errlineup show FILE:LINE` prints it for any of your messages:

```
Error message:
ValueError: this coupon needs a bigger order

Which situation produced this message?
A. In `Cart.add`, when `len(self.lines) >= MAX_LINES`
B. In `Cart.apply_coupon`, when `coupon.minimum > self.total()`
C. In `Cart.add`, when `quantity < 1`
D. In `Cart.apply_coupon`, when `coupon is None`
```

When a model picks wrong, the report shows what the message was mistaken for:

```
shop/checkout.py:25  ValueError: unsupported currency
  picked right 1 of 4 times
  real cause  In `charge`, when `receipt.currency not in ('INR', 'USD')`
  taken for   In `charge`, when `amount <= 0`
```

## Which model?

As large as your machine allows. The entrance test takes a minute or two and tells you whether a model is good enough. If it isn't, you get no verdicts instead of bad ones.

| Reader | Control lineups (needs 21 of 24) | Real messages placed |
| --- | --- | --- |
| A strong reader (Claude Opus 5.6) | the controls come from its blind trial | 78 of 80 |
| Gemma 4 E2B, 2.6 GB | 19 | 49 of 80 |
| Qwen3 0.6B | 15 | 38 of 80 |
| Qwen2.5-Coder 1.5B | 14 | 38 of 80 |
| SmolLM2 135M | 4 | 21 of 80 |

No larger open model has been tried yet, because none could be downloaded where this was built. `gemma4:12b` (about 7 GB) is a guess: its small sibling misses the mark by two. If you try one, `python scripts/measure_model.py --model NAME` in a clone of this repository gives you the numbers for this table. Please [open an issue](https://github.com/vamsikumargudala/errlineup/issues) with them.

A hosted model works too, if you are fine with sending parts of your code there:

```bash
export ERRLINEUP_API_KEY=...
errlineup lineup src --api openai --url https://your-provider.example --model NAME --allow-remote
```

## What `scan` finds without AI

| Finding | Meaning | Fails the build |
| --- | --- | --- |
| `silent` | A built-in exception or log call with no message at all | yes |
| `twin` | The same fixed text for unrelated checks, and it names none of them | if the text only says that something went wrong, such as "invalid input" |
| `withheld` | The code compares a value that the message never shows | only with `--strict` |

A twin from real life: requests 2.34.2 says `URL has an invalid label.` when a host can't be encoded, and also when it starts with `*` or `.`.

`withheld` never suggests a name that looks like a password, token or other secret.

To accept a message as it is, add `# errlineup: ignore` to its line.

## In CI

```bash
errlineup scan src --write-baseline errlineup-baseline.json   # once, accept what exists today
errlineup scan src --baseline errlineup-baseline.json --format github
```

Only new problems fail, and they show up as annotations on the pull request. Always scan the same folder, because the baseline remembers paths relative to it.

| Exit code | Meaning |
| --- | --- |
| 0 | Nothing to fix |
| 1 | Findings |
| 2 | A file, setting or folder couldn't be read |
| 3 | The model can't be reached or isn't good enough |

## Settings

```toml
[tool.errlineup]
exclude = ["legacy/", "*_pb2.py"]   # a name matches at any depth, a path from the top
logs = true                         # also read logger.error and logger.critical
strict = false
baseline = "errlineup-baseline.json"
model = "gemma4:12b"
api = "ollama"                      # or "openai"
url = "http://127.0.0.1:11434"
```

There is no setting for remote servers on purpose. A project you cloned must not be able to send your code anywhere, so that takes `--allow-remote` on the command line.

## Host it with Docker

```bash
export CODE=../my-project
docker compose up -d
docker compose exec ollama ollama pull gemma4:12b
docker compose run --rm lineup
```

Then open http://localhost:4774. Only your own machine can reach it.

## How far to trust it

- **An unclear verdict is an opinion.** It comes from a model, so it never fails a build unless you pass `--strict`.
- **A clear verdict isn't proof.** A good reader can place some vague messages by judging what is plausible.
- **It was tested on code it had never seen.** In a blind trial on 60 packages published only weeks ago, a strong reader placed 39 of 40 real messages, but only 4 of 20 whose text had been replaced by "invalid input". Guessing gives 5. On well-known libraries it was 39 of 40 and 16 of 44, so some vague messages do slip through. The method, every question and every answer are in [docs/FIELD_TEST.md](docs/FIELD_TEST.md).
- **Your code is read, not run.** The scanner follows `if`, `except`, `match`, loops, early exits and your own exception classes. It was compared with real Python on 1.7 million random errors and with the exception classes of 37 libraries. See the [code review](docs/CODE_REVIEW.md).
- **Messages that can't be read from the code aren't judged.** `raise ValueError(str(exc))` shows whatever `exc` says, and a library's exception may bring its own text. They are counted and left alone.
- **OpenAI-compatible servers have no model fingerprint.** If you swap the model but keep its name, delete `.errlineup/` so old answers aren't reused.

## Use it from Python

```python
from errlineup import analyse

for finding in analyse("src").findings:
    print(finding.code, finding.sites[0].location, finding.advice)
```

Any object with an `identity` and a `pick(question)` method can be a witness, so you can plug in your own model. See [`witness.py`](src/errlineup/witness.py).

## How it was built

The design was written, reviewed and changed before any code, and each phase had to pass a gate of tests before the next one began.

- [Prior art](docs/PRIOR_ART.md): what already exists, and why this is different
- [Design](docs/DESIGN.md) and [design review](docs/DESIGN_REVIEW.md)
- [Plan with milestones](docs/PLAN.md) and the [evidence for each phase](docs/evidence)
- [Code review](docs/CODE_REVIEW.md), with a failing test for every bug
- [Field test](docs/FIELD_TEST.md)

To work on it:

```bash
pip install --group dev hatchling -e .
python -m pytest              # all tests
python scripts/gate.py 5      # every milestone, needs Chromium and a running Ollama with a model
```

## License

[MIT](LICENSE). The dashboard uses the Barlow typeface under the [SIL Open Font License](src/errlineup/web/static/FONT_LICENSE.txt).
