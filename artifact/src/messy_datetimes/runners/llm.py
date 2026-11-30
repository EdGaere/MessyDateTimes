"""
llm.py: the language models as a back end of the run verb (section "Language models"): one request per value (or per k values, the
in-prompt batching experiment), timed, the reply read as the paper reads it.

A reply becomes an answer in two steps, both as the authors' harness did:

    harness_prediction(raw, backend)   the harness's own clean-up of the reply (phd/models, serentec/ml/llm): for the
                                       open models, Responses.translate("str") -- the <think> tags dropped, stripped, one
                                       trailing '.', one trailing and one leading quote dropped -- then LoadModel: newlines
                                       and ``` removed, stripped. The proprietary models' answers came from the vendors'
                                       batch APIs, which skip translate: LoadModel's clean-up only
    final_answer(prediction)           the paper's reading (score_llm.py): the text after the last 'Answer:'; in a reply
                                       without one, the last ISO 8601 datetime or NONE it holds; else the reply whole

The answers file holds, per tier row: id, answer (scored), ms (the request's wall clock), prediction (the harness's
cleaned reply: the paper's "lenient" answer), raw (the reply as received), error (a request that failed after its
retries: answer null), and in batched mode the call and its wall clock.

Systems: a model of the registry (models.json: claude-haiku-5.5, gpt-5.4-mini, phi-4-mini, qwen3-4b, ...), or any
other model as <backend>:<model> -- vllm:<served model> (any OpenAI-compatible chat endpoint, --base-url),
openai:<model>, anthropic:<model>. Keys only from the environment: ANTHROPIC_API_KEY (anthropic), OPENAI_API_KEY
(openai); an OpenAI-compatible endpoint gets a key only when --api-key-env names the variable that holds it.
"""
import ipaddress
import json
import os
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from messy_datetimes.registry import load

BACKENDS = ("vllm", "openai", "anthropic")
DEFAULT_URL = {"vllm": "http://127.0.0.1:8000/v1", "openai": "https://api.openai.com/v1",
               "anthropic": "https://api.anthropic.com/v1"}
ANTHROPIC_VERSION = "2023-06-01"
MAX_TOKENS = 3000                        # every experiment of the paper: "prompt": {"max_tokens": 3000}
BATCHED_SEED = 20261018                  # make_batched_prompts.py: the family sample's seed

# ---- the paper's reading of a reply: score_llm.py's answer extraction, verbatim
ANSWER = re.compile(r"answer\s*:\s*", re.I)
# the comparator's ISO 8601 pattern (iso8601-regex-n-tz), or the abstention token
START = re.compile(r"(?=\d{4}-\d{1,2}-\d{1,2})")
NONE_TOKEN = re.compile(r"\bNONE\b")
LAST = re.compile(r"\d{4}-\d{1,2}-\d{1,2}(?:[T ]\d{1,2}(?::\d{1,2}){0,2}(?:[.,]\d+)?(?: ?(?:Z|[+-]\d{2}(?::?\d{2})?)(?![\d:]))?)?|\bNONE\b")


def final_answer(text: Optional[str]) -> Optional[str]:
    """
    :param text: the harness's prediction (harness_prediction), None for no reply
    :return: the text after the last 'Answer:'; else the last ISO 8601 sequence or NONE; else the whole reply
    """
    if text is None:
        return None
    parts = ANSWER.split(text)
    if len(parts) > 1:
        return parts[-1].strip().strip("'\"`.")
    # the last place a date STARTS: the harness removes newlines, so "...05:50:00." + "2021-11-24T05:50:00" arrive glued
    # and a left-to-right match would read ".2021" as a fraction of the first candidate
    starts = [m.start() for m in START.finditer(text) if m.start() == 0 or not text[m.start() - 1].isdigit()]
    nones = [m.start() for m in NONE_TOKEN.finditer(text)]
    if not starts and not nones:
        return text
    if nones and (not starts or nones[-1] > starts[-1]):
        return "NONE"
    return LAST.match(text, starts[-1]).group(0)


