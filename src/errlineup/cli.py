"""The command line."""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__, config, report
from .analysis import Analysis, analyse
from .lineup import LETTERS, LineupMaker
from .store import Store, StoreError
from .trial import run
from .web.server import Dashboard, DashboardError
from .witness import OllamaWitness, OpenAIWitness, Witness, WitnessError, is_local

OK, FINDINGS, PROBLEM, NO_WITNESS = 0, 1, 2, 3
DEFAULT_DB = ".errlineup/results.db"


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    try:
        code: int = args.run(args)
        sys.stdout.flush()
        return code
    except WitnessError as exc:
        return _fail(str(exc), NO_WITNESS)
    except KeyboardInterrupt:
        saved = ". Answers so far are saved, so the next run continues from here"
        return _fail("stopped" + (saved if args.run is _lineup else ""), 130)
    except BrokenPipeError:
        # Someone closed the pipe, as `| head` does. Python would complain again when it exits.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return OK
    except (config.ConfigError, report.BaselineError, StoreError, DashboardError, OSError) as exc:
        return _fail(str(exc), PROBLEM)


def _fail(message: str, code: int) -> int:
    print(f"errlineup: {message}", file=sys.stderr)
    return code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="errlineup", description="Can anyone tell what broke from the error message alone?")
    parser.add_argument("--version", action="version", version=f"errlineup {__version__}")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    where = argparse.ArgumentParser(add_help=False)
    where.add_argument("at", metavar="FILE:LINE", help="where the message is")

    project = argparse.ArgumentParser(add_help=False)
    project.add_argument("path", nargs="?", default=".", help="folder or file to read (default: here)")
    project.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                         help="leave out matching files or folders, such as 'legacy/' (repeatable)")
    project.add_argument("--no-logs", action="store_true", help="ignore log calls")

    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--format", choices=["text", "json", "github"], default="text")
    output.add_argument("--strict", action="store_true",
                        help="also fail on advice and on messages the model finds unclear")
    output.add_argument("--advice", action="store_true", help="also show messages that could say more")
    output.add_argument("--baseline", metavar="FILE", help="ignore what this file accepts")
    output.add_argument("--write-baseline", metavar="FILE", help="accept everything found now")

    database = argparse.ArgumentParser(add_help=False)
    database.add_argument("--db", default=DEFAULT_DB, metavar="FILE",
                          help=f"where answers and results are kept (default: {DEFAULT_DB})")

    scan = commands.add_parser("scan", parents=[project, output], help="find problems without AI")
    scan.set_defaults(run=_scan)

    lineup = commands.add_parser("lineup", parents=[project, output, database],
                                 help="ask a local model which messages can be understood")
    lineup.add_argument("--model", help="model name, such as gemma4:12b")
    lineup.add_argument("--api", choices=config.APIS, help="how to talk to the model (default: ollama)")
    lineup.add_argument("--url", help="address of the model server")
    lineup.add_argument("--allow-remote", action="store_true",
                        help="allow a server that isn't this machine. Parts of your code are sent to it")
    lineup.add_argument("--timeout", type=_seconds, default=120, metavar="SECONDS", help="per question")
    lineup.add_argument("--limit", type=_positive, metavar="N", help="judge only the first N messages")
    lineup.add_argument("--details", action="store_true", help="list the messages that weren't judged")
    lineup.set_defaults(run=_lineup)

    show = commands.add_parser("show", parents=[where, project],
                               help="show the exact question a model gets for one message")
    show.set_defaults(run=_show)

    serve = commands.add_parser("serve", parents=[project, database],
                                help="open the dashboard and play lineups yourself")
    serve.add_argument("--port", type=int, default=4774)
    serve.add_argument("--host", default="127.0.0.1",
                       help="address to listen on (default: this machine only)")
    serve.add_argument("--allow-host", action="append", default=[], metavar="NAME",
                       help="extra host name the dashboard may be opened with (repeatable)")
    serve.set_defaults(run=_serve)
    return parser


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, got {value}")
    return value


def _seconds(text: str) -> float:
    value = float(text)
    if not 0 < value < 86400:
        raise argparse.ArgumentTypeError(f"must be more than 0 and less than a day, got {text}")
    return value


def _load(args: argparse.Namespace) -> tuple[config.Config, Analysis]:
    if not Path(args.path).exists():
        raise FileNotFoundError(f"no such file or folder: {args.path}")
    settings = config.load(Path(args.path))
    analysis = analyse(args.path, exclude=[*settings.exclude, *args.exclude],
                       logs=settings.logs and not args.no_logs)
    for p in analysis.result.problems:
        print(f"errlineup: skipped {analysis.path(p.file)}:{p.line}, {p.reason}", file=sys.stderr)
    if not analysis.result.files:
        raise FileNotFoundError(f"no Python files to read in {args.path}")
    return settings, analysis


