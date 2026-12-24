# Code review

Reviewer: Claude, reviewing its own code. Dates: 24 and 25 December 2026. Reviewed commit: "Phase 5: end-to-end tests", with all five gates open and 450 tests passing.

A self-review is easy to wave through, so nothing here rests on opinion. A suspicion only became a finding after a test proved it. `python scripts/prove_review.py` runs those tests on the reviewed commit and on the current code: every bug fails there and passes here. The result is in [evidence/code-review.md](evidence/code-review.md).

## Findings

All 27 are fixed.

### Wrong: the scanner claimed something Python doesn't do

| ID | Problem | Found by |
| --- | --- | --- |
| CR-01 | `"%r" % MODE` lost the quotes that Python prints | running random programs |
| CR-02 | `message = "..."` on an exception class was taken for its text. Python never shows it. An existing test even demanded the wrong answer | reading |
| CR-03 | Text set in the `else` of a loop was treated as certain, although a `break` skips it | reading |
| CR-04 | A message changed by `:=` or `nonlocal` was still read as the old one | reading |
| CR-05 | `.upper()`, `.title()`, `.strip("x")` and friends were ignored | reading |
| CR-17 | `ValueError("bad port %s", port)` was shown as its first argument. Python prints all of them, brackets included | a test gap |
| CR-18 | An `if` inside an exception class was ignored, so the wrong text, or none, was taken as certain | running random classes |
| CR-19 | `self.args = (...)` in an exception class was ignored | running random classes |
| CR-20 | Parents were searched in the wrong order, and mixins weren't seen at all | running random classes |
| CR-21 | A library's class was mistaken for the project's own class of the same name | reading real output |
| CR-24 | The label was the name in the code, not the one Python shows, as with `IOError` or `import ... as` | reading |

### Missed or unfair: real errors that weren't read properly

| ID | Problem | Found by |
| --- | --- | --- |
| CR-06 | **Most serious.** A page break in a file shifted the line count, and a shortcut then skipped whole functions without a word. Added in phase 4 to make scanning faster | reading |
| CR-07 | Loggers called `audit_log` or `app_logger`, and `getLogger(...).error()`, weren't seen | reading |
| CR-08 | `n > limit` and `n < limit` counted as copies of one check, and the "key" in `KeyError` counted as an explanation. Both hid twins | reading |
| CR-22 | An error that never leaves its function, because a handler catches its parent class, was reported anyway | reading |
| CR-23 | A class that hands on `*args, **kwargs` hid its text. That includes nearly every error in `requests` | comparing real output |
| CR-25 | A library's error raised without arguments was judged on its name alone, although it may show a text of its own | checking real classes |
| CR-26 | The suspects weren't chosen fairly. The word "error" made every card that mentions a raised error look close to any `ValueError`, and the same four suspects kept turning up together | reading real lineups |

### Crashed or misbehaved

| ID | Problem | Found by |
| --- | --- | --- |
| CR-09 | One integer with thousands of digits, as in some cryptography code, made a file unreadable or stopped the scan | reading |
| CR-10 | Two errlineup processes creating the database together could fail, for example on the first `docker compose up` | reading |
| CR-11 | `--timeout nan` and a very long path ended in a Python traceback | reading |
| CR-12 | A named pipe ending in `.py` hung the scan. An editor's lock file counted as a broken file | reading |
| CR-13 | A folder without read permission was skipped silently, so an incomplete scan looked clean | reading |
| CR-14 | Ctrl+C during `scan` talked about saved answers that don't exist | reading |
| CR-15 | `exclude = ["legacy"]` only worked at the top level | reading |
| CR-16 | In the dashboard, a slow reply could replace the page you had moved to | reading, proven in a browser |
| CR-27 | Through an OpenAI-compatible server, a thinking model took minutes per question and ran into the timeout. A hosted model that takes no `temperature` couldn't be used at all | running a real model |

CR-17 to CR-25 come from a second round. A surviving mutant led to CR-17, and that showed a blind spot: random testing had covered message expressions, but not exception classes. That part of the scanner was rewritten as [`errortext.py`](../src/errlineup/errortext.py). CR-26 and CR-27 turned up while testing real models, and so did a flaw in the design, R17 in the [design review](DESIGN_REVIEW.md). R18 came from reading what the tool says about 197 new packages.

Also removed: a check for an exception method that doesn't exist (`with_suppress_context`), and a duplicate ignore check.