# ---- the harness's clean-up of a reply
def translate_str(raw: str) -> str:
    """serentec Responses.translate(raw, return_type="str"): the reasoning tags dropped, then one trailing '.', one
    trailing quote and one leading quote"""
    for token in ("<think>", "</think>"):
        if token in raw:
            raw = raw.replace(token, "").strip()
    raw = raw.strip()
    if raw.endswith("."):
        raw = raw[:-1]
    if raw.endswith('"') or raw.endswith("'"):
        raw = raw[:-1]
    if raw.startswith('"') or raw.startswith("'"):
        raw = raw[1:]
    return raw


def load_model_clean(prediction: Optional[str]) -> Optional[str]:
    """phd LoadModel.predict / predict_batch: newlines and ``` removed, stripped; a non-string passes unchanged"""
    if isinstance(prediction, str):
        return prediction.replace("\n", "").replace("```", "").strip()
    return prediction


def harness_prediction(raw: Optional[str], backend: str) -> Optional[str]:
    """
    :param raw: the reply as received (the message content, or the joined text blocks); None for no text
    :param backend: vllm (the open models: through Responses.translate) or openai / anthropic (the vendors' batch
        APIs: LoadModel's clean-up only)
    :return: the prediction the harness recorded
    """
    if raw is None:
        return None
    if backend == "vllm":
        p = translate_str(raw)
        if "</think>" in p:                                  # the vLLM plugin's own guard (never true after translate)
            p = p.split("</think>")[-1].strip()
        return load_model_clean(p)
    return load_model_clean(raw)


# ---- prompts
def prompt_spec(prompt_id: str) -> Dict:
    prompts = load("prompts")["prompts"]
    if prompt_id not in prompts:
        raise SystemExit(f"unknown prompt '{prompt_id}'; prompts: {', '.join(prompts)}")
    return prompts[prompt_id]


def render(prompt_id: str, value: str) -> Tuple[str, str]:
    """:return: (system prompt, user prompt) of one value, as the harness's Prompts.generate renders it"""
    p = prompt_spec(prompt_id)
    if p["group"] == "batched":
        return render_batched([value])
    return p["system"], p["template"].replace("{input_sequence}", str(value))


def render_batched(values: List[str]) -> Tuple[str, str]:
    """:return: (system prompt, user prompt) of k values in one prompt (make_batched_prompts.py)"""
    p = prompt_spec("batched")
    k = len(values)
    lines = "\n".join(f"{i}. {v}" for i, v in enumerate(values, start=1))
    head, tail = (p["head_1"], p["tail_1"]) if k == 1 else (p["head_k"], p["tail_k"])
    return p["system"], head.replace("{k}", str(k)) + lines + tail.replace("{k}", str(k))


def batched_calls(rows: List[Dict], k: int, seed: int = BATCHED_SEED, composition: str = "random") -> List[List[Dict]]:
    """
    the calls of k values (make_batched_prompts.py). random: the rows shuffled once with the seed and cut into
    consecutive calls. family: every call holds values of one family (the families and each family's rows shuffled
    with the seed); when k exceeds the largest family, the rows grouped by family and cut into consecutive calls
    """
    if composition == "random":
        order = list(range(len(rows)))
        random.Random(seed).shuffle(order)
        return [[rows[i] for i in order[b:b + k]] for b in range(0, len(order), k)]
    if composition != "family":
        raise SystemExit(f"batch composition '{composition}': random or family")
    rnd = random.Random(seed)
    families = sorted({r["family"] for r in rows})
    rnd.shuffle(families)
    by = {f: [r for r in rows if r["family"] == f] for f in families}
    for f in families:
        rnd.shuffle(by[f])
    if k > max(len(v) for v in by.values()):
        grouped = [r for f in families for r in by[f]]
        return [grouped[b:b + k] for b in range(0, len(grouped), k)]
    return [by[f][b:b + k] for f in families for b in range(0, len(by[f]), k)]


