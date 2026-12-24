# Prior art

Checked on 24 December 2026, before any code was written. The brief was "make sure nobody else has built it", so three ideas were dropped first.

## Ideas dropped because they exist

| Idea | Why it was dropped |
| --- | --- |
| Security scanner for MCP servers | More than ten open source scanners already do this. |
| Find workaround comments whose upstream issue is closed | [krank](https://github.com/guibou/krank), [BlockedTODO](https://github.com/BlockedTODO/BlockedTODO), [todocheck](https://github.com/mehdy/todocheck) and others. |
| Alert when the reason behind an engineering decision stops being true | [haft](https://github.com/m0n0x41d/haft) tracks stale decisions, and [decision-tripwire](https://github.com/LL4wliet/decision-tripwire) has nearly the same pitch. |

## errlineup

The idea: take one error message, hide where it came from, and ask a reader to pick its true cause out of four candidates from the same codebase. If the reader can't, the message is ambiguous.

GitHub repository searches that returned nothing relevant: `error message linter`, `error message quality llm`, `error message diagnosability`, `error message identifiability`, `ambiguous error messages`, `duplicate error messages codebase`, `blind test error messages`, `error message llm judge`, `error message audit`, `raise statement lint message`, `log statement quality static analysis`. Three wider web searches also found no equivalent.

The name `errlineup` was unused on PyPI, npm and GitHub.

### Nearest neighbours, and how this differs

| Project | What it does | Overlap |
| --- | --- | --- |
| [flake8-errmsg](https://github.com/henryiii/flake8-errmsg) | Style of the string inside `raise`. Its EM105 rule flags built-in exceptions with no message. | EM105 overlaps with our `silent` finding. Nothing else does. |
| [tryceratops](https://github.com/guilatrova/tryceratops) | Exception handling anti-patterns | None. It never judges whether a message can be understood. |
| [raisemap](https://github.com/Dharmogata/raisemap) | Which exceptions can escape each function | None. It maps types, not messages. |
| [error-visibility-linters](https://github.com/davidpeled/error-visibility-linters) | Swallowed exceptions and lost causes | None. |
| [cold-read-comprehension-review](https://github.com/Kein-chronicle/cold-read-comprehension-review) | Has a reader without context check prose or video | Shares the "blind reader" spirit. It covers documents, has no code analysis and no lineup. |
| Research on LLM-rewritten error messages, such as [arXiv 2608.20896](https://arxiv.org/abs/2608.20896) | Rewrites interpreter errors for learners | Different goal. We measure the messages you wrote yourself. |

### What this check can't prove

A search can't rule out a private tool, or a public one described in words we didn't try. If you know of one, please open an issue and it will be added here.
