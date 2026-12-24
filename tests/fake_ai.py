"""A stand-in AI server that speaks the Ollama and OpenAI protocols over real HTTP."""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Iterable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from helpers import WordWitness

from errlineup.controls import questions
from errlineup.lineup import Question


def choose(prompt: str, card: str) -> str | None:
    """The letter in front of this card, if it is in the lineup."""
    for letter, text in re.findall(r"^([A-D])\. (.+)$", prompt, re.M):
        if text == card:
            return letter
    return None


class Reader:
    """Solves the controls, knows the right card for some messages, and says A to everything else."""

    def __init__(self, known: Iterable[tuple[str, str]] = (), *, competent: bool = True) -> None:
        self.known: dict[str, list[str]] = {}
        controls = [(q.statement, q.cards["ABCD".index(q.answer)]) for q in questions()] if competent else []
        for statement, card in [*known, *controls]:
            self.known.setdefault(statement, []).append(card)

    def __call__(self, prompt: str) -> str:
        cards = self.known.get(prompt.splitlines()[1], [])
        return next((letter for card in cards if (letter := choose(prompt, card))), "A")


class FakeAI:
    """Use as a context manager. `trouble` makes it misbehave."""

    def __init__(self, reader: Callable[[str], str] | None = None, *, model: str = "tiny:latest",
                 trouble: str = "") -> None:
        self.reader = reader or Reader()
        self.model = model
        self.trouble = trouble
        self.requests: list[tuple[str, dict, dict]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                outer.requests.append((self.path, dict(self.headers), {}))
                if outer.trouble == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "http://example.com/steal")
                    self.end_headers()
                elif self.path == "/api/tags":
                    self.reply({"models": [{"name": outer.model, "digest": "abcdef0123456789"}]})
                else:
                    self.reply({"error": "not found"}, 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, dict(self.headers), body))
                if self.misbehave(body):
                    return
                letter = outer.reader(body["messages"][-1]["content"])
                content = json.dumps({"choice": letter})
                if self.path == "/api/chat":
                    self.reply({"message": {"role": "assistant", "content": content}, "done": True})
                elif self.path == "/v1/chat/completions":
                    self.reply({"choices": [{"message": {"role": "assistant", "content": content}}]})
                else:
                    self.reply({"error": "not found"}, 404)

            def misbehave(self, body) -> bool:
                trouble = outer.trouble
                if trouble == "no think" and "think" in body:
                    self.reply({"error": '"tiny" does not support "think"'}, 400)
                elif trouble == "tight-lipped" and "reasoning_effort" in body:
                    self.reply({"error": "I don't like something about this request"}, 422)
                elif trouble == "picky" and body.keys() & {"temperature", "seed"}:
                    name = "temperature" if "temperature" in body else "seed"
                    self.reply({"error": {"message": f"Unsupported parameter: '{name}'"}}, 400)
                elif trouble == "no schema" and "response_format" in body:
                    self.reply({"error": "response_format is not supported"}, 400)
                elif trouble == "crash":
                    self.reply({"error": "out of memory"}, 500)
                elif trouble == "refuse":
                    self.reply({"error": "bad request"}, 400)
                elif trouble == "html":
                    self.raw(b"<html>hello</html>")
                elif trouble == "list":
                    self.raw(b"[1, 2]")
                elif trouble == "empty":
                    self.reply({})
                elif trouble == "huge":
                    self.raw(b" " * 1_200_000)
                elif trouble == "hang up":
                    self.connection.close()
                elif trouble == "slow":
                    time.sleep(1.5)
                    return False
                else:
                    return False
                return True

            def reply(self, data, status=200):
                self.raw(json.dumps(data).encode(), status)

            def raw(self, data, status=200):
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    @property
    def prompts(self) -> list[str]:
        return [body["messages"][-1]["content"] for path, _, body in self.requests if "messages" in body]

    def __enter__(self) -> FakeAI:
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self.server.shutdown()
        self.server.server_close()


class WordReader(Reader):
    """Solves the controls, then reads your messages by matching words with the cards.

    Not a good reader, but an honest one: it has no list of answers, so only better messages help it.
    """

    def __call__(self, prompt: str) -> str:
        statement = prompt.splitlines()[1]
        if statement in self.known:
            return super().__call__(prompt)
        cards = tuple(text for _, text in re.findall(r"^([A-D])\. (.+)$", prompt, re.M))
        return WordWitness().pick(Question(statement, cards, "A")) or "A"
