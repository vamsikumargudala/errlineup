# Implementation plan

Five phases. A phase is done only when `python scripts/gate.py N` passes, and the gate for phase N also requires every earlier gate to pass.

How the gate works:

- Every checklist item has an ID such as P2.3. Tests declare which item they prove with `@pytest.mark.milestone("P2.3")`.
- The gate runs those tests, and fails if any item has no passing test, or if any test fails or is skipped.
- Phases 1 to 4 need both unit and integration tests. Phase 5 needs end-to-end tests.
- Only the gate ticks a box below. It also writes the proof to `docs/evidence/phase-N.md`.

## Phase 1: core model and storage

- [x] P1.1 A site's fingerprint survives line moves and changes when its message or condition changes
- [x] P1.2 "Same cause" follows the reviewed rule: same condition text means same cause
- [x] P1.3 Statements show `<value>` and never the variable name
- [x] P1.4 Answers, runs and human plays survive closing and reopening the database
- [x] P1.5 A database from a newer version, or a file that isn't a database, is refused with a clear error

## Phase 2: scanner and findings without AI

- [ ] P2.1 Reads every message form in the design, including `msg = ...; raise X(msg)`
- [ ] P2.2 Resolves messages set inside the project's own exception classes, across files
- [ ] P2.3 Works out the condition for if, elif, else, except, match, for-else, assert and early exits
- [ ] P2.4 Skips errors that never reach a reader, test files, and ignored lines
- [ ] P2.5 Reads log calls and skips the ones that print a traceback
- [ ] P2.6 Reports silent, twin and withheld correctly, and never suggests a sensitive name
- [ ] P2.7 A file that can't be parsed is reported and doesn't stop the scan
- [ ] P2.8 On the sample shop project, finds exactly the planted problems and nothing else

## Phase 3: lineup and AI witness

- [ ] P3.1 A lineup holds four different causes, picks the closest decoys, and is the same on every run
- [ ] P3.2 Each suspect stands in each position once, so a witness that always says the same letter scores exactly 1 of 4
- [ ] P3.3 The pass mark is 3 of 4, and guessing reaches it about 5% of the time
- [ ] P3.4 The question never contains a file name, a line number, the variable names behind `<value>`, or another suspect's message
- [ ] P3.5 Only a clear A to D counts as an answer
- [ ] P3.6 A witness that fails the control lineups gives no verdicts
- [ ] P3.7 The Ollama and OpenAI-compatible adapters work over real HTTP, and every failure becomes a clear error
- [ ] P3.8 Remote hosts are refused unless allowed
- [ ] P3.9 A second run asks nothing, and editing one message re-asks only the lineups it appears in

## Phase 4: command line, dashboard, packaging

- [ ] P4.1 `scan` prints text, JSON and GitHub annotations with the documented exit codes
- [ ] P4.2 A baseline hides accepted findings and still fails on new ones
- [ ] P4.3 `lineup` returns the documented exit codes, and AI verdicts fail the build only with `--strict`
- [ ] P4.4 Settings are read from `pyproject.toml`, and bad settings are named in the error
- [ ] P4.5 `show` prints the exact question the model gets
- [ ] P4.6 The dashboard serves results and records human answers
- [ ] P4.7 The dashboard refuses foreign hosts, foreign origins, oversized bodies and unknown paths, and sends a strict content policy

## Phase 5: end to end

- [ ] P5.1 The built wheel installs into a clean environment with no dependencies and works from the command line
- [ ] P5.2 Full journey: scan, lineup against an AI server, then read the results in a real browser
- [ ] P5.3 A person can play a lineup in the browser and see their score next to the model's
- [ ] P5.4 Fixing the messages turns a failing project into a passing one
- [ ] P5.5 Hostile text in scanned code stays inert in the browser
- [ ] P5.6 Works against a real Ollama server running a real model
- [ ] P5.7 Scans large real libraries without crashing

After phase 5: code review with a reproducing test for every bug found, then all gates again, then push.
