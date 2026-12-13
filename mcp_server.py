"""Step 5: an MCP server. Any MCP client can use these read-only tools.

Usage:  python mcp_server.py path/to/a/git/project
"""
import contextlib
import subprocess
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from rag import search_docs

REPO = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
server = FastMCP("devmate")


def git(*args: str) -> str:
    try:
        run = subprocess.run(["git", "--no-pager", *args], cwd=REPO, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"Error: {error}"
    return (run.stdout + run.stderr)[-8000:] or "Nothing to show."


@server.tool()
def git_status() -> str:
    """Show which files have changed and are not committed yet."""
    return git("status", "--short", "--branch")


@server.tool()
def git_log() -> str:
    """Show the last 10 commits."""
    return git("log", "--oneline", "-10")


@server.tool()
def git_diff() -> str:
    """Show the exact lines changed since the last commit."""
    return git("diff", "HEAD", "--no-ext-diff")


@server.tool()
def search_documents(query: str) -> str:
    """Search the user's PDF documents. Returns passages with file and page number."""
    # MCP talks through stdout, so progress messages must go somewhere else.
    with contextlib.redirect_stdout(sys.stderr):
        return search_docs.invoke({"query": query})


if __name__ == "__main__":
    server.run()  # talks over stdin and stdout
