"""Step 4: a team of agents built with LangGraph.

planner -> coder -> tester -> reviewer
              ^--------|---------|   (sent back if something is wrong)

Usage:  python team.py sample
"""
import subprocess
import sys
from typing import TypedDict

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langgraph.graph import END, START, StateGraph

import devmate

MAX_ROUNDS = 3  # stops the team from looping forever


class State(TypedDict, total=False):
    task: str
    plan: str
    feedback: str
    rounds: int
    passed: bool
    approved: bool


def build_team(model):
    coder_agent = create_agent(
        model, tools=[devmate.list_files, devmate.read_file, devmate.write_file],
        system_prompt="You are the coder. Read the files, then make the smallest change "
                      "that completes the plan. Do not change tests unless the task asks.")
    reviewer_agent = create_agent(
        model, tools=[devmate.list_files, devmate.read_file],
        system_prompt="You are the reviewer. Read the changed files and compare them with "
                      "the task. Reply APPROVED if the task is fully done. Otherwise reply "
                      "CHANGES: and say what is wrong. Ignore style preferences.")

    def planner(state):
        print("\n[planner] making a plan...")
        reply = model.invoke("Write a short plan (at most 4 steps) for this coding task. "
                             f"Do not write code.\n\nTask: {state['task']}")
        print(reply.text)
        return {"plan": reply.text}

    def coder(state):
        print("\n[coder] working...")
        message = f"Task: {state['task']}\n\nPlan: {state['plan']}"
        if state.get("feedback"):
            message += f"\n\nFix this problem from the last round:\n{state['feedback']}"
        coder_agent.invoke({"messages": [("user", message)]}, {"recursion_limit": 25})
        return {"rounds": state.get("rounds", 0) + 1}

    def tester(state):
        # Plain Python, not a model: a test result should not be a guess.
        print("\n[tester] running tests...")
        if not devmate.approved("run the tests"):
            return {"passed": False, "feedback": "The user refused to run the tests."}
        try:
            run = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=devmate.ROOT,
                                 capture_output=True, text=True, timeout=60)
            passed, output = run.returncode == 0, run.stdout + run.stderr
        except subprocess.TimeoutExpired:
            passed, output = False, "Tests took longer than 60 seconds."
        print("passed" if passed else "failed")
        return {"passed": passed, "feedback": "" if passed else output[-3000:]}

    def reviewer(state):
        print("\n[reviewer] checking...")
        result = reviewer_agent.invoke(
            {"messages": [("user", f"Task: {state['task']}\nThe tests pass.")]},
            {"recursion_limit": 25})
        verdict = result["messages"][-1].text.strip()
        print(verdict)
        approved = verdict.upper().lstrip("*# ").startswith("APPROVED")
        return {"approved": approved, "feedback": "" if approved else verdict}

    def retry_or_stop(state):
        return "coder" if state["rounds"] < MAX_ROUNDS else END

    graph = StateGraph(State)
    for node in (planner, coder, tester, reviewer):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "coder")
    graph.add_edge("coder", "tester")
    graph.add_conditional_edges(
        "tester", lambda s: "reviewer" if s["passed"] else retry_or_stop(s),
        ["reviewer", "coder", END])
    graph.add_conditional_edges(
        "reviewer", lambda s: END if s["approved"] else retry_or_stop(s), ["coder", END])
    return graph.compile()


def main():
    team = build_team(init_chat_model(devmate.MODEL))
    print(f"DevMate team is working in {devmate.ROOT}. Type 'exit' to stop.")
    while True:
        task = input("\nTask: ").strip()
        if task.lower() == "exit":
            break
        if not task:
            continue
        try:
            state = team.invoke({"task": task})
            done = state.get("passed") and state.get("approved")
            print("\nDone: tests pass and the reviewer approved." if done else
                  "\nNot finished. Please check the files yourself.")
        except Exception as error:
            print(f"\nSomething went wrong: {error}")


if __name__ == "__main__":
    main()
