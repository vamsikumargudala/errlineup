"""Turn results into JSON, text and GitHub annotations. Every format starts from the same data."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Collection
from pathlib import Path
from typing import Any

from . import __version__
from .analysis import Analysis
from .lineup import ROUNDS
from .models import Site
from .trial import Trial

FORMAT = 1
Data = dict[str, Any]


class BaselineError(Exception):
    """The baseline file can't be used."""


def collect_site(analysis: Analysis, site: Site) -> Data:
    """A site with the path a person would use to open it."""
    return {**site.to_dict(), "path": analysis.path(site.file), "where": analysis.where(site)}


def collect(analysis: Analysis, trial: Trial | None = None, accepted: Collection[str] = ()) -> Data:
    """Everything there is to report, as plain data."""

    def place(site: Site) -> Data:
        return collect_site(analysis, site)

    findings = [
        {**f.to_dict(), "accepted": f.fingerprint in accepted, "sites": [place(s) for s in f.sites]}
        for f in analysis.findings
    ]
    return {
        "format": FORMAT,
        "version": __version__,
        "root": analysis.root.as_posix(),
        "files": analysis.result.files,
        "messages": len(analysis.result.sites),
        "problems": [{"path": analysis.path(p.file), "line": p.line, "reason": p.reason}
                     for p in analysis.result.problems],
        "findings": findings,
        "trial": None if trial is None else {
            "witness": trial.witness,
            "qualified": trial.qualification.passed,
            "controls": {"correct": trial.qualification.correct, "total": trial.qualification.total,
                         "needed": trial.qualification.needed},
            "rounds": ROUNDS,
            "verdicts": [
                {
                    "site": place(v.site),
                    "hits": v.hits,
                    "clear": v.clear,
                    "confused_with": place(v.confused_with) if v.confused_with else None,
                    "accepted": f"unclear:{v.site.fingerprint}" in accepted,
                }
                for v in trial.verdicts
            ],
            "unjudged": [{"site": place(s), "reason": reason} for s, reason in trial.unjudged],
            "asked": trial.asked,
            "remembered": trial.remembered,
        },
    }


def must_change(data: Data, *, strict: bool) -> list[Data]:
    """Findings that fail the build."""
    return [f for f in data["findings"] if not f["accepted"] and (f["fails"] or strict)]


def advice(data: Data) -> list[Data]:
    return [f for f in data["findings"] if not f["accepted"] and not f["fails"]]


def unclear(data: Data) -> list[Data]:
    """Messages the AI couldn't place."""
    verdicts = data["trial"]["verdicts"] if data["trial"] else []
    return [v for v in verdicts if not v["clear"] and not v["accepted"]]