def _accepted(args: argparse.Namespace, settings: config.Config) -> set[str]:
    file = args.baseline or settings.baseline
    if not file or args.write_baseline:
        return set()
    return report.read_baseline(Path(file))


def _finish(args: argparse.Namespace, data: report.Data, text: str, *, strict: bool) -> int:
    if args.write_baseline:
        n = report.write_baseline(data, Path(args.write_baseline))
        print(f"Accepted {n} in {args.write_baseline}. From now on only new ones fail.")
        return OK
    if args.format == "json":
        print(report.as_json(data))
    elif args.format == "github":
        annotations = report.as_github(data, strict=strict, show_advice=args.advice)
        if annotations:
            print(annotations)
    else:
        print(text)
    if report.must_change(data, strict=strict) or (strict and report.unclear(data)):
        return FINDINGS
    return PROBLEM if data["problems"] else OK


def _scan(args: argparse.Namespace) -> int:
    settings, analysis = _load(args)
    strict = args.strict or settings.strict
    data = report.collect(analysis, accepted=_accepted(args, settings))
    text = report.scan_text(data, strict=strict, show_advice=args.advice)
    return _finish(args, data, text, strict=strict)


def _lineup(args: argparse.Namespace) -> int:
    settings, analysis = _load(args)
    accepted = _accepted(args, settings)
    witness = _witness(args, settings)
    with Store(args.db) as store:
        trial = run(analysis.result.sites, witness, store, twins=analysis.twins, limit=args.limit,
                    progress=_progress)
        _progress("", 0, 0)
        data = report.collect(analysis, trial, accepted)
        store.save_run(str(Path(args.path).resolve()), data)
    strict = args.strict or settings.strict
    code = _finish(args, data, report.lineup_text(data, strict=strict, details=args.details), strict=strict)
    return code if trial.qualification.passed else NO_WITNESS


def _witness(args: argparse.Namespace, settings: config.Config) -> Witness:
    model = args.model or settings.model
    if not model:
        raise WitnessError("which model? Pass --model, for example --model gemma4:12b")
    kind = OllamaWitness if (args.api or settings.api) == "ollama" else OpenAIWitness
    url = args.url or settings.url or kind.DEFAULT_URL
    return kind(model, url, allow_remote=args.allow_remote, timeout=args.timeout)


def _progress(what: str, done: int, total: int) -> None:
    """One line that rewrites itself. Only for people, never for logs."""
    if sys.stderr.isatty():
        sys.stderr.write(f"\r\x1b[K{what} {done + 1}/{total}" if total else "\r\x1b[K")
        sys.stderr.flush()


def _show(args: argparse.Namespace) -> int:
    _, analysis = _load(args)
    file, _, line = args.at.rpartition(":")
    if not file or not line.isdigit():
        return _fail(f"expected FILE:LINE, got {args.at!r}", PROBLEM)
    wanted = Path(os.path.normpath(file)).as_posix()
    here = [s for s in analysis.result.sites if wanted in (analysis.path(s.file), s.file)]
    found = [s for s in here if s.line == int(line)]
    if not found:
        near = sorted(here, key=lambda s: abs(s.line - int(line)))[:3]
        hint = f". Nearby: {', '.join(analysis.where(s) for s in near)}" if near else ""
        return _fail(f"no error message at {args.at}{hint}", PROBLEM)
    maker = LineupMaker(analysis.result.sites, analysis.twins)
    for site in found:
        lineup = maker.make(site)
        if isinstance(lineup, str):
            print(f"{site.statement}\n{site.card}\n\nNo question is asked about this message: {lineup}.")
            continue
        question = lineup.question(0)
        print(f"{question.text}\n\nThe answer is {question.answer}. "
              f"The model gets this {len(LETTERS)} times, with the situations in rotated order.")
    return OK


def _serve(args: argparse.Namespace) -> int:
    settings, analysis = _load(args)
    exclude = [*settings.exclude, *args.exclude]
    logs = settings.logs and not args.no_logs
    with Store(args.db) as store:
        dashboard = Dashboard(analysis, store, rescan=lambda: analyse(args.path, exclude=exclude, logs=logs),
                              host=args.host, port=args.port, allowed_hosts=args.allow_host)
        print(f"Dashboard: {dashboard.url}\nPress Ctrl+C to stop.", flush=True)
        if not is_local(f"http://{args.host}"):
            print("Anyone who can reach this machine can open it and read parts of your code.",
                  file=sys.stderr)
        with contextlib.suppress(KeyboardInterrupt):
            dashboard.serve_forever()
        dashboard.close()
    return OK
