# Tool router comparison

| | Fine-tuned Qwen 0.5B | gemini-3.5-flash-lite (not trained) |
|---|---|---|
| Correct | 37/40 | 35/40 |
| Seconds per request | 0.16 (cuda) | 0.59 (over the internet) |
| Tokens per request (in / out) | runs on own hardware | 105 / 3 |

Speeds are not like for like: one model runs locally, the other is a web service.

## Fine-tuned model mistakes
- 'generate a dockerfile': wanted write_file, got 'docker-compose'
- 'from the notes, define a tuple': wanted search_docs, got 'list_files'
- 'which statements were removed': wanted git_diff, got 'search_docs'

## Gemini mistakes
- "what's in the license file": wanted read_file, got 'list_files'
- 'correct the typo in the readme': wanted write_file, got 'list_files'
- 'generate a dockerfile': wanted write_file, got 'list_files'
- 'append a logging line to app.py': wanted write_file, got 'list_files'
- 'the add function is wrong, repair it': wanted write_file, got 'list_files'