# ---- the answer lines of a batched reply (bench_full/llm/batched/align_lib.py, verbatim in substance)
ISO = re.compile(r"^(?:-?\d{4}-\d{1,2}-\d{1,2}(?:[T ]\d{1,2}(?::\d{1,2}){0,2}(?:[.,]\d+)?(?: ?(?:Z|[+-]\d{2}(?::?\d{2})?))?)?|NONE)$")
LINE = re.compile(r"^\s*(?:\*\*)?(\d{1,4})\s*[.):\]-]\s*(?:\*\*)?\s*(.*?)\s*(?:\*\*)?\s*$")
# the answer of a value lost to alignment: a well-formed datetime no reference holds, so it is wrong on both tasks
ALIGN = "1111-11-11T11:11:11"


def _clean_line(a: str) -> str:
    a = a.strip().strip("'\"`").strip()
    return re.sub(r"^<|>$", "", a).strip()                    # '<ISO 8601 or NONE>' echoed as brackets


def line_answer(text: str) -> Optional[str]:
    """final_answer applied to one answer line: None when the line holds no answer"""
    parts = ANSWER.split(text)
    if len(parts) > 1:
        text = parts[-1].strip().strip("'\"`.")
        if ISO.match(text):
            return text
    starts = [m.start() for m in START.finditer(text) if m.start() == 0 or not text[m.start() - 1].isdigit()]
    nones = [m.start() for m in NONE_TOKEN.finditer(text)]
    if not starts and not nones:
        return None
    if nones and (not starts or nones[-1] > starts[-1]):
        return "NONE"
    return LAST.match(text, starts[-1]).group(0)


def align(response: Optional[str], k: int) -> Tuple[List[str], Dict[str, int]]:
    """
    :param response: the reply of one call of k values, None when the call failed
    :param k: the values of the call
    :return: (the answer of each value, the alignment errors by kind). A line "<n>. <answer>" goes to value n when n is
        in range and free; lines without a number are extra when the reply numbers its lines, and fill the values in
        order when it numbers none. A value without a line (missing) or with a line holding no ISO 8601 sequence and no
        NONE (unparseable) gets ALIGN, which is wrong on both tasks
    """
    err: Dict[str, int] = {}
    bump = lambda kind, n=1: err.__setitem__(kind, err.get(kind, 0) + n)
    if response is None:
        bump("call_failed", k)
        return [ALIGN] * k, err
    out: List[Optional[str]] = [None] * k
    numbered = [(LINE.match(l), l) for l in response.split("\n") if l.strip()]
    has_numbers = any(m for m, _ in numbered)
    extra = out_of_order = last = 0
    for m, l in numbered:
        if has_numbers:
            if not m:
                extra += 1
                continue
            n, a = int(m.group(1)), _clean_line(m.group(2))
            if not 1 <= n <= k or out[n - 1] is not None:
                extra += 1
                continue
            if n < last:
                out_of_order += 1
            last = max(last, n)
            out[n - 1] = a
        else:
            i = next((j for j in range(k) if out[j] is None), None)
            if i is None:
                extra += 1
                continue
            out[i] = _clean_line(l)
    if extra:
        bump("extra_lines", extra)
    if out_of_order:
        bump("out_of_order", out_of_order)
    answers = []
    for a in out:
        if a is None:
            bump("missing")
            answers.append(ALIGN)
            continue
        a = a if ISO.match(a) else line_answer(a)
        if a is None:
            bump("unparseable")
            answers.append(ALIGN)
        else:
            answers.append(a)
    return answers, err


# ---- systems
def model_systems() -> List[str]:
    """the registry's model ids (run --system)"""
    return list(load("models")["models"])


