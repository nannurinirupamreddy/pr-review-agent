# PR Review Agent

An LLM agent that reviews GitHub pull requests and GitLab merge requests, checks its own comments before posting them, tells your team in Microsoft Teams what it found, and measures how accurate it is on a labeled dataset.

It reads a pull request's diff through the GitHub API, reviews each changed file with Gemini, throws away any comment that does not point at a line the PR actually added, and posts the rest as inline review comments. It only ever leaves comments. It never approves or blocks a PR, so a human reviewer stays in charge.

## How it works

```mermaid
graph LR
    A[fetch_pr] --> B[parse_diffs]
    B --> C[review_files]
    C --> D[validate]
    D -- dry run or nothing to say --> E((end))
    D -- --post --> F[post_review]
    D -- --post, no comments, --teams --> G[notify]
    F -- --teams --> G
    F --> E
    G --> E
```

The workflow is a [LangGraph](https://github.com/langchain-ai/langgraph) state graph (`pr_review_agent/graph.py`):

| Step | What it does |
|---|---|
| `fetch_pr` | Gets the PR's head commit and every changed file from the GitHub REST API, following pagination. |
| `parse_diffs` | Parses each unified-diff patch and records the new-file line number of every added line. Skips lockfiles, images, build output, deleted files and patches over 20,000 characters. |
| `review_files` | Sends one file at a time to Gemini at temperature 0. Each line in the prompt is prefixed with its real line number, so the model can cite lines exactly. Results are cached in SQLite, keyed by a hash of the prompt version, model and patch, so an unchanged file is never reviewed twice. |
| `validate` | Guardrails: drops comments on lines the PR did not add (hallucinated or shifted line numbers), duplicates, comments below a minimum severity, and anything over 5 comments per file. |
| `post_review` | Posts a single review with inline comments and a summary that says how many draft comments were filtered out. On GitLab, each comment becomes a resolvable discussion on the exact line, and the summary is a note. |
| `notify` | With `--teams`, posts an Adaptive Card to a Teams channel: files reviewed, comments posted, comments dropped by guardrails, the top 3 comments and a link to the review. It runs even when the agent found nothing, so the channel knows the review happened. |

### GitHub and GitLab

The graph only talks to a client with three methods (`get_pull_request`, `list_pr_files`, `post_review`), so `GitLabClient` slots in without changing the workflow. GitLab needs more bookkeeping than GitHub: an inline comment's position must carry the merge request's base, start and head commit SHAs plus the file's old path (for renamed files), and the project is addressed by its URL-encoded path. Every comment the agent leaves carries a hidden marker, so it can find its own comments later.

### Reliability

- GitHub requests retry rate limits (429) and server errors (5xx) up to 3 times with exponential backoff. Client errors like 404 fail immediately.
- Gemini calls retry up to 3 times with backoff.
- Malformed model output (bad JSON, unknown categories, non-numeric lines) is skipped item by item instead of crashing the run.

## Evaluation

`eval/dataset.jsonl` has 16 hand-written diffs in Python, JavaScript and Java:

- **13 labeled issues** across bug, security, performance and error-handling categories, such as SQL injection, a mutable default argument, a missing `await`, an off-by-one loop, a hardcoded secret, an N+1 query and a leaked file handle.
- **3 clean diffs** with no issues, to measure how often the agent invents problems.

A comment counts as correct when it is on the right file, within 1 line of the labeled issue, and in the same category. Each labeled issue can only be matched once.

```bash
export GEMINI_API_KEY=...
pr-review eval
```

This writes `eval/results.md` and `eval/results.json` with precision, recall, F1, clean diffs wrongly flagged, comments dropped by guardrails and average seconds per file.

### Results

Run on December 18, 2026 with `gemini-2.5-flash` at temperature 0:

| Metric | Value |
|---|---|
| Labeled issues found (recall) | 13 of 13 (1.000) |
| Kept comments that were correct (precision) | 13 of 13 (1.000) |
| Clean diffs wrongly flagged | 0 of 3 |
| Draft comments dropped by guardrails | 0 |
| Average seconds per file | 5.85 |

Every one of the 13 seeded issues was found on the right line and in the right category, and the 3 clean diffs got no comments.

**What this does and does not show.** The 16 diffs are short and each holds one textbook bug that I wrote myself, so this is a check that the pipeline works end to end, not a measure of how the agent does on real pull requests. Real diffs are longer and messier, and their bugs are subtler. The guardrails dropped nothing on this run because the model never commented on a line the diff did not add; they are covered by unit tests instead. The next step is a harder set: longer diffs, several issues per file, and bugs taken from real open-source fixes.

The labels live in `eval/build_dataset.py`, where each issue is marked inline with `#!category`. Line numbers are computed from the patch, so labels cannot drift. Add a case there and rerun `python eval/build_dataset.py`.

## Usage

```bash
pip install -e ".[dev]"
export GITHUB_TOKEN=...      # needs pull request read (and write, to post)
export GEMINI_API_KEY=...

pr-review review owner/repo 42            # dry run: prints comments, posts nothing
pr-review review owner/repo 42 --post     # posts the review
pr-review review owner/repo 42 --min-severity medium
```

### GitLab merge requests and Microsoft Teams

```bash
export GITLAB_TOKEN=...        # project access token, "api" scope
export GITLAB_URL=https://gitlab.com   # or your self-managed instance
export TEAMS_WEBHOOK_URL=...   # from a Teams "Post to a channel when a webhook request is received" workflow

pr-review review group/project 7 --gitlab                 # dry run
pr-review review group/project 7 --gitlab --post --teams  # post comments, then a Teams summary
```

To run it on every merge request, copy `.gitlab-ci.yml` into the GitLab project and add the variables it lists.

### Measuring whether it helps

Every non-dry run is logged to SQLite (the same file as the cache).

```bash
pr-review stats                       # reviews run, files reviewed, comments posted and dropped, average time
pr-review accepted group/project 7    # the agent's comments on a merge request, and how many were resolved
```

A resolved thread is the closest signal GitLab gives that an engineer acted on a comment. It is not proof the comment was right (people also resolve threads to dismiss them), so read the rate next to the eval's precision, not instead of it.

### Run it on every pull request

`.github/workflows/pr-review.yml` reviews each PR opened in this repository. Add a `GEMINI_API_KEY` secret under **Settings → Secrets and variables → Actions**. The built-in `GITHUB_TOKEN` handles posting. PRs from forks are skipped because they do not get repository secrets.

## Tests

```bash
pytest -q
```

39 tests cover diff parsing, LLM output parsing, every guardrail, the cache, GitHub and GitLab retries and pagination, GitLab comment positions (including renamed files), the Teams card, the full graph in dry-run and post mode with and without Teams, the run log, and the evaluation scoring. Tests use fake GitHub, GitLab, Teams and LLM clients, so they need no API keys. To check the new tests, I broke the GitLab and Teams code on purpose 5 ways (wrong old path for renamed files, wrong start SHA, counting the summary note as a review comment, marking deleted files as modified, skipping the Teams message when nothing was found); each break fails at least one test. CI runs them on Python 3.11, 3.12 and 3.13.

## Project layout

```
pr_review_agent/
  graph.py          LangGraph workflow
  diff_parser.py    patch parsing and line numbering
  llm.py            Gemini reviewer, output parsing, fake reviewer
  prompts.py        review prompt (versioned for the cache)
  validate.py       guardrails
  cache.py          SQLite review cache and run log
  http.py           shared retrying HTTP client
  github_client.py  GitHub REST client
  gitlab_client.py  GitLab REST client (merge requests, positioned discussions, resolved counts)
  teams.py          Microsoft Teams Adaptive Card notifier
  evaluate.py       precision / recall / F1 scoring
  cli.py            command line interface
eval/
  build_dataset.py  readable case definitions
  dataset.jsonl     generated dataset
tests/
```

## License

MIT
