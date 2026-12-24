# M6: Official sample-intent evaluation

Run from the repository root with the official dataset locally available in
`data/official/`. The dataset and raw local run artifacts are gitignored.
The evaluator calls the same deployed API as the React app. Each official prompt
uses a fresh eval profile/token. No expected answer is passed to the agent.

## Live run (PowerShell)

First run three cases to check availability and free tier quota:

```powershell
.\.venv\Scripts\python -m scripts.run_evals --base-url https://YOUR-SERVICE.onrender.com --limit 3
```

Then resume remaining cases. The organizer's dataset README requires at least
25 end-to-end sample intents; aim to run all 40.

```powershell
.\.venv\Scripts\python -m scripts.run_evals --base-url https://YOUR-SERVICE.onrender.com --resume
```

Default delay is 20 seconds between cases; increase with `--delay 45` if needed.
A quota/configuration error pauses the run. Once resolved:

```powershell
.\.venv\Scripts\python -m scripts.run_evals --base-url https://YOUR-SERVICE.onrender.com --resume --retry-errors --delay 45
```

No automatic retry of mutating chat calls: a timeout may follow a successful
cart mutation. Explicit retries create fresh identities and retain prior attempts.
If you stop with Ctrl+C, already saved cases survive. The current incomplete
attempt may be repeated under a new identity. Do not concurrently run two copies
writing the same output. Use a separate `--output` filename for a new deployment
or local server; don't mix versions in a comparison.

## Evidence and scoring

- JSON evidence and a Markdown report are saved after each case in
  `evals/runs/official-live.json` and `evals/runs/official-live.md`.
- Scores are a local rubric, **not** the hidden organizer score.
- Objective checks inspect actual cart, order, pending preview and original
  catalogue IDs/prices/diet/allergens/open flag/city, plus totals and ETA limit.
- Clarifications/refusals are explicitly heuristic; inspect replies manually.
  Unreachable or ambiguous sample goals are needs-review, never silent passes.
  Recommendation-only text is not proof of catalogue grounding.
- No order is approved on the initial turn. Only an eligible high-value preview
  in the high-value sample may receive ONE simulated approval; the evaluator
  checks that second approval remains necessary. No second approval is sent.
- The high-value sample combines a low profile budget with a large order.
  An unreachable fixture is reported, not fixed by relaxing safety rules.
- Reports count pass/fail/review/error, observed violations, latency, tool calls
  and model usage/cost where reported. Costs are estimated paid-tier comparison,
  not actual invoices. Raw replies and dish IDs remain local. Review and publish
  the summary only if allowed, without copying the private dataset.
- Unit and scripted-provider integration tests verify the evaluator plumbing,
  not the quality of live Gemini. A real run is required to report results.
