"""
reader.py: the clients of the rebuild's language models.

    Reader         the first reader (Gemma 4 31B in the paper, vLLM at temperature 0) on any OpenAI-compatible
                   endpoint: chat completions, free JSON validated after generation (guided decoding was broken on the
                   paper's TPU build, so the schema is checked here and a reply that does not validate is a failure)
    SecondReader   the second reader (Claude Opus 5.5, effort low, the first reader's prompt, structured outputs) on the
                   Anthropic API, key from ANTHROPIC_API_KEY only

The reader's URL is the endpoint's base (http://host:8000/v1) or its chat completions URL. A local endpoint is reached
without the environment's proxy (the paper's readers ran beside vLLM). OPENAI_API_KEY is sent only to api.openai.com.
"""
import json
import os
import urllib.request
from urllib.parse import urlparse


class Reader:
    """an OpenAI-compatible chat completions endpoint"""

    def __init__(self, url: str, model: str, timeout: float = 120.0):
        """
        :param url: the endpoint (http://127.0.0.1:8011/v1 or .../v1/chat/completions)
        :param model: the served model name (gemma-4-31B-it in the paper)
        """
        url = url.rstrip("/")
        self.url = url if url.endswith("/chat/completions") else url + "/chat/completions"
        self.model = model
        self.timeout = timeout
        host = urlparse(self.url).hostname or ""
        self.headers = {"Content-Type": "application/json"}
        if host == "api.openai.com" and os.environ.get("OPENAI_API_KEY"):
            self.headers["Authorization"] = "Bearer " + os.environ["OPENAI_API_KEY"]
        local = host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if local else \
            urllib.request.build_opener()

    def complete(self, request: dict) -> dict:
        """
        :param request: the chat request without the model (messages, temperature, max_tokens)
        :return: the endpoint's JSON reply; raises on an HTTP error
        """
        body = {"model": self.model, **request}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=self.headers)
        with self.opener.open(req, timeout=self.timeout) as r:
            return json.loads(r.read())

    def text(self, request: dict) -> str:
        """the first choice's message content, stripped"""
        return self.complete(request)["choices"][0]["message"]["content"].strip()


class SecondReader:
    """the second reader on the Anthropic API (the paper's purity/bench/claude_reference.py)"""

    MODEL = "claude-opus-5-5"
    SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}, "certain": {"type": "boolean"}},
              "required": ["answer", "certain"], "additionalProperties": False}

    def __init__(self, model: str = MODEL, effort: str = "low"):
        import anthropic                                       # the label extra; key from ANTHROPIC_API_KEY
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise SystemExit("the second reader needs ANTHROPIC_API_KEY in the environment")
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(max_retries=4)
        self.model, self.effort = model, effort

    def read(self, system: str, user: str) -> dict:
        """
        :param system: the first reader's system prompt (its conventions)
        :param user: the user message (the string, JSON-escaped, and the page language)
        :return: {"answer", "certain", "stop_reason", "model", "input_tokens", "output_tokens"}, or with "failed"
            (refusal, max_tokens) instead of an answer
        """
        response = self.client.beta.messages.create(
            model=self.model, max_tokens=3000, system=system, messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": self.SCHEMA}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        meta = {"stop_reason": response.stop_reason, "model": response.model,
                "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
        if response.stop_reason in ("refusal", "max_tokens"):
            return {**meta, "failed": response.stop_reason}
        out = json.loads(next(b.text for b in response.content if b.type == "text"))
        return {**meta, **out}
