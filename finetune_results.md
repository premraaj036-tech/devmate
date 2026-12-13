# Fine-tuning results
Base model: Qwen/Qwen2.5-0.5B-Instruct

| | Correct | Seconds per request |
|---|---|---|
| Before | 21/40 | 0.19 |
| After | 37/40 | 0.14 |

Mistakes after training:
- 'generate a dockerfile': wanted write_file, got 'docker-compose'
- 'from the notes, define a tuple': wanted search_docs, got 'list_files'
- 'which statements were removed': wanted git_diff, got 'search_docs'
