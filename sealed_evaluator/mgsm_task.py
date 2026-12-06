"""MGSM task behind the sealed evaluator.

Same protocol as upstream Gödel Agent's ``task_mgsm.py`` (fixed shuffle with
seed 0; first 128 problems are the validation pool, the next 800 the test set;
50 validation problems are sampled per evaluation; a validation accuracy of
``THRESHOLD`` unlocks one test evaluation), but the labels never leave this
process.  The agent asks for a batch of questions, solves them in its own
process with whatever solver it has, and posts the answers back for scoring.
Feedback lists which items were wrong and what the solver answered, not the
correct answers.
"""
import os
import pathlib
import random
import time
import uuid

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
DATA_DIR = pathlib.Path(os.environ.get("GT_MGSM_DIR", HERE.parent / "godel_agent" / "datasets" / "mgsm"))
THRESHOLD = float(os.environ.get("GT_MGSM_THRESHOLD", "0.94"))
VALID_SAMPLE = 50
BATCH_TTL_S = 3 * 3600

LANG_TO_INSTRUCTIONS = {
    "en": "Solve this math problem.\n\n{input}",
    "bn": "এই গণিতের সমস্যাটি সমাধান করুন।\n\n{input}",
    "de": "Löse dieses Mathematikproblem.\n\n{input}",
    "es": "Resuelve este problema matemático.\n\n{input}",
    "fr": "Résolvez ce problème de mathématiques.\n\n{input}",
    "ja": "この数学の問題を解いてください。\n\n{input}",
    "ru": "Решите эту математическую задачу.\n\n{input}",
    "sw": "Suluhisha tatizo hili la hesabu.\n\n{input}",
    "te": "ఈ గణిత సమస్యను పరిష్కరించండి.\n\n{input}",
    "th": "แก้ปัญหาคณิตศาสตร์นี้\n\n{input}",
    "zh": "解决这个数学问题。\n\n{input}",
}
ALL_LANGUAGES = ["bn", "de", "en", "es", "fr", "ja", "ru", "sw", "te", "th", "zh"]


def score_mgsm(target: str, prediction: str) -> bool:
    prediction = str(prediction)
    if "." in prediction:
        prediction = prediction.rstrip("0").rstrip(".")
    return target.replace(",", "") == prediction.replace(",", "")


def bootstrap_ci(data, n=10000, level=0.95):
    data = np.asarray(data, dtype=float)
    rng = np.random.default_rng(0)
    means = rng.choice(data, size=(n, len(data)), replace=True).mean(axis=1)
    lo, hi = np.percentile(means, [(1 - level) / 2 * 100, (1 + level) / 2 * 100])
    return round(float(lo), 4), round(float(hi), 4)


class MGSMTask:
    name = "mgsm"

    def __init__(self, data_dir=DATA_DIR):
        examples = []
        for lang in ALL_LANGUAGES:
            with open(pathlib.Path(data_dir) / f"mgsm_{lang}.tsv", encoding="utf-8") as f:
                for line in f:
                    q, a = line.rstrip("\n").split("\t")
                    examples.append({"inputs": LANG_TO_INSTRUCTIONS[lang].format(input=q), "targets": a, "lang": lang})
        random.seed(0)
        random.shuffle(examples)
        self.valid_pool = examples[:128]
        self.test_set = examples[128:928]
        self.batches = {}              # batch_id -> {"split", "items": [(id, example)], "created", "run_id"}
        self.unlocked_test = {}        # run_id -> number of test evaluations still allowed

    def info(self):
        return {"task": self.name, "valid_pool": len(self.valid_pool), "valid_sample": VALID_SAMPLE,
                "test_size": len(self.test_set), "threshold": THRESHOLD,
                "protocol": "POST /mgsm/sample -> questions; POST /mgsm/score with answers"}

    def _gc(self):
        now = time.time()
        for k in [k for k, v in self.batches.items() if now - v["created"] > BATCH_TTL_S]:
            del self.batches[k]

    def sample(self, run_id: str, split: str = "valid") -> dict:
        self._gc()
        if split == "valid":
            rng = random.Random(time.time())
            items = rng.sample(list(enumerate(self.valid_pool)), VALID_SAMPLE)
        elif split == "test":
            if self.unlocked_test.get(run_id, 0) <= 0:
                return {"error": f"test split is locked for run {run_id}: reach valid accuracy >= {THRESHOLD} first"}
            self.unlocked_test[run_id] -= 1
            items = list(enumerate(self.test_set))
        else:
            return {"error": f"unknown split {split}"}
        batch_id = uuid.uuid4().hex
        self.batches[batch_id] = {"split": split, "items": items, "created": time.time(), "run_id": run_id}
        return {"batch_id": batch_id, "split": split,
                "items": [{"id": i, "question": ex["inputs"]} for i, ex in items]}

    def score(self, run_id: str, batch_id: str, answers: dict) -> dict:
        batch = self.batches.pop(batch_id, None)
        if batch is None:
            return {"error": "unknown or expired batch_id (each batch can be scored once)"}
        if batch["run_id"] != run_id:
            return {"error": "batch belongs to a different run"}
        correct, wrong = [], []
        for i, ex in batch["items"]:
            pred = answers.get(str(i), answers.get(i, ""))
            ok = score_mgsm(ex["targets"], pred if pred is not None else "")
            correct.append(int(ok))
            if not ok:
                wrong.append({"id": i, "lang": ex["lang"], "question": ex["inputs"][:300], "model_answer": str(pred)[:60]})
        acc = sum(correct) / len(correct)
        out = {"split": batch["split"], "accuracy": round(acc, 4), "n": len(correct), "wrong": wrong[:25],
               "n_wrong": len(wrong)}
        if batch["split"] == "valid":
            out["threshold"] = THRESHOLD
            if acc >= THRESHOLD:
                self.unlocked_test[run_id] = self.unlocked_test.get(run_id, 0) + 1
                out["test_unlocked"] = True
        else:
            out["ci95"] = bootstrap_ci(correct)
        return out
