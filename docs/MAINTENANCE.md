# Reviewed update contract

The collector emits page IDs, HTTPS URLs, normalized text and hashes, plus independent fetch outcomes. Fetching alone cannot prove dates. A reviewed candidate contains:

```json
{"baseRevision":0,"series":[{"id":"cvpr","pages":[{"id":"1","url":"https://cvpr.thecvf.com/Conferences/2027/CallForPapers","text":"Actual official source text"}],"editions":[]}]}
```

Edition entries use the schema v2 fields and `proofs: [{"field":"edition|rules|abstract|paper|timezone","source":"1","quote":"literal source excerpt"}]`. Rules and both dates require corresponding evidence; precision cannot exceed the source. `pipeline.apply` uses the shared evidence rules before merging. Its output is a review candidate, not an automatic publication. Keep candidate evidence with the change review, and never invent text to make validation pass.

Classification changes require separately checking the cited directory and page. Do not accept new grades from date collectors. Index refreshes must preserve prior papers after fetch errors. Pages only serves public files; source evidence review artifacts expire after 30 days, so long-term approved evidence belongs in edition sourceProofs and Git history.


## DeepSeek-backed scheduled checks

`update.yml` reads `DEEPSEEK_API_KEY` only from GitHub Actions Secrets. Optional Actions
variables `DEEPSEEK_BASE_URL` and `DEEPSEEK_MODEL` default to the official HTTPS endpoint
and `deepseek-flash`. No model credential is shipped to Pages or stored in artifacts.
The client keeps TLS verification enabled, rejects redirects, caps calls and tokens,
and never prints provider response bodies on errors. No unbounded retries occur. Invalid date extraction receives at most one evidence-only
repair request, charged against the same per-run budget.

Schedules (UTC; Beijing time in parentheses):
- Daily date checks at 02:17 (10:17).
- Extra checks for conferences within seven days of a deadline at 08:17, 14:17, 20:17
  (16:17, 22:17, 04:17). Combined with the daily check this is every six hours.
- Official new-edition link discovery and accepted-index change checks every Sunday
  at 03:37 (11:37). Only allowlisted official links are suggested; new domains require review.
- Acceptance statistics checked on the first day of each month at 04:47 (12:47),
  with theme-index checks included. Newly announced statistics can also be checked
  manually using the monthly workflow mode for one conference.

Initial publication policy: source- and schema-validated facts identical to previously
verified dates can refresh their audit timestamps. New editions, changed dates, changed
submission rules, acceptance counts and research themes are review candidates, retained
as Actions artifacts for 30 days. Review artifacts must be inspected and approved changes
committed before they become public facts. No CCF/TH classifications are model-writable.
Do not describe automatic checks as human verification. Original curator notes and last
manual-check date remain available. Fetch/model failures retain published facts.

`data/automation-status.json` exposes selected-run coverage, actual model usage and the
Actions run URL. `lastAttemptAt` is not the last successful check. Catalogue revision
changes only when a proven edition is reconfirmed. Monthly/weekly candidates are not
claimed as published updates. PDFs and unsupported indexes remain for manual review.

The extractor sees bounded page text and must provide literal quotations. This is a
conservative validation gate, not proof that a model cannot misinterpret a webpage.
Cached successful extractions are reused for unchanged pages; failed extraction is retried
on later runs. Monthly work deferred by the budget is retained in the cache and resumed
by subsequent daily checks, without marking it complete. Date runs (daily/near/weekly) allow 64 calls and a conservative 3,000,000-token reservation;
monthly statistics runs allow 96 calls / 4,000,000 reserved tokens; two-conference trial
rounds allow 4 calls / 240,000 reserved tokens;
the connectivity probe has its own 2,000-token cap. These execution limits are also subject to a rolling currency guard. Search/tool charges are not enabled by this implementation.

### Five-minute trial

A push changing `config/automation-trial.json` starts a trial only before its expiry.
Its default mode checks CoRL and CVPR twice, waiting 300 seconds after the first check. Round two forces
fresh inference; it cannot masquerade as a cached model call. A config mode of `check` runs a single CoRL/CVPR post-fix check. There is no permanent
five-minute cron. A manual `trial` run has the same two-round bound. Normal schedules
continue thereafter. Missing/invalid credentials fail the connectivity step before
published data is modified. Trial evidence is saved as round-1.json / round-2.json.

Actions commits use `GITHUB_TOKEN`, whose pushes do not start another push workflow.
Therefore this workflow explicitly builds/deploys the committed revision in a dependent
publish job. Normal human code pushes still use pages.yml. Both share the Pages deployment
concurrency group; failed pushes never deploy uncommitted candidate data.


### Actual usage and the next full-query cost

`data/automation-costs.json` records each run's actual API-reported input, output and
cache-hit tokens, plus the separately recorded connectivity probe. `nextFullQuery`
retains the next daily run requesting all catalogue conferences, with scope and incomplete
checks; a partial/budget-limited attempt must not be described as a complete successful
verification. Individual five-minute trial rounds remain separately identifiable.
Estimates use the DeepSeek official CNY price table checked on 2026-12-05, reporting a
peak/off-peak range. Missing cache breakdown widens the range; missing usage is flagged.
This is not an account invoice or balance read. The model name/provider and pricing date
are stored so a model switch or future price change cannot silently reuse a false price.
Update the versioned price table after checking official prices. Failed requests without
usage are excluded and make the estimate incomplete. No automatic exchange-rate guesses.


