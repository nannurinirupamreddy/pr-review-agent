# PR Review Agent

An LLM agent that reviews GitHub pull requests, checks its own comments before posting them, and measures how accurate it is on a labeled dataset.

It reads a pull request's diff through the GitHub API, reviews each changed file with Gemini, throws away any comment that does not point at a line the PR actually added, and posts the rest as inline review comments. It only ever leaves comments. It never approves or blocks a PR, so a human reviewer stays in charge.

## How it works

```mermaid
graph LR
    A[fetch_pr] --> B[parse_diffs]
    B --> C[review_files]
    C --> D[validate]
    D -- dry run or nothing to say --> E((end))
    D -- --post --> F[post_review]
    F --> E
```

The workflow is a [LangGraph](https://github.com/langchain-ai/langgraph) state graph (`pr_review_agent/graph.py`):

| Step | What it does |
|---|---|
| `fetch_pr` | Gets the PR's head commit and every changed file from the GitHub REST API, following pagination. |
| `parse_diffs` | Parses each unified-diff patch and records the new-file line number of every added line. Skips lockfiles, images, build output, deleted files and patches over 20,000 characters. |
| `review_files` | Sends one file at a time to Gemini at temperature 0. Each line in the prompt is prefixed with its real line number, so the model can cite lines exactly. Results are cached in SQLite, keyed by a hash of the prompt version, model and patch, so an unchanged file is never reviewed twice. |
| `validate` | Guardrails: drops comments on lines the PR did not add (hallucinated or shifted line numbers), duplicates, comments below a minimum severity, and anything over 5 comments per file. |
| `post_review` | Posts a single review with inline comments and a summary that says how many draft comments were filtered out. |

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

Run `pr-review eval` and paste the table from `eval/results.md` here.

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

### Run it on every pull request

`.github/workflows/pr-review.yml` reviews each PR opened in this repository. Add a `GEMINI_API_KEY` secret under **Settings → Secrets and variables → Actions**. The built-in `GITHUB_TOKEN` handles posting. PRs from forks are skipped because they do not get repository secrets.

## Tests

```bash
pytest -q
```

25 tests cover diff parsing, LLM output parsing, every guardrail, the cache, GitHub retries and pagination, the full graph in dry-run and post mode, and the evaluation scoring. Tests use fake GitHub and fake LLM clients, so they need no API keys. CI runs them on Python 3.11, 3.12 and 3.13.

## Project layout

```
pr_review_agent/
  graph.py          LangGraph workflow
  diff_parser.py    patch parsing and line numbering
  llm.py            Gemini reviewer, output parsing, fake reviewer
  prompts.py        review prompt (versioned for the cache)
  validate.py       guardrails
  cache.py          SQLite review cache
  github_client.py  GitHub REST client with retries
  evaluate.py       precision / recall / F1 scoring
  cli.py            command line interface
eval/
  build_dataset.py  readable case definitions
  dataset.jsonl     generated dataset
tests/
```

## License

MIT
