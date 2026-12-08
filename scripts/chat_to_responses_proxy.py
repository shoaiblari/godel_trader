#!/usr/bin/env python
"""Let the agent use an OpenAI key directly: translate its planner calls to the Responses API.

    python scripts/chat_to_responses_proxy.py [--host 127.0.0.1] [--port 8787] [--log FILE]

Why this exists.  The agent speaks Chat Completions, as upstream Gödel Agent does.  Its planner
call carries function tools and, from batch 4 on, a reasoning effort.  OpenAI's own
``/v1/chat/completions`` refuses that combination for gpt-5.4 ("Function tools with
reasoning_effort are not supported ... use /v1/responses").  OpenRouter accepts the same
request and translates it; that is how batches 4 to 6 ran.  To run the unchanged agent on an
OpenAI key, this proxy does the translation:

* a Chat Completions request that has both ``tools`` and ``reasoning_effort`` is rewritten as a
  Responses request, and the answer is rewritten back into the Chat Completions shape;
* every other request (the solver's calls, the model list) is passed through untouched.

Point the agent at it with ``LLM_BASE_URL=http://<host>:<port>/v1`` (``scripts/run_experiment.py
--provider openai --llm-base-url ...``).  The proxy holds no key: it forwards the Authorization
header it receives.  It logs one line per request, without any content.

What the translation does, so that a reader can judge how close it is to the OpenRouter path:

* messages: system and user messages keep their role and text; an assistant message becomes a
  text message (if it has text) followed by one ``function_call`` item per tool call; a tool
  message becomes a ``function_call_output`` item with the same call id.  The optional ``name``
  of a message is dropped: the Responses API has no such field;
* tools: the same name, description and JSON schema, with ``strict`` off as in Chat Completions;
* reasoning: ``{"effort": <reasoning_effort>}``; no reasoning summary is requested, and nothing
  of a step's reasoning is kept or sent back (``store`` is off), so every step reasons afresh,
  as on the OpenRouter path;
* ``temperature`` is not forwarded on a translated call (reasoning models do not take it);
* usage: input, cached input, output and reasoning token counts are mapped to the Chat
  Completions field names the agent reads.
"""
import argparse
import datetime as dt
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "https://api.openai.com/v1"
TIMEOUT = 900            # seconds; the agent gives up on a call after its own, shorter timeout
_log_lock = threading.Lock()
_log_file = None


def log(line):
    with _log_lock:
        text = f"{dt.datetime.now():%H:%M:%S} " + re.sub(r"sk-[A-Za-z0-9_*.\-]+", "<key>", line)    # an error text may quote a key
        print(text, flush=True)
        if _log_file:
            _log_file.write(text + "\n")
            _log_file.flush()


