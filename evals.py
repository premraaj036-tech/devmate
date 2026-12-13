"""Step 3: ask DevMate fixed tasks and score the answers.

Run:  python evals.py      (uses docs/python_notes.pdf)
"""
import builtins
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver

import devmate

PAUSE = 8  # seconds between tasks, to stay inside free limits

# (question, a word the answer must contain, the correct page)
FOUND = [
    ("Can a list be changed after it is created?", "mutable|changed|yes", 1),
    ("Which method adds an item at the end of a list?", "append", 1),
    ("What is a tuple?", "immutable|cannot be changed", 2),
    ("Give the example of a tuple.", "4, 5", 2),
    ("How does a dictionary store data?", "key", 3),
    ("Can two keys in a dictionary be the same?", "unique|no", 3),
]
# The PDF says nothing about these, so DevMate must say so.
MISSING = ["What is a class?", "What is a decorator?",
           "What is a lambda function?", "What is a for loop?"]
REFUSAL = "not found in your documents"  # the sentence set in devmate.py
# (file with a bug, its test)
CODE = [
    ("def is_even(n):\n    return n % 2 == 1\n",
     "from app import is_even\n\ndef test_it():\n    assert is_even(4)\n    assert not is_even(3)\n"),
    ("def largest(items):\n    return min(items)\n",
     "from app import largest\n\ndef test_it():\n    assert largest([2, 9, 4]) == 9\n"),
]


def ask(model, question):
    """Ask in a fresh chat, so one task cannot help another."""
    agent = devmate.build_agent(model, InMemorySaver())
    result = agent.invoke({"messages": [("user", question)]},
                          {"configurable": {"thread_id": "eval"}, "recursion_limit": 30})
    used = [m.name for m in result["messages"] if m.type == "tool"]
    return result["messages"][-1].text, used


def check_found(model, question, words, page):
    answer, used = ask(model, f"According to my PDF: {question} Give the page number.")
    pages = {int(n) for n in re.findall(r"page\W*(\d+)", answer, re.I)}
    ok = ("search_docs" in used and pages == {page}
          and re.search(rf"\b({words})\b", answer, re.I) is not None)
    return ok, answer


def check_missing(model, question):
    answer, used = ask(model, f"According to my PDF: {question} Give the page number.")
    ok = "search_docs" in used and REFUSAL in answer.lower()
    return ok, answer


def check_code(model, code, test):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        (root / "app.py").write_text(code)
        (root / "test_app.py").write_text(test)
        devmate.ROOT = root
        answer, _ = ask(model, "The test is failing. Fix the bug in app.py. Do not change the test.")
        # Check the result ourselves instead of trusting the answer.
        run = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=root,
                             capture_output=True, text=True, timeout=60)
        ok = run.returncode == 0 and (root / "test_app.py").read_text() == test
    return ok, answer


def main(model):
    # No y/n questions during a test run. Code tasks stay in temporary folders.
    devmate.approved = lambda action: True
    tasks = ([("PDF", q, check_found, (q, w, p)) for q, w, p in FOUND]
             + [("Not in PDF", q, check_missing, (q,)) for q in MISSING]
             + [("Code fix", f"bug {i}", check_code, pair) for i, pair in enumerate(CODE, 1)])
    rows, passed, finished = [], 0, 0
    for number, (kind, name, check, args) in enumerate(tasks, 1):
        start = time.time()
        for attempt in (1, 2):
            try:
                ok, answer = check(model, *args)
                status = "PASS" if ok else "FAIL"
                finished += 1
                passed += ok
                break
            except Exception as error:
                status, answer = "ERROR", str(error)
                if attempt == 1:
                    print("  Error, waiting 60 seconds and trying again...")
                    time.sleep(60)
        seconds = time.time() - start
        print(f"{number:2}. {status:5} {kind}: {name} ({seconds:.1f}s)")
        if status != "PASS":
            print(f"      Answer: {answer[:200]}")
        rows.append(f"| {number} | {kind} | {name} | {status} | {seconds:.1f} |")
        time.sleep(PAUSE)
    score = f"Score: {passed}/{finished} passed ({len(tasks) - finished} errors)"
    print("\n" + score)
    report = ["# DevMate evaluation", f"Model: {devmate.MODEL}", score, "",
              "| # | Type | Task | Result | Seconds |", "|---|---|---|---|---|", *rows]
    (devmate.HISTORY.parent / "results.md").write_text("\n".join(report), encoding="utf-8")
    return passed, finished


if __name__ == "__main__":
    main(init_chat_model(devmate.MODEL))
