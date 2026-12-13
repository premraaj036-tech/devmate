# DevMate

A coding and document assistant built with LangChain and LangGraph.

## What it does
- Reads and edits code and runs pytest, asking for approval before writing or running
- Answers questions from PDF files with the page number
- Saves chat history for each user name in SQLite
- Has an evaluation script for document answers, refusals and bug fixes

## Run it (Windows PowerShell)
    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    $env:GOOGLE_API_KEY="your-key"
    $env:DEVMATE_MODEL="google_genai:gemini-3.5-flash-lite"
    .venv\Scripts\python devmate.py sample

## Evaluation
    .venv\Scripts\python evals.py

Latest run: 12/12 tasks passed (see results.md). This is a small test set, not a
measure of general accuracy. An earlier run scored 10/12 because the scorer
missed correct refusals, so the agent now uses one fixed refusal sentence.

## Limitations
- No login: anyone who types a user name can see that chat
- No sandbox: tests run on your own computer, so use trusted projects only
- Scanned (image only) PDFs cannot be read

## One agent vs team
Both passed 4/4 small bug fixes. The team (planner, coder, tester, reviewer) used 45 model calls against 30, and 78s against 68s. One run only, see compare.md.