### Explicit full scan

A short-lived config mode `full` runs one fresh daily-scope scan of every registered
conference, bypassing extraction cache. It has a separate 64-call / 3,000,000 reserved
UTF-8-byte-token budget, allowing one extraction and at most one repair per conference.
Regular date-check budgets now use the same full-coverage ceiling, while reusing valid
unchanged-source extraction caches. Monthly research budgets now allow 96 calls and resume
on later daily runs after dates have been processed. This test covers submission dates/rules;
monthly statistics work is not mixed into its measured cost. Coverage reports separate
attempted conferences, reconfirmed facts, review candidates, source/extraction failures
and budget deferrals. Finishing a job never means every date was verified.


## iPPLab deployment

The active scheduler is `.github/workflows/update.yml`; `.github/workflows/sources.yml`
is a manual-only collector. Scheduled checks can be paused by setting the Actions variable
`AUTO_UPDATE_ENABLED=false`. Manual checks remain available. One-time push trials are
explicitly disabled in `config/automation-trial.json`; normal schedules do not consult that
switch. Actions cron is UTC, runs on the default branch, and can be delayed by GitHub.

Repository: `https://github.com/iPPLab/embodied-ai-conferences` (transferred on 2026-12-05).
Pages: `https://ipplab.github.io/embodied-ai-conferences/`.
The footer Star link targets this canonical repository, including local previews and custom domains.
Developer profile links remain personal profile links. Historical Actions run links use the new
repository path while retaining original run IDs and recorded usage.

Deployment checks after transfer:
1. Confirm the GitHub App has access and Actions remains enabled under iPPLab.
2. Keep Pages Source set to GitHub Actions; verify the publication workflow succeeds.
3. Keep `DEEPSEEK_API_KEY` in repository Actions Secrets; organization policies can affect jobs.
4. Verify bilingual pages, mobile layout and JSON endpoints on the new Pages URL.
5. Old Git repository links redirect, but old Pages URLs do not. PaperPilot account settings
   are not changed by this repository; update a configured feed separately when authorized.

JSON feeds remain public and compatible, but are not linked in the visitor-facing UI.

Current quality boundary: the first full scan attempted 24/24 conferences; four dates
were reconfirmed, three results require review, and 17 did not pass evidence validation.
Automated extraction must not be advertised as fully verified. Public dates remain
source-backed curator data with conservative automatic reconfirmation, plus review artifacts.

## Missed-run recovery

The workflow wakes at minutes 17 and 47 of every hour. These are lightweight heartbeats;
the original UTC due times above remain the task schedule. At each heartbeat, the latest
due daily, weekly, monthly and near-deadline periods are checked against
`data/scheduler-status.json`. One task is claimed per run (daily, weekly, monthly, near,
in that order). Missed older periods collapse into the latest period rather than replaying
every missed invocation. A completed daily check covers earlier near-deadline work.

The claim is committed before API calls, and all update runs share one concurrency group
and check out current main. Completed periods are not repeated. Interrupted executions
or infrastructure/budget failures are retried after one hour, at most twice per period.
Evidence failures and pending editorial review are not treated as missed scheduling;
an attempted scan does not mean every result was verified. Successful extraction caches
and the existing per-mode model budgets remain in effect. An idle heartbeat makes no API
request. Claim and completion records include the run URL; the website highlights overdue
tasks and stale heartbeats. A failed execution still publishes its scheduling status.

Both the initial claim and the verified results use the same Git push retry policy.
For temporary connection failures and retryable HTTP errors, the runner retries the
same commit after 15, 30, and 60 seconds. It does not repeat the model calls.
Authentication failures, branch conflicts, and unrecognized errors stop immediately.
After the last failed attempt, the step fails. The workflow never force-pushes.

Use the workflow's manual `catchup` mode to drain the next due task. Normal manual daily
or selected-conference runs remain available and do not settle scheduled receipts.
`AUTO_UPDATE_ENABLED=false` pauses scheduled heartbeats. One-time push trials remain
disabled except during an explicitly requested test.

This recovers missed jobs when GitHub delivers a later heartbeat. It does not create an
independent clock: if GitHub stops delivering all events, an external scheduler or manual
workflow dispatch is required. No independent external scheduler is configured.

Recovery safeguards: extraction caches are saved explicitly even when a bounded check
ends incomplete. If the Actions cache is unavailable, daily checks recover the monthly
backlog from the committed automation status. Monthly coverage counts research work
separately from verified submission dates. Pages deployment retries once after a failure;
a second failure remains visible in Actions.

### Spending target

The target is CNY 0.40/day averaged over a rolling seven-day window (CNY 2.80),
with CNY 0.80 per invocation. Before each model request, the client reserves a
conservative uncached-input and maximum-output cost using official peak prices;
reported usage releases the unused reservation. Failed calls without usage keep
that reservation. Probes are included in the ledger. Low remaining allowance
pauses scheduled claims without consuming their retry attempts. Dates retain
priority over monthly backlog; pending work resumes on subsequent eligible runs.
The ledger retains 500 runs. This is an estimate for this repository, not an
account billing cap: external key use, price changes, or runner termination before
recording usage are outside its accounting. Unknown provider/model prices block
automatic spending. No new paid run is triggered by changing these limits.
