"""Live web search through Tavily. Needs the TAVILY_API_KEY environment variable."""
import os
from datetime import date

import httpx
from langchain_core.tools import tool


@tool(response_format="content_and_artifact")
def web_search(query: str):
    """Search the live internet. Use it for news and anything recent or changing."""
    try:
        reply = httpx.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"},
            json={"query": query[:400], "max_results": 5},
            timeout=20)
        reply.raise_for_status()
        results = reply.json()["results"]
    except Exception as error:
        return f"Web search failed: {type(error).__name__}", []
    text = "\n\n".join(f"{r['title']}\n{r['url']}\n{r['content'][:1000]}" for r in results)
    sources = [{"title": r["title"], "url": r["url"]} for r in results[:3]]
    return f"Searched on {date.today()}.\n\n{text or 'No results.'}", sources
