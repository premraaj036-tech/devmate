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
reviews = accounts.run("SELECT stars, comment, updated FROM dm_reviews ORDER BY updated DESC")
lines = ["# Feedback to review", "", "## What users say about DevMate", ""]
if reviews:
    average = sum(r[0] for r in reviews) / len(reviews)
    spread = ", ".join(f"{n} star: {sum(1 for r in reviews if r[0] == n)}" for n in (5, 4, 3, 2, 1))
    lines += [f"{len(reviews)} reviews, average {average:.1f} out of 5 ({spread}).", "",
              "Read the low scores first: each one is something to improve. Names are not shown here.", ""]
    for stars, comment, updated in reviews:
        lines += [f"- {'*' * stars} ({stars}/5), {time.strftime('%Y-%m-%d', time.gmtime(updated))}"
                  + (": " + " ".join(comment.split()) if comment else "")]
else:
    lines += ["No reviews yet.", ""]
lines += ["", "## Wrong answers", "",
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
print(f"Wrote feedback_cases.md: {len(reviews)} reviews and {len(bad)} wrong answers out of {len(rows)} ratings.",
      file=sys.stderr)
