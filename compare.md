# One agent vs team
Model: google_genai:gemini-3.5-flash-lite

| Task | Setup | Result | Seconds | Model calls |
|---|---|---|---|---|
| even number | one agent | PASS | 13.7 | 6 |
| even number | team | PASS | 17.8 | 10 |
| empty list | one agent | PASS | 12.1 | 6 |
| empty list | team | PASS | 18.3 | 10 |
| two files | one agent | PASS | 22.6 | 11 |
| two files | team | PASS | 22.8 | 15 |
| shared default | one agent | PASS | 19.9 | 7 |
| shared default | team | PASS | 19.1 | 10 |

one agent: 4/4 passed, 68s, 30 model calls

team: 4/4 passed, 78s, 45 model calls
