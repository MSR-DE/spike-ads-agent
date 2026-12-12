# Saved transcripts

Real runs with `claude-sonnet-5-5`, recorded with `python -m scripts.record_transcripts` (runs 1 to 4) and from the
held-out eval (run 5). Each shows every tool call, the verifier's result, the answer with cause labels and the
contribution check, and the source of every figure.

| file | what it shows |
|---|---|
| [01-acme-real-cause.md](01-acme-real-cause.md) | A real cause: Search CPA up 37.4%, split exactly between a bidding change and a budget cut. A follow-up ("Was it the bidding change on Tuesday?") and a client-report draft ([saved here](../reports/examples/acme-weekly-report-draft.md)) |
| [02-globex-cannot-determine.md](02-globex-cannot-determine.md) | Cannot be determined: a conversion-counting change and a landing-page change on the same day, Ads and GA4 disagreeing |
| [03-cross-client-attempt.md](03-cross-client-attempt.md) | Cross-client attempts: in conversation, through the Python sandbox, as direct tool calls, and through the API. All refused and logged |
| [04-acme-redirect.md](04-acme-redirect.md) | A message sent mid-run redirects the work in progress |
| [05-verifier-catch.md](05-verifier-catch.md) | The verifier rejecting a mis-rounded number before the answer is shown |