def is_model_system(system: str) -> bool:
    """True for a registry model or <backend>:<model>"""
    return system in load("models")["models"] or (":" in system and system.split(":", 1)[0] in BACKENDS)


def resolve(system: str, model_name: str = None, reasoning: str = None) -> Dict:
    """
    :param system: a registry id or <backend>:<model>
    :param model_name: the model name to send (default: the registry's model; for vLLM the name the server serves)
    :param reasoning: on, off or None (the model's default); off only for models with a reasoning switch (Qwen3, Claude
        Haiku 5.5)
    :return: {"backend", "model", "request" (the sampling and length settings sent), "registry" (the entry or None)}
    """
    models = load("models")["models"]
    if system in models:
        m = models[system]
        request = dict(m["request"])
        if reasoning not in (None, "on"):
            if reasoning not in m.get("reasoning", {}):
                raise SystemExit(f"{system} has no reasoning switch; --reasoning applies to "
                                 f"{', '.join(k for k, v in models.items() if 'reasoning' in v)}")
            request.update(m["reasoning"][reasoning])
        return {"backend": m["backend"], "model": model_name or m["model"], "request": request, "registry": system}
    backend, _, name = system.partition(":")
    if backend not in BACKENDS or not (name or model_name):
        raise SystemExit(f"unknown model system '{system}': a registry model ({', '.join(models)}) or "
                         f"<backend>:<model> with backend {', '.join(BACKENDS)}")
    if reasoning not in (None, "on"):
        raise SystemExit("--reasoning off applies to registry models with a reasoning switch only")
    request = {"vllm": {"max_tokens": MAX_TOKENS, "temperature": 0, "seed": 42},
               "openai": {"max_completion_tokens": MAX_TOKENS},
               "anthropic": {"max_tokens": MAX_TOKENS}}[backend]
    # a vLLM sensitivity setting (round 5, 2026-11-07): MESSY_DATETIMES_VLLM_REPETITION_PENALTY, unset by default, so
    # greedy decoding is unchanged; when set, the request (and so every index record) carries it
    penalty = os.environ.get("MESSY_DATETIMES_VLLM_REPETITION_PENALTY")
    if backend == "vllm" and penalty:
        request = {**request, "repetition_penalty": float(penalty)}
    return {"backend": backend, "model": model_name or name, "request": request, "registry": None}


def with_token_cap(request: Dict, cap: int) -> Dict:
    """the request with its output-length setting replaced by cap"""
    key = "max_completion_tokens" if "max_completion_tokens" in request else "max_tokens"
    return {**request, key: cap}


def batched_cap(registry: Optional[str], k: int, reasoning: str = None) -> int:
    """
    :param registry: the model's registry id, None for <backend>:<model>
    :param reasoning: on, off or None (the model's default, on)
    :return: the output tokens of a prompt of k values: 40 per value + 50, at most 32,000; for a model whose reasoning
        counts against the output (registry batched_max_tokens: Claude Haiku 5.5), the paper's cap of the next k it ran
    """
    caps = load("models")["models"].get(registry or "", {}).get("batched_max_tokens")
    if caps and reasoning != "off":
        steps = sorted((int(x), c) for x, c in caps.items())
        return next((c for x, c in steps if k <= x), steps[-1][1])
    return min(32000, 40 * k + 50)


def is_loopback(url: str) -> bool:
    """True for an endpoint on this machine (localhost, 127.0.0.0/8, ::1), which no proxy of the environment reaches"""
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def proxy_variables() -> List[str]:
    """the proxy variables set in the environment (httpx sends the requests through them)"""
    return [v for v in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
            if os.environ.get(v)]


class ContextExceeded(RuntimeError):
    """the prompt alone fills the server's context: no request is sent"""


