"""Witnesses: whoever looks at a lineup and picks a suspect."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Protocol
from urllib.parse import urlsplit

from .lineup import LETTERS, Question

INSTRUCTIONS = (
    "You are a software engineer reading an error message. You have no traceback. Exactly one of the four "
    "situations produced the message. Pick the one that fits it best, even if you are unsure. "
    'Reply only with JSON such as {"choice": "A"}.'
)
SCHEMA = {
    "type": "object",
    "properties": {"choice": {"type": "string", "enum": list(LETTERS)}},
    "required": ["choice"],
}
API_KEY_VARIABLE = "ERRLINEUP_API_KEY"
MAX_REPLY_BYTES = 1_000_000


class WitnessError(Exception):
    """The witness can't be reached or can't be used."""


class Witness(Protocol):
    """Anything with these two members can judge a lineup."""

    @property
    def identity(self) -> str:
        """Changes whenever the same question might get another answer. Part of the cache key."""

    def pick(self, question: Question) -> str | None:
        """A letter from A to D, or None if there was no usable answer."""


class OllamaWitness:
    """A model served by Ollama."""

    DEFAULT_URL = "http://127.0.0.1:11434"

    def __init__(self, model: str, url: str = DEFAULT_URL, *, allow_remote: bool = False,
                 timeout: float = 120) -> None:
        self.model = model
        self._http = _Http(url, "Ollama", "Start it with `ollama serve`.", allow_remote, timeout)
        self._extra: dict[str, Any] = {"think": False}
        self._identity: str | None = None

    @property
    def identity(self) -> str:
        """Includes the digest, because a tag such as `latest` can point to a new model tomorrow."""
        if self._identity is None:
            listed = self._http.call("/api/tags").get("models")
            models = [m for m in listed if isinstance(m, dict)] if isinstance(listed, list) else []
            wanted = {self.model, f"{self.model}:latest"}
            found = next((m for m in models if m.get("name") in wanted), None)
            if found is None:
                raise WitnessError(f"Ollama doesn't have the model {self.model}. Get it with "
                                   f"`ollama pull {self.model}`.")
            self._identity = f"ollama:{found.get('name')}@{str(found.get('digest', ''))[:12]}"
        return self._identity

    def pick(self, question: Question) -> str | None:
        body = {
            "model": self.model,
            "stream": False,
            "messages": _chat(question),
            "format": SCHEMA,
            "options": {"temperature": 0, "seed": 7, "num_predict": 1024},
        }
        try:
            reply = self._http.call("/api/chat", body | self._extra)
        except _Refused as exc:
            if "think" not in str(exc) or not self._extra:
                raise
            self._extra = {}  # this model has no thinking switch
            reply = self._http.call("/api/chat", body)
        message = reply.get("message")
        return read_letter(message.get("content") if isinstance(message, dict) else None)


class OpenAIWitness:
    """A model behind an OpenAI-compatible API, such as llama.cpp, LM Studio or vLLM."""

    DEFAULT_URL = "http://127.0.0.1:8080"

    def __init__(self, model: str, url: str = DEFAULT_URL, *, allow_remote: bool = False,
                 timeout: float = 120) -> None:
        self.model = model
        url = url.rstrip("/").removesuffix("/v1")
        self._http = _Http(url, "the model server", "Check that it is running.", allow_remote, timeout,
                           api_key=os.environ.get(API_KEY_VARIABLE))
        self._url = url
        # Nice to have. The first ones are the easiest to do without.
        self._extra: dict[str, Any] = {
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "pick", "strict": True,
                                                "schema": SCHEMA | {"additionalProperties": False}}},
            "seed": 7,
            "temperature": 0,
            # A model that thinks first can take minutes per question. Servers have two ways to stop it.
            "chat_template_kwargs": {"enable_thinking": False},
            "reasoning_effort": "none",
        }

    @property
    def identity(self) -> str:
        return f"openai:{self.model}@{self._url}"

    def pick(self, question: Question) -> str | None:
        body = {"model": self.model, "messages": _chat(question)}
        while True:
            try:
                reply = self._http.call("/v1/chat/completions", body | self._extra)
                break
            except _Refused as exc:
                self._leave_out(exc)
        try:
            return read_letter(reply["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            return None

    def _leave_out(self, refusal: _Refused) -> None:
        """Not every server takes every option. Drop the one it names, or else one after the other."""
        if not self._extra:
            raise refusal
        unwanted = [name for name in self._extra if name in str(refusal)] or list(self._extra)[:1]
        self._extra = {name: value for name, value in self._extra.items() if name not in unwanted}


def read_letter(reply: object) -> str | None:
    """The chosen letter, if the reply contains exactly one clear choice."""
    if not isinstance(reply, str):
        return None
    text = re.sub(r"<think>.*?</think>", "", reply, flags=re.S).strip()
    choices = set(re.findall(r'"choice"\s*:\s*"([^"]*)"', text))
    if len(choices) == 1:
        text = choices.pop()
    m = re.fullmatch(r"""["'(]*([A-Da-d])["').:]*""", text.strip())
    return m[1].upper() if m else None


def is_local(url: str) -> bool:
    """True only for this machine. Names other than localhost are not looked up, since DNS can lie."""
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _chat(question: Question) -> list[dict[str, str]]:
    return [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": question.text}]


class _Refused(WitnessError):
    """The server understood us and said no (HTTP 400 or 422)."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect could carry your code to another host."""

    def redirect_request(self, *_: Any, **__: Any) -> None:
        return None


class _Http:
    def __init__(self, url: str, name: str, hint: str, allow_remote: bool, timeout: float,
                 api_key: str | None = None) -> None:
        self.url, self.name, self.hint, self.timeout = url.rstrip("/"), name, hint, timeout
        parts = urlsplit(self.url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise WitnessError(f"{self.url!r} isn't a web address. Use something like http://127.0.0.1:11434.")
        local = is_local(self.url)
        if not local and not allow_remote:
            raise WitnessError(f"{parts.hostname} isn't this machine, and the questions contain parts of "
                               "your code. Pass --allow-remote if you want to send them there.")
        self.headers = {"Content-Type": "application/json"}
        if api_key:
            self.headers["Authorization"] = f"Bearer {api_key}"
        handlers: list[Any] = [_NoRedirects()]
        if local:
            handlers.append(urllib.request.ProxyHandler({}))
        self.opener = urllib.request.build_opener(*handlers)

    def call(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET, or POST when there is a body. Every failure becomes a WitnessError in plain words."""
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.url + path, data, self.headers)  # noqa: S310 (scheme checked)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(MAX_REPLY_BYTES + 1)
        except urllib.error.HTTPError as exc:
            detail = " ".join(exc.read(2000).decode("utf-8", "replace").split())[:300]
            kind = _Refused if exc.code in (400, 422) else WitnessError
            raise kind(f"{self.name} at {self.url} answered HTTP {exc.code}: {detail or exc.reason}") from exc
        except TimeoutError as exc:
            raise self._too_slow() from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise self._too_slow() from exc
            raise WitnessError(f"can't reach {self.name} at {self.url}. {self.hint} ({exc.reason})") from exc
        except OSError as exc:
            raise WitnessError(f"lost the connection to {self.name} at {self.url}: {exc}") from exc
        if len(raw) > MAX_REPLY_BYTES:
            raise WitnessError(f"{self.name} at {self.url} sent more than {MAX_REPLY_BYTES} bytes "
                               "for one letter")
        try:
            reply = json.loads(raw)
        except ValueError as exc:
            raise WitnessError(f"{self.name} at {self.url} sent something that isn't JSON") from exc
        if not isinstance(reply, dict):
            raise WitnessError(f"{self.name} at {self.url} sent a {type(reply).__name__} "
                               "where an object belongs")
        return reply

    def _too_slow(self) -> WitnessError:
        return WitnessError(f"{self.name} at {self.url} gave no answer within {self.timeout:g} seconds. "
                            "Try a smaller model or a longer --timeout.")
