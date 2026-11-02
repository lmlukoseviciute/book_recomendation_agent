# Evaluation dataset card (`questions_v1`)

The catalogue contains books. This dataset contains questions and expected behaviour. The agent never receives the `outputs` answer key.

| Case type | Count | What we check |
|---|---|---|
| `category_budget` | 8 | Correct filters, including *under* (`lt`) versus *up to* (`lte`) |
| `details_comparison` | 5 | Stored prices, stock, and basket totals |
| `description_retrieval` | 5 | Recommendations supported by retrieved descriptions |
| `no_matches` | 4 | Honest `no_match` when nothing qualifies |
| `ambiguous` | 4 | Clarification instead of guessing budget/genre |
| `missing_information` | 4 | No invented delivery dates, authors, ISBNs, or courier facts |
| **Total** | **30** | 20 `dev`, 10 `heldout` |

Allowed UPCs are computed from the frozen `catalogue_v1` snapshot after scrape. Multiple valid selections are allowed unless a question asks for an exact book.

Regenerate after freezing a snapshot:

```bash
book-agent build-eval
```
