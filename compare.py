"""Compare one agent with the team on the same bug fixing tasks.

Run:  python compare.py
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from langchain.chat_models import init_chat_model
from langchain_core.callbacks import BaseCallbackHandler
from langgraph.checkpoint.memory import InMemorySaver

import devmate
from team import build_team

PAUSE = 20  # seconds between runs, to stay inside free limits
TASK = "Make all the tests pass. Fix the code, do not change the test file."

# name: (files with bugs, test file)
TASKS = {
    "even number": (
        {"app.py": "def is_even(n):\n    return n % 2 == 1\n"},
        "from app import is_even\n\ndef test_it():\n    assert is_even(4)\n    assert not is_even(3)\n"),
    "empty list": (
        {"app.py": "def average(items):\n    return sum(items) / len(items)\n"},
        "from app import average\n\ndef test_it():\n    assert average([2, 4]) == 3\n    assert average([]) == 0\n"),
    "two files": (
        {"prices.py": "def with_tax(price):\n    return price + 0.18\n",
         "cart.py": "from prices import with_tax\n\ndef total(items):\n    return with_tax(items[0])\n"},
        "from cart import total\n\ndef test_it():\n    assert round(total([100, 50]), 2) == 177\n"),
    "shared default": (
        {"app.py": "def add_item(item, basket=[]):\n    basket.append(item)\n    return basket\n"},
        "from app import add_item\n\ndef test_it():\n    assert add_item('a') == ['a']\n    assert add_item('b') == ['b']\n"),
}


class CountCalls(BaseCallbackHandler):
    """Counts how often the model is called. More calls cost more."""
    calls = 0

    def on_chat_model_start(self, *args, **kwargs):
        self.calls += 1


def solo(model, config):
    agent = devmate.build_agent(model, InMemorySaver())
    agent.invoke({"messages": [("user", TASK)]},
                 {**config, "configurable": {"thread_id": "compare"}, "recursion_limit": 30})


def team(model, config):
    build_team(model).invoke({"task": TASK}, config)


def run_one(model, work, files, test):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        for name, code in {**files, "test_app.py": test}.items():
            (root / name).write_text(code)
        devmate.ROOT = root
        counter, start = CountCalls(), time.time()
        try:
            work(model, {"callbacks": [counter]})
            check = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=root,
                                   capture_output=True, text=True, timeout=60)
            ok = check.returncode == 0 and (root / "test_app.py").read_text() == test
            result = "PASS" if ok else "FAIL"
        except Exception as error:
            print(f"Error: {str(error)[:200]}")
            result = "ERROR"
        return result, time.time() - start, counter.calls


def main(model):
    devmate.approved = lambda action: True  # only temporary folders are changed
    rows = []
    for name, (files, test) in TASKS.items():
        for label, work in (("one agent", solo), ("team", team)):
            print(f"\n===== {name}: {label} =====")
            result, seconds, calls = run_one(model, work, files, test)
            rows.append((name, label, result, seconds, calls))
            time.sleep(PAUSE)
    lines = ["| Task | Setup | Result | Seconds | Model calls |", "|---|---|---|---|---|"]
    lines += [f"| {n} | {l} | {r} | {s:.1f} | {c} |" for n, l, r, s, c in rows]
    for label in ("one agent", "team"):
        mine = [row for row in rows if row[1] == label]
        lines.append(f"\n{label}: {sum(r[2] == 'PASS' for r in mine)}/{len(mine)} passed, "
                     f"{sum(r[3] for r in mine):.0f}s, {sum(r[4] for r in mine)} model calls")
    report = "\n".join(lines)
    print("\n" + report)
    (devmate.HISTORY.parent / "compare.md").write_text(
        f"# One agent vs team\nModel: {devmate.MODEL}\n\n{report}\n", encoding="utf-8")


if __name__ == "__main__":
    main(init_chat_model(devmate.MODEL))