def _text(content):
    """Chat Completions content (a string, None, or a list of parts) as plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)


def to_responses(body):
    """A Chat Completions request body as a Responses request body."""
    items = []
    for m in body.get("messages") or []:
        role = m.get("role")
        if role == "tool":
            items.append({"type": "function_call_output", "call_id": m.get("tool_call_id"), "output": _text(m.get("content"))})
        elif role == "assistant":
            text = _text(m.get("content"))
            if text:
                items.append({"role": "assistant", "content": text})
            for call in m.get("tool_calls") or []:
                fn = call.get("function") or {}
                items.append({"type": "function_call", "call_id": call.get("id"), "name": fn.get("name"),
                              "arguments": fn.get("arguments") or "{}"})
        else:                                   # system, developer, user
            items.append({"role": role, "content": _text(m.get("content"))})
    tools = []
    for t in body.get("tools") or []:
        fn = t.get("function") or {}
        tools.append({"type": "function", "name": fn.get("name"), "description": fn.get("description") or "",
                      "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
                      "strict": bool(fn.get("strict", False))})
    req = {"model": body["model"], "input": items, "tools": tools, "store": False,
           "reasoning": {"effort": body["reasoning_effort"]}}
    choice = body.get("tool_choice")
    if isinstance(choice, dict) and choice.get("type") == "function":
        req["tool_choice"] = {"type": "function", "name": (choice.get("function") or {}).get("name")}
    elif choice is not None:
        req["tool_choice"] = choice
    for src, dst in (("prompt_cache_key", "prompt_cache_key"), ("parallel_tool_calls", "parallel_tool_calls"),
                     ("max_completion_tokens", "max_output_tokens"), ("max_tokens", "max_output_tokens")):
        if body.get(src) is not None:
            req[dst] = body[src]
    if (body.get("response_format") or {}).get("type") == "json_object":
        req["text"] = {"format": {"type": "json_object"}}
    return req


def to_chat(resp, model):
    """A Responses answer as a Chat Completions answer."""
    parts, calls = [], []
    for item in resp.get("output") or []:
        if item.get("type") == "message":
            for c in item.get("content") or []:
                if c.get("type") in ("output_text", "refusal"):
                    parts.append(c.get("text") or c.get("refusal") or "")
        elif item.get("type") == "function_call":
            calls.append({"id": item.get("call_id"), "type": "function",
                          "function": {"name": item.get("name"), "arguments": item.get("arguments") or "{}"}})
    message = {"role": "assistant", "content": "".join(parts) or None}
    if calls:
        message["tool_calls"] = calls
    u = resp.get("usage") or {}
    usage = {"prompt_tokens": u.get("input_tokens", 0), "completion_tokens": u.get("output_tokens", 0),
             "total_tokens": u.get("total_tokens", 0),
             "prompt_tokens_details": {"cached_tokens": (u.get("input_tokens_details") or {}).get("cached_tokens", 0)},
             "completion_tokens_details": {"reasoning_tokens": (u.get("output_tokens_details") or {}).get("reasoning_tokens", 0)}}
    finish = "tool_calls" if calls else ("length" if resp.get("status") == "incomplete" else "stop")
    return {"id": resp.get("id"), "object": "chat.completion", "created": int(resp.get("created_at") or time.time()),
            "model": resp.get("model") or model, "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": usage}


def upstream(method, path, headers, data=None):
    req = urllib.request.Request(UPSTREAM + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except OSError as e:                        # no connection, a reset, a timeout: the agent retries on 502
        return 502, json.dumps({"error": {"message": f"proxy could not reach the API: {type(e).__name__}",
                                          "type": "server_error"}}).encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):               # the default access log is replaced by log() below
        pass

    def _headers(self):
        h = {"Content-Type": "application/json"}
        for name in ("Authorization", "OpenAI-Organization", "OpenAI-Project"):
            if self.headers.get(name):
                h[name] = self.headers[name]
        return h

    def _send(self, status, payload):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _path(self):
        return self.path[3:] if self.path.startswith("/v1/") else self.path     # UPSTREAM already ends in /v1

    def do_GET(self):
        if self.path in ("/health", "/v1/health"):
            return self._send(200, b'{"ok": true}')
        status, payload = upstream("GET", self._path(), self._headers())
        log(f"GET {self.path} passed through -> {status}")
        self._send(status, payload)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        t0 = time.time()
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = None
        translate = (isinstance(body, dict) and self._path().rstrip("/") == "/chat/completions" and body.get("tools")
                     and body.get("reasoning_effort") not in (None, "", "none"))
        if not translate:
            status, payload = upstream("POST", self._path(), self._headers(), raw)
            log(f"POST {self.path} model={body.get('model') if isinstance(body, dict) else '?'} passed through -> {status} "
                f"in {time.time() - t0:.1f}s")
            return self._send(status, payload)
        try:
            req = to_responses(body)
        except Exception as e:                  # a request this proxy cannot translate is a client error
            log(f"POST {self.path} could not be translated: {type(e).__name__}: {e}")
            return self._send(400, json.dumps({"error": {"message": f"proxy could not translate the request: {e}",
                                                         "type": "invalid_request_error"}}).encode())
        status, payload = upstream("POST", "/responses", self._headers(), json.dumps(req).encode())
        if status != 200:
            log(f"POST {self.path} model={body.get('model')} translated -> {status} in {time.time() - t0:.1f}s")
            return self._send(status, payload)
        resp = json.loads(payload)
        if resp.get("status") == "failed" or resp.get("error"):
            err = resp.get("error") or {"message": "the response failed", "type": "server_error"}
            log(f"POST {self.path} model={body.get('model')} translated -> response failed: {str(err.get('message'))[:120]}")
            return self._send(500, json.dumps({"error": err}).encode())
        chat = to_chat(resp, body.get("model"))
        u = chat["usage"]
        log(f"POST {self.path} model={body.get('model')} answered by {resp.get('model')} translated -> 200 in {time.time() - t0:.1f}s "
            f"input={u['prompt_tokens']} cached={u['prompt_tokens_details']['cached_tokens']} output={u['completion_tokens']} "
            f"reasoning={u['completion_tokens_details']['reasoning_tokens']} tool_calls={len(chat['choices'][0]['message'].get('tool_calls') or [])}")
        self._send(200, json.dumps(chat).encode())


def main():
    global UPSTREAM, _log_file
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--upstream", default=UPSTREAM, help="OpenAI-compatible API root, ending in /v1")
    ap.add_argument("--log", help="also append the request log to this file")
    args = ap.parse_args()
    UPSTREAM = args.upstream.rstrip("/")
    if args.log:
        _log_file = open(args.log, "a")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    log(f"chat-to-responses proxy on {args.host}:{args.port}, upstream {UPSTREAM}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
