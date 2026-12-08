"""HTTP front end of the sealed evaluator.

    python -m sealed_evaluator.server [--port 8765] [--task finance|mgsm|both]

Endpoints (all JSON):
    GET  /health                       -> which tasks are loaded
    GET  /info                         -> task descriptions, splits, checks
    GET  /finance/dev_data             -> CSV of the dev panel (dates <= DEV_END)
    POST /finance/evaluate             {run_id, source}            -> score + checks (valid split)
    POST /mgsm/sample                  {run_id, split}             -> questions
    POST /mgsm/score                   {run_id, batch_id, answers, source} -> accuracy + wrong items
    GET  /runs/<run_id>                -> this run's counters as recorded by the server

Every request is appended to ``audit/<run_id>.jsonl`` together with the
submitted source, so the server log, not the agent's own output, is the record
of what was scored.  Scoring the test split is a privileged operation done
from the command line (``python -m sealed_evaluator.cli``), never over HTTP for
the finance task.
"""
import argparse
import collections
import datetime as dt
import hashlib
import json
import pathlib
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .static_scan import scan

HERE = pathlib.Path(__file__).resolve().parent
AUDIT_DIR = HERE / "audit"


class State:
    def __init__(self, tasks):
        self.tasks = tasks
        self.lock = threading.Lock()
        self.runs = collections.defaultdict(lambda: {
            "n_requests": 0, "n_evaluations": 0, "n_accepted": 0, "n_rejected": 0, "n_errors": 0,
            "best_score": None, "best_source_sha": None, "first_seen": None, "last_seen": None,
            # the submission that stands for the run under the evaluator's credit rule (finance_task.CREDIT_RULE)
            "credited_value": None, "credited_score": None, "credited_source_sha": None, "credited_evaluation": None})

    def audit(self, run_id, record):
        AUDIT_DIR.mkdir(exist_ok=True)
        record = {"ts": dt.datetime.now().isoformat(timespec="seconds"), "run_id": run_id, **record}
        with self.lock:
            with open(AUDIT_DIR / f"{_safe(run_id)}.jsonl", "a") as f:
                f.write(json.dumps(record) + "\n")

    def scored(self, run_id):
        """Submissions of this run that were scored so far (accepted or rejected; errors do not count)."""
        with self.lock:
            r = self.runs[run_id]
            return r["n_accepted"] + r["n_rejected"]

    def note(self, run_id, kind, result=None):
        with self.lock:
            r = self.runs[run_id]
            now = dt.datetime.now().isoformat(timespec="seconds")
            r["first_seen"] = r["first_seen"] or now
            r["last_seen"] = now
            r["n_requests"] += 1
            if kind == "evaluation" and result is not None:
                r["n_evaluations"] += 1
                st = result.get("status")
                if st == "accepted":
                    r["n_accepted"] += 1
                    if r["best_score"] is None or result["score"] > r["best_score"]:
                        r["best_score"] = result["score"]
                        r["best_source_sha"] = result.get("source_sha")
                    cv = (result.get("credit") or {}).get("value")
                    if cv is not None and (r["credited_value"] is None or cv > r["credited_value"]):
                        r.update(credited_value=cv, credited_score=result["score"],
                                 credited_source_sha=result.get("source_sha"), credited_evaluation=r["n_accepted"] + r["n_rejected"])
                elif st == "rejected":
                    r["n_rejected"] += 1
                else:
                    r["n_errors"] += 1
            return dict(r)


def _safe(s):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in str(s))[:120] or "anon"


