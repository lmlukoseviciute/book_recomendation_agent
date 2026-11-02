# Evaluation report

No experiments have been executed in this checkout yet.

Run, after PostgreSQL is loaded and `OPENAI_API_KEY` / LangSmith keys are set:

```bash
book-agent experiment --prompt baseline --split dev
book-agent experiment --prompt improved --split dev
book-agent experiment --prompt baseline --split heldout
book-agent experiment --prompt improved --split heldout
book-agent export
```

Report separately:

- Task success rate and constraint compliance
- Retrieval and explanation scores
- Median and p95 response latency
- Tool calls, errors, and repair frequency
- Token usage and estimated agent cost where available (otherwise unavailable)
- LLM-judge cost separately from the shopping agent