## Checked against Python itself

Random programs were written, scanned and then really run. Whenever an error came out, the scanner's claims had to match.

| Claim | Checked | Wrong |
| --- | --- | --- |
| Every condition on a card was true when the error happened | 1.4 million raises and 2.3 million conditions | 0 |
| A message built from expressions reads as predicted | 79,000 messages | 0 |
| An exception class shows the text we predict | 224,000 texts | 0 |

Before the fixes, about 1 in 200 expressions and 1 in 3 texts of random classes were read wrongly. The one thing left out is an `OSError` that is made twice or gets new `args`, see the known limits.

To be sure the method can catch mistakes, ten bugs were planted, three in the conditions and seven in the classes. All ten were caught. A smaller version runs with the normal tests, in `tests/integration/test_against_python.py`. Set `ERRLINEUP_FUZZ_PROGRAMS` to repeat it at any size.

**Real exception classes.** Random classes only prove so much, so every exception class that could be imported from 37 libraries was created with several kinds of arguments and compared with the prediction for the matching `raise`. 18 of those libraries weren't looked at while the code was written. They led to CR-25 and one more correction. `scripts/real_exceptions.py` repeats this.

| Libraries | Classes | Texts checked | Different |
| --- | --- | --- | --- |
| The 19 of the field test | 628 | 3,805 | 6 |
| 18 others, such as django, sqlalchemy, twisted and pip | 1,171 | 9,830 | 11 |

The 17 differences are in 5 classes: two were given nonsense arguments, one is an empty `SyntaxError`, and two get their text from yet another library. In 1,034 cases errlineup says it can't tell. The full table is in [evidence/real-exceptions.md](evidence/real-exceptions.md).

## Would the tests notice a mistake?

Small bugs were put into the code one at a time. The tests ran after every single one. In rounds 1 to 3 the places were chosen at random. Round 4 tried every place in the five files that changed last.

| Round | Caught | What the survivors led to |
| --- | --- | --- |
| 1 | 404 of 500 (81%) | More tests |
| 2, other places | 413 of 500 (83%) | More tests, and CR-17 |
| 3, after the rewrite | 414 of 500 (83%) | More tests, and one correction for library mixins |
| 4, lineups, findings and controls | 140 of 175 (80%) | Four more tests |

Every survivor was read. Most change nothing a user could notice, such as cutting a text at 401 letters instead of 400. Those that could matter got a test. The suite grew from 450 to 790 tests this way.

## Security

| Risk | Result |
| --- | --- |
| A website reads or changes the dashboard through your browser | Refused by host name and origin. More than 50 hostile requests tested |
| Hostile text in scanned code runs in the browser | Inert. Tested in a real browser, with script text in messages, conditions, folder names and the model name |
| Scanned code drives your terminal with escape codes | Control characters are replaced |
| Scanned code keeps the scanner busy forever | Class hierarchies and `super()` chains built for that are cut off. Tested |
| A cloned project's settings send your code away | Not possible. Only `--allow-remote` on the command line allows it, and redirects aren't followed |
| Secrets end up in suggestions | Names that look sensitive are never suggested |
| Supply chain | No runtime dependencies |

## Known limits, accepted

- A condition can be out of date if a variable changes between the check and the raise.
- `raise SoldOut(message="no tea")` counts as showing "no tea", even when the class only stores it and Python prints nothing. Whoever passes a `message=` surely shows it somewhere.
- The quotes that `KeyError` puts around its text are left out.
- An `OSError` that is initialised twice, or gets new `args` afterwards, can be read wrongly.
- What a library's own class shows is a guess: its HTTP status and first sentence.
- The baseline remembers paths relative to the scanned folder, so scan the same folder each time.
- An OpenAI-compatible server doesn't reveal which model it runs. Delete `.errlineup/` after swapping one.
- Preparing lineups gets slow for very large projects: 109 seconds for 33,000 messages, against one second for 2,600. `scan` isn't affected.
- Tested on Linux with Python 3.11 to 3.14. macOS and Windows are untested.
- The Docker files were checked with `docker compose config`, but the image was never built, because the place where this was written can't reach Docker Hub.
- Large open models couldn't be downloaded there either. Four small ones were tried on real servers, and all of them were turned away as they should be. So verdicts from an open model that passes haven't been seen yet, see the [field test](FIELD_TEST.md).