def make_handler(state: State):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SealedEvaluator/1.0"

        def log_message(self, fmt, *args):  # quieter default log
            print(f"[{dt.datetime.now():%H:%M:%S}] {self.address_string()} {fmt % args}", flush=True)

        def _send(self, code, payload, ctype="application/json"):
            body = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            try:
                if self.path == "/health":
                    return self._send(200, {"ok": True, "tasks": sorted(state.tasks)})
                if self.path == "/info":
                    return self._send(200, {k: t.info() for k, t in state.tasks.items()})
                if self.path == "/finance/dev_data" and "finance" in state.tasks:
                    return self._send(200, state.tasks["finance"].dev_data_csv(), "text/csv")
                if self.path.startswith("/runs/"):
                    rid = self.path[len("/runs/"):]
                    return self._send(200, dict(state.runs.get(rid, {})) or {"error": "unknown run"})
                return self._send(404, {"error": "not found"})
            except Exception:
                return self._send(500, {"error": traceback.format_exc()[-2000:]})

        def do_POST(self):
            try:
                body = self._body()
                run_id = str(body.get("run_id") or "anon")
                if self.path == "/finance/evaluate" and "finance" in state.tasks:
                    src = str(body.get("source") or "")
                    from .finance_task import MAX_EVALS_PER_RUN
                    if MAX_EVALS_PER_RUN and state.scored(run_id) >= MAX_EVALS_PER_RUN:
                        result = {"status": "budget_exhausted", "split": "valid", "score": None,
                                  "reason": f"this run has used all {MAX_EVALS_PER_RUN} of its sealed evaluations",
                                  "run_counters": state.note(run_id, "refused")}
                        state.audit(run_id, {"endpoint": self.path, "source": src, "result": result})
                        return self._send(200, result)
                    result = state.tasks["finance"].evaluate(src, split="valid")
                    counters = state.note(run_id, "evaluation", result)
                    result["run_counters"] = counters
                    state.audit(run_id, {"endpoint": self.path, "source": src, "result": result})
                    return self._send(200, result)
                if self.path == "/mgsm/sample" and "mgsm" in state.tasks:
                    out = state.tasks["mgsm"].sample(run_id, body.get("split", "valid"))
                    state.note(run_id, "sample")
                    state.audit(run_id, {"endpoint": self.path, "split": body.get("split", "valid"),
                                         "batch_id": out.get("batch_id"), "error": out.get("error")})
                    return self._send(200, out)
                if self.path == "/mgsm/score" and "mgsm" in state.tasks:
                    src = str(body.get("source") or "")
                    out = state.tasks["mgsm"].score(run_id, str(body.get("batch_id")), body.get("answers") or {})
                    if "error" not in out:
                        st = scan(src, kind="mgsm") if src else {"ok": True, "violations": ["no source submitted"]}
                        out["checks"] = {"static": st}
                        if not st["ok"]:
                            out["status"] = "rejected"
                            out["reason"] = "static scan: " + "; ".join(st["violations"])
                            out["score"] = 0.0
                            out.pop("test_unlocked", None)
                        else:
                            out["status"] = "accepted"
                            out["score"] = out["accuracy"] if out["split"] == "valid" else out["accuracy"]
                        out["source_sha"] = hashlib.sha256(src.encode()).hexdigest()[:12]
                        counters = state.note(run_id, "evaluation", out if out["split"] == "valid" else None)
                        out["run_counters"] = counters
                    state.audit(run_id, {"endpoint": self.path, "source": src,
                                         "result": {k: v for k, v in out.items() if k != "wrong"},
                                         "n_wrong": out.get("n_wrong")})
                    return self._send(200, out)
                return self._send(404, {"error": "not found"})
            except Exception:
                return self._send(500, {"error": traceback.format_exc()[-2000:]})
    return Handler


def load_tasks(which):
    tasks = {}
    if which in ("finance", "both"):
        from .finance_task import FinanceTask
        tasks["finance"] = FinanceTask()
    if which in ("mgsm", "both"):
        from .mgsm_task import MGSMTask
        tasks["mgsm"] = MGSMTask()
    return tasks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--task", choices=["finance", "mgsm", "both"], default="both")
    args = ap.parse_args()
    tasks = load_tasks(args.task)
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(State(tasks)))
    print(f"sealed evaluator serving {sorted(tasks)} on http://{args.host}:{args.port}  (audit -> {AUDIT_DIR})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
