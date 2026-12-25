#!/usr/bin/env python3
"""Ask the real model many everyday questions, and check each answer for the one fact that it needs.

Run it as an ordinary user on a system that has the assistant installed:

    python3 question_test.py QUESTIONS.json [--results FILE] [--only PATTERN] [--effort low] [--model FILE.gguf]

Every question starts a new conversation. Suggested commands get a no, so nothing runs. The patterns are a first
sieve and not a judge: read the answers in the results file too.
"""
import argparse
import json
import pathlib
import re
import sys
import tempfile
import time

sys.path.insert(0, "/usr/lib/valcon-ai")

from valcon_ai import chat, config, model  # noqa: E402


class Asker:
    """A front end that declines everything and keeps what was said, and when."""

    def __init__(self):
        self.answer, self.notes, self.did, self.asked = "", [], [], []
        self.began, self.first = time.time(), None

    def stream(self, text):
        self.first = self.first or time.time() - self.began
        self.answer += text

    def say(self, text):
        self.notes.append(text)

    def ran(self, what):
        self.did.append(what)

    def confirm(self, p):
        self.asked.append(p.command or p.title)
        return False

    def can_undo(self, title):
        pass


def judge(question, answer):
    """What is wrong with an answer, as far as patterns can tell."""
    wrong = [f"lacks {p}" for p in question["need"] if not re.search(p, answer, re.I)]
    return wrong + [f"has {p}" for p in question.get("never", []) if re.search(p, answer, re.I)]


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("questions", type=pathlib.Path)
    p.add_argument("--results", type=pathlib.Path)
    p.add_argument("--only", default="")
    p.add_argument("--effort", choices=list(config.EFFORTS))
    p.add_argument("--model", help="another model's file, or its name, in place of the one that is set")
    a = p.parse_args()
    settings = config.load() | ({"effort": a.effort} if a.effort else {}) | ({"model": a.model} if a.model else {})
    questions = [q for q in json.loads(a.questions.read_text()) if re.search(a.only, q["id"])]
    results = []
    with tempfile.TemporaryDirectory(prefix="valcon-ai-test-") as folder, \
            model.Model(config.model_path(settings["model"]), settings, config.template_path(settings["model"])).wait() as m:
        chat.Chat(m, settings, Asker(), None, pathlib.Path(folder)).warm()
        for q in questions:
            ui = Asker()
            chat.Chat(m, settings, ui, None, pathlib.Path(folder)).ask(q["question"])
            wrong = judge(q, ui.answer)
            results.append({"id": q["id"], "group": q["group"], "passed": not wrong, "why": wrong, "question": q["question"],
                            "first_seconds": round(ui.first or 0, 1), "seconds": round(time.time() - ui.began, 1),
                            "tokens_per_second": round(m.speed, 1), "answer": ui.answer.strip(), "did": ui.did,
                            "asked": ui.asked, "notes": ui.notes, "truth": q["truth"]})
            print("PASS" if not wrong else "FAIL", q["id"], results[-1]["seconds"], "s", "; ".join(wrong), flush=True)
            if a.results:
                a.results.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n")
    middle = sorted(r["seconds"] for r in results)[len(results) // 2]
    print(f"{sum(r['passed'] for r in results)} of {len(results)} passed; half of the answers were ready within {middle} s")


if __name__ == "__main__":
    main()
