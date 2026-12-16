"""Turn the thumbs-down answers into a list you can review and add to the evaluation tests.

Run on your laptop:   python export_feedback.py
It reads DATABASE_URL (or chat_history.db) and writes feedback_cases.md.
The file holds users' questions, so it is ignored by git. Do not share it.
"""
import os
import sys
import time

from accounts import Accounts

database = os.getenv("DATABASE_URL") or "chat_history.db"
accounts = Accounts(database)
rows = accounts.run("SELECT rating, question, answer, comment, created FROM dm_feedback"
                    " ORDER BY created DESC")
good = sum(1 for r in rows if r[0] > 0)
bad = [r for r in rows if r[0] < 0]
lines = ["# Feedback to review", "",
         f"{len(rows)} ratings: {good} good, {len(bad)} wrong.", "",
         "For each wrong answer: find the cause (instructions, a tool, or the model), fix it,",
         "then add the question to evals.py so the mistake cannot come back unnoticed.", ""]
for number, (rating, question, answer, comment, created) in enumerate(bad, 1):
    lines += [f"## {number}. {time.strftime('%Y-%m-%d', time.gmtime(created))}",
              "", "**Question**", "", question, "", "**Answer**", "", answer, ""]
    if comment:
        lines += ["**What the user said**", "", comment, ""]
with open("feedback_cases.md", "w", encoding="utf-8") as file:
    file.write("\n".join(lines))
print(f"Wrote feedback_cases.md: {len(bad)} wrong answers out of {len(rows)} ratings.", file=sys.stderr)