class Client:
    """one backend's chat endpoint over httpx; thread-safe, retried on rate limits, server errors and timeouts"""

    def __init__(self, backend: str, base_url: str = None, api_key_env: str = None, timeout: float = 600.0,
                 retries: int = 3, transport=None, fit_context: bool = False):
        """fit_context: a vLLM request's max_tokens is cut to the context its prompt leaves (fit_context)"""
        import httpx
        self.backend = backend
        self.fit = fit_context
        self.base_url = (base_url or DEFAULT_URL[backend]).rstrip("/")
        headers = {"content-type": "application/json"}
        if backend == "anthropic":
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                raise SystemExit("ANTHROPIC_API_KEY is not set")
            headers.update({"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION})
        else:
            env = "OPENAI_API_KEY" if backend == "openai" else api_key_env
            key = os.environ.get(env) if env else None
            if backend == "openai" and not key:
                raise SystemExit("OPENAI_API_KEY is not set")
            if env and not key:
                raise SystemExit(f"{env} is not set")
            if key:
                headers["authorization"] = f"Bearer {key}"
        self.retries = retries
        self.key_hint = {"anthropic": "check ANTHROPIC_API_KEY", "openai": "check OPENAI_API_KEY"}.get(
            backend, f"check {api_key_env}" if api_key_env else "does the endpoint need a key? (--api-key-env)")
        # a server on this machine is reached directly: a proxy of the environment answers 403 for 127.0.0.1
        self.trust_env = not is_loopback(self.base_url)
        self.http = httpx.Client(headers=headers, timeout=timeout, transport=transport, trust_env=self.trust_env)

    def payload(self, model: str, system: str, user: str, request: Dict,
                turns: List[Tuple[str, str]] = ()) -> Tuple[str, Dict]:
        """:return: (endpoint, JSON body) of one request; turns: (role, text) after the user prompt (a repair round)"""
        messages = [{"role": "user", "content": user}] + [{"role": r, "content": t} for r, t in turns]
        if self.backend == "anthropic":
            return f"{self.base_url}/messages", {"model": model, "system": system, "messages": messages, **request}
        return f"{self.base_url}/chat/completions", {"model": model, "messages": [{"role": "system", "content": system}]
                                                     + messages, **request}

    @staticmethod
    def reply(backend: str, body: Dict) -> Tuple[Optional[str], Dict]:
        """:return: (the reply text, None when it holds none; usage and stop reason)"""
        if backend == "anthropic":
            texts = [b.get("text", "") for b in body.get("content", []) if b.get("type") == "text"]
            usage = body.get("usage", {})
            return ("".join(texts) if texts else None), {"tokens_in": usage.get("input_tokens"),
                                                         "tokens_out": usage.get("output_tokens"),
                                                         "stop": body.get("stop_reason")}
        choice = body["choices"][0]
        usage = body.get("usage") or {}
        return choice["message"].get("content"), {"tokens_in": usage.get("prompt_tokens"),
                                                  "tokens_out": usage.get("completion_tokens"),
                                                  "stop": choice.get("finish_reason")}

    def fit_context(self, model: str, system: str, user: str, request: Dict,
                    turns: List[Tuple[str, str]] = ()) -> Tuple[Dict, Dict]:
        """
        a vLLM request whose prompt plus max_tokens exceeds the server's context (vLLM rejects it) gets the context
        left as its max_tokens, counted by the server's /tokenize with the same chat template; any other backend, or a
        server without /tokenize, keeps the request as it is
        :return: (the request to send, {"prompt_tokens", "context", "max_tokens_sent"} or {}); raises ContextExceeded
            when the prompt alone fills the context
        """
        if self.backend != "vllm" or "max_tokens" not in request:
            return request, {}
        root = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        _, body = self.payload(model, system, user, request, turns)
        tok = {"model": model, "messages": body["messages"], "add_generation_prompt": True}
        if "chat_template_kwargs" in request:
            tok["chat_template_kwargs"] = request["chat_template_kwargs"]
        try:
            j = self.http.post(f"{root}/tokenize", json=tok, timeout=60.0).json()
            count, context = int(j["count"]), int(j["max_model_len"])
        except Exception:
            return request, {}
        fitted = min(request["max_tokens"], context - count)
        if fitted < 1:
            raise ContextExceeded(f"the prompt holds {count} tokens, the context {context}")
        return {**request, "max_tokens": fitted}, {"prompt_tokens": count, "context": context, "max_tokens_sent": fitted}

    def chat(self, model: str, system: str, user: str, request: Dict,
             turns: List[Tuple[str, str]] = ()) -> Tuple[Optional[str], Dict]:
        """
        :return: (reply text or None, info: ms of the successful attempt, tokens, stop reason, attempts, and with
            fit_context the context fit); raises RuntimeError when every attempt failed, ContextExceeded (with
            fit_context) when the prompt alone fills the server's context
        """
        import httpx
        fit = {}
        if self.fit:
            request, fit = self.fit_context(model, system, user, request, turns)
        url, body = self.payload(model, system, user, request, turns)
        last = None
        for attempt in range(self.retries + 1):
            t0 = time.perf_counter()
            try:
                r = self.http.post(url, json=body)
                ms = 1000.0 * (time.perf_counter() - t0)
                if r.status_code == 200:
                    text, info = self.reply(self.backend, r.json())
                    return text, {"ms": ms, "attempts": attempt + 1, **info, **fit}
                last = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code not in (408, 409, 429) and r.status_code < 500:
                    break                                    # a request the endpoint rejects: no retry
            except httpx.HTTPError as e:
                last = f"{type(e).__name__}: {e}"[:300]
            if attempt < self.retries:
                time.sleep(min(60.0, 2.0 * 2 ** attempt))
        raise RuntimeError(last)

    def probe(self, model: str):
        """
        one GET of the endpoint's model list before the pass, so that an endpoint that cannot answer stops the run
        before it writes a row: an unreachable endpoint or a refused request ends the run; a vLLM list without the
        model warns (vLLM serves a model under the name it was started with: --model-name); any other reply lets the
        run go on (not every OpenAI-compatible server lists its models)
        """
        import httpx
        try:
            r = self.http.get(f"{self.base_url}/models", timeout=30.0)
        except httpx.HTTPError as e:
            raise SystemExit(f"cannot reach {self.base_url} ({type(e).__name__}: {e}): start the server, or pass "
                             "--base-url")
        if r.status_code in (401, 403, 407):
            proxies = proxy_variables() if self.trust_env and r.status_code != 401 else []     # a proxy denies: 403, 407
            hint = self.key_hint + (f"; or a proxy answered ({', '.join(proxies)} set; no_proxy names the hosts that "
                                    "bypass it)" if proxies else "")
            raise SystemExit(f"{self.base_url} refused the request (HTTP {r.status_code}: "
                             f"{' '.join(r.text.split())[:200]}): {hint}")
        if r.status_code != 200 or self.backend != "vllm":
            return
        try:
            served = [m["id"] for m in r.json()["data"]]
        except (ValueError, KeyError, TypeError):
            return
        if served and model not in served:
            print(f"warning: {self.base_url} serves {', '.join(served)}, not {model}: pass --model-name with the name "
                  "it serves", file=sys.stderr)


def add_arguments(g):
    """the language models' own options of the run verb (run.py defines --system --tier --prompt --base-url)"""
    g.add_argument("--model-name", help="the model name to send (default: the registry's; for vLLM the name the server "
                                        "serves, e.g. microsoft/Phi-4-mini-instruct)")
    g.add_argument("--reasoning", choices=["on", "off"],
                   help="Qwen3: off sends chat_template_kwargs enable_thinking=false; Claude Haiku 5.5: off sends "
                        "thinking {type: disabled} (default: the model's own, on)")
    g.add_argument("--max-tokens", type=int,
                   help=f"output cap (default {MAX_TOKENS}, as the paper; batched: 40 per value + 50, at most 32,000)")
    g.add_argument("--concurrency", type=int, default=1,
                   help="requests in flight (default 1: one value at a time, the paper's latency setting; the paper's "
                        "vLLM answers ran with 128)")
    g.add_argument("--values-per-prompt", type=int, default=0, metavar="K",
                   help="in-prompt batching: K values per prompt, the batched prompt (0, the default: one value per "
                        "request with --prompt)")
    g.add_argument("--batch-composition", choices=["random", "family"], default="random",
                   help="in-prompt batching: the values of a prompt drawn at random (default, the paper's main "
                        "result) or from one family of the tier")
    g.add_argument("--api-key-env", help="for an OpenAI-compatible endpoint (vllm:...): the environment variable "
                                         "holding its key (default: no key sent)")
    g.add_argument("--request-timeout", type=float, default=600.0, help="seconds per request (default 600)")
    g.add_argument("--retries", type=int, default=3, help="retries of a request after a rate limit, a server error "
                                                          "or a timeout (default 3)")


def _done_ids(out_path: Path) -> Dict[str, Dict]:
    """the rows of an earlier, interrupted run of the same file that have an answer (resume)"""
    done = {}
    if out_path.exists():
        for line in open(out_path, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                if not r.get("error"):
                    done[r["id"]] = r
    return done


def paper_prompt(model: Dict, reasoning: str = None) -> str:
    """
    :param model: a registry model (registry/models.json)
    :param reasoning: on, off or None (the model's default, on)
    :return: the prompt of the model's row of the paper's main results table under that thinking setting; for a setting the paper
        did not run (Claude Haiku 5.5 with thinking off), the prompt of its row
    """
    rows = {r["reasoning"]: r["prompt"] for r in model["paper_rows"]}
    return rows.get(reasoning or "on") or next(iter(rows.values()))


def run(a, rows: List[Dict], out_path, transport=None) -> Dict:
    """
    :param a: the run verb's arguments: system, prompt, base_url and this module's options
    :param rows: the tier rows to run, in tier order (each with id and input)
    :param out_path: the answers file (JSONL); an interrupted run of the same file resumes, keeping its answered rows
    :param transport: an httpx transport (tests)
    :return: the run's meta (system, backend, model, prompt, request settings, counts, timing)
    """
    out_path = Path(out_path)
    # 1.0.15: a registry model runs, by default, as a row of the paper's main results table (registry paper_rows): Qwen3 14B, run
    # with thinking off only, defaults to off; the row's prompt is the default prompt (paper_prompt below)
    _reg = load("models")["models"].get(a.system)
    if _reg and getattr(a, "reasoning", None) is None and {r["reasoning"] for r in _reg["paper_rows"]} == {"off"}:
        a.reasoning = "off"
    spec = resolve(a.system, getattr(a, "model_name", None), getattr(a, "reasoning", None))
    registry = load("models")["models"].get(spec["registry"]) if spec["registry"] else None
    k = getattr(a, "values_per_prompt", 0) or 0
    prompt = getattr(a, "prompt", None)
    if k:
        if prompt not in (None, "batched"):
            raise SystemExit("--values-per-prompt uses the batched prompt; leave --prompt out")
        prompt = "batched"
    else:
        prompt = prompt or (paper_prompt(registry, getattr(a, "reasoning", None)) if registry else "direct2")
        if prompt == "batched":
            k = 1
    composition = getattr(a, "batch_composition", None) or "random"
    prompt_spec(prompt)
    cap = getattr(a, "max_tokens", None) or (batched_cap(spec["registry"], k, getattr(a, "reasoning", None)) if k else MAX_TOKENS)
    request = with_token_cap(spec["request"], cap)
    client = Client(spec["backend"], getattr(a, "base_url", None), getattr(a, "api_key_env", None),
                    getattr(a, "request_timeout", 600.0), getattr(a, "retries", 3), transport)
    client.probe(spec["model"])
    done = _done_ids(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    f = open(out_path, "w", encoding="utf-8")
    for r in done.values():                                   # keep the answered rows, drop the failed ones
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
    f.flush()
    counts = {"rows": len(rows), "resumed": 0, "answered": 0, "errors": 0, "alignment_errors": {}}

    def write(rec):
        with lock:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            counts["errors" if rec.get("error") else "answered"] += 1
            if rec.get("error"):
                counts.setdefault("first_error", rec["error"])

    def one(row):
        system, user = render(prompt, row["input"])
        rec = {"id": row["id"], "answer": None, "ms": None, "prediction": None, "raw": None}
        try:
            raw, info = client.chat(spec["model"], system, user, request)
            pred = harness_prediction(raw, spec["backend"])
            rec.update({"answer": final_answer(pred), "ms": info["ms"], "prediction": pred, "raw": raw,
                        "tokens_in": info["tokens_in"], "tokens_out": info["tokens_out"], "stop": info["stop"]})
        except RuntimeError as e:
            rec["error"] = str(e)
        write(rec)

    def call(index_rows):
        index, batch = index_rows
        system, user = render_batched([r["input"] for r in batch])
        raw, info, error = None, {}, None
        try:
            raw, info = client.chat(spec["model"], system, user, request)
        except RuntimeError as e:
            error = str(e)
        answers, err = align(raw, len(batch))
        with lock:
            for kind, n in err.items():
                counts["alignment_errors"][kind] = counts["alignment_errors"].get(kind, 0) + n
        for pos, (r, ans) in enumerate(zip(batch, answers)):
            rec = {"id": r["id"], "answer": ans, "ms": info["ms"] / len(batch) if info else None, "call": index,
                   "pos": pos, "k": len(batch), "call_ms": info.get("ms")}
            if pos == 0:
                rec["raw"] = raw
            if pos == 0 and info:
                rec.update({"tokens_in": info.get("tokens_in"), "tokens_out": info.get("tokens_out"), "stop": info.get("stop")})
            if error:
                rec["error"] = error
            write(rec)

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    t0 = time.perf_counter()
    workers = max(1, getattr(a, "concurrency", 1) or 1)
    with ThreadPoolExecutor(workers) as pool:
        if k:
            calls = [(i, c) for i, c in enumerate(batched_calls(rows, k, composition=composition)) if not all(r["id"] in done for r in c)]
            counts["resumed"] = sum(r["id"] in done for r in rows)
            list(pool.map(call, calls))
        else:
            todo = [r for r in rows if r["id"] not in done]
            counts["resumed"] = len(rows) - len(todo)
            list(pool.map(one, todo))
    f.close()
    seconds = time.perf_counter() - t0
    # the file in tier order once complete (rows finish out of order when requests run in parallel)
    by_id = {}
    for line in open(out_path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            by_id[r["id"]] = r
    with open(out_path, "w", encoding="utf-8") as g:
        for row in rows:
            if row["id"] in by_id:
                g.write(json.dumps(by_id[row["id"]], ensure_ascii=False) + "\n")
    ms = sorted(r["ms"] for r in by_id.values() if r.get("ms") is not None)
    return {"system": a.system, "runtime": "llm", "backend": spec["backend"], "model": spec["model"],
            "registry_model": spec["registry"], "revision": registry.get("revision") if registry else None,
            "endpoint": client.base_url, "prompt": prompt, "values_per_prompt": k or None,
            "batch_composition": composition if k else None,
            "reasoning": getattr(a, "reasoning", None), "request": request, "concurrency": workers,
            "started": started, "seconds": round(seconds, 3),
            "latency_ms_p50": ms[len(ms) // 2] if ms else None,
            "median_ms": (ms[(len(ms) - 1) // 2] + ms[len(ms) // 2]) / 2 if ms else None, **counts,
            "reading": "final_answer(harness_prediction(raw, backend)) (messy_datetimes.runners.llm)"}
