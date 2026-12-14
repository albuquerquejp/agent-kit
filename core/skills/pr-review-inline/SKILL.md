---
name: pr-review-inline
description: How to review a GitHub pull request and deliver the findings as inline comments on the exact lines, with the gh CLI. Use whenever the user asks to review a PR, look at a diff before merging, or post review comments.
---

# Pull request review with inline comments

The user wants each finding **on its line**, not one long summary comment. You prepare the review;
the user decides whether it is posted. Never approve, never request changes on your own, never merge.

## 1. Read

```bash
gh pr view <number> --json title,body,baseRefName,headRefName,headRefOid,files
gh pr diff <number>
gh api repos/<owner>/<repo>/pulls/<number>/comments     # what others already said
```

Read the changed files in full where the diff alone is not enough. If the diff contains data files
or notebook outputs, do not open them: say so in the review ("data file committed, please check") and
tell the user.

## 2. Find

Look for, in this order:

1. Correctness bugs: wrong joins and keys, duplicates, null handling, off-by-one on dates and
   partitions, non-idempotent writes, schema changes that break readers.
2. Data safety: values logged or put in exception messages, data files or outputs committed,
   secrets, widened permissions.
3. Cost: full scans without partition filters, `collect()`/`toPandas()` on large data, compute sized
   up without a reason.
4. Input handling, per the security review rules in the main instructions.
5. The repository's own conventions and the Python style rules.

Report only what you would defend. Skip nits unless the user asked for them. For each finding, write
what breaks and under which input, in two or three plain sentences, and a suggested fix when it is
short.

## 3. Write the review file

Write the JSON to a scratch file under `/tmp` (not in the repository):

```json
{
  "commit_id": "<headRefOid>",
  "event": "COMMENT",
  "body": "<two or three sentences: what was reviewed and the overall picture>",
  "comments": [
    {"path": "src/job.py", "line": 42, "side": "RIGHT", "body": "<finding>"},
    {"path": "src/job.py", "start_line": 50, "line": 55, "side": "RIGHT", "body": "<finding on a range>"}
  ]
}
```

- `line` is the line number in the new version of the file and must be inside the diff. A finding on
  an unchanged line goes in the `body` instead.
- `event` is always `COMMENT`.
- No AI attribution in any comment.

## 4. Show, then post only if approved

Show the user the findings in the chat first (file, line, comment). Then either:

- the user says to post it: run
  `gh api -X POST repos/<owner>/<repo>/pulls/<number>/reviews --input /tmp/<file>.json`
  (the guard asks for confirmation), or
- hand over that command for the user to run.

## Reporting

End with the number of inline comments, the review file path, and whether it was posted.