def as_json(data: Data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


# Text


def scan_text(data: Data, *, strict: bool, show_advice: bool) -> str:
    failing, more = must_change(data, strict=strict), [] if strict else advice(data)
    blocks = [_finding(f) for f in failing + (more if show_advice else [])]
    totals = [f"{_count(data['messages'], 'message')} in {_count(data['files'], 'file')}."]
    if failing:
        totals.append(f"{len(failing)} must change.")
    elif data["messages"]:
        totals.append("None must change.")
    if more:
        hint = "" if show_advice else " Add --advice to see them."
        totals.append(f"{len(more)} could say more.{hint}")
    return "\n\n".join([*blocks, " ".join(totals) + _accepted(data)])


def lineup_text(data: Data, *, strict: bool, details: bool) -> str:
    trial = data["trial"]
    controls = trial["controls"]
    score = f"{controls['correct']} of {controls['total']} control lineups, needs {controls['needed']}"
    if not trial["qualified"]:
        return (f"{trial['witness']} solved {score}.\n"
                "It would mostly be guessing, so it wasn't asked about your messages. Try a larger model.")
    blocks = [f"{trial['witness']} solved {score}."]
    poor = unclear(data)
    for v in poor:
        lines = [f"{v['site']['where']}  {v['site']['statement']}",
                 f"  picked right {v['hits']} of {trial['rounds']} times",
                 f"  real cause  {v['site']['card']}"]
        if v["confused_with"]:
            lines.append(f"  taken for   {v['confused_with']['card']}")
        blocks.append("\n".join(lines))
    judged = len(trial["verdicts"])
    totals = f"{sum(v['clear'] for v in trial['verdicts'])} of {_count(judged, 'judged message')} "
    totals += "is clear." if judged == 1 else "are clear."
    if trial["unjudged"]:
        reasons = Counter(u["reason"] for u in trial["unjudged"])
        totals += f" {_count(len(trial['unjudged']), 'other')} couldn't be judged:"
        totals += "".join(f"\n  {n}  {reason}" for reason, n in reasons.most_common())
        if details:
            totals += "\n\n" + "\n".join(
                f"{u['site']['where']}  {u['site']['statement']}\n  {u['reason']}" for u in trial["unjudged"])
    blocks.append(totals + _accepted(data))
    failing = must_change(data, strict=strict)
    if failing:
        blocks.append(f"{len(failing)} more must change whatever the model says. "
                      f"Run `errlineup scan{' --strict' if strict else ''}` to see them.")
    return "\n\n".join(blocks)


def _finding(f: Data) -> str:
    first = f["sites"][0]
    lines = [f"{first['where']}  {first['statement']}", f"  {f['code']}: {f['detail']}"]
    if len(f["sites"]) > 1:
        lines += [f"    {s['where']}  {s['card']}" for s in f["sites"]]
    lines.append(f"  {f['advice']}")
    return "\n".join(lines)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _accepted(data: Data) -> str:
    verdicts = data["trial"]["verdicts"] if data["trial"] else []
    n = sum(f["accepted"] for f in data["findings"]) + sum(v["accepted"] and not v["clear"] for v in verdicts)
    return f" {n} accepted by the baseline." if n else ""


# GitHub


def as_github(data: Data, *, strict: bool, show_advice: bool) -> str:
    """Workflow commands that show up as annotations on a pull request."""
    lines = []
    for f in must_change(data, strict=strict):
        lines += [_annotation("error", s, f["code"], f"{f['detail']} {f['advice']}") for s in f["sites"]]
    if show_advice and not strict:
        lines += [_annotation("notice", f["sites"][0], f["code"], f"{f['detail']} {f['advice']}")
                  for f in advice(data)]
    for v in unclear(data):
        other = f" It reads like: {v['confused_with']['card']}" if v["confused_with"] else ""
        text = f"A reader who only sees \"{v['site']['statement']}\" can't tell what went wrong.{other}"
        lines.append(_annotation("error" if strict else "warning", v["site"], "unclear", text))
    return "\n".join(lines)


def _annotation(level: str, site: Data, title: str, text: str) -> str:
    def escape(value: str, more: str = "") -> str:
        value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        for c in more:
            value = value.replace(c, f"%{ord(c):02X}")
        return value

    return (f"::{level} file={escape(site['path'], ':,')},line={site['line']},"
            f"title=errlineup {escape(title, ':,')}::{escape(text)}")


# Baseline


def write_baseline(data: Data, file: Path) -> int:
    """Accept everything reported today. Sorted and readable, so it diffs well."""

    def describe(what: str, site: Data) -> str:
        return f"{what} {site['file']} {site['statement']}"

    accepted = {f["fingerprint"]: describe(f["code"], f["sites"][0]) for f in data["findings"]}
    if data["trial"]:
        accepted |= {f"unclear:{v['site']['fingerprint']}": describe("unclear", v["site"])
                     for v in data["trial"]["verdicts"] if not v["clear"]}
    ordered = dict(sorted(accepted.items(), key=lambda item: (item[1], item[0])))
    text = json.dumps({"format": FORMAT, "accepted": ordered}, indent=2, ensure_ascii=False)
    try:
        file.write_text(text + "\n", encoding="utf-8")
    except OSError as exc:
        raise BaselineError(f"can't write the baseline {file}: {exc.strerror}") from exc
    return len(accepted)


def read_baseline(file: Path) -> set[str]:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except OSError as exc:
        raise BaselineError(f"can't read the baseline {file}: {exc.strerror}") from exc
    except ValueError as exc:
        raise BaselineError(f"the baseline {file} isn't valid JSON: {exc}") from exc
    accepted = data.get("accepted") if isinstance(data, dict) else None
    if not isinstance(accepted, dict):
        raise BaselineError(f"{file} isn't an errlineup baseline: 'accepted' should be an object, got "
                            f"{accepted!r}. Create one with --write-baseline")
    if data.get("format") != FORMAT:
        raise BaselineError(f"{file} is a baseline in format {data.get('format')}, but this version reads "
                            f"format {FORMAT}. Create a new one with --write-baseline")
    return set(accepted)
