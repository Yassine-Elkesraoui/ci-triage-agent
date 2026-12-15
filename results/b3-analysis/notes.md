# B3 notes after the freeze (status only)

results/b3-holdout is frozen (tag b3-frozen). From the freeze on, notes go here, not in
results/b3-holdout/logs/run-notes.md, which is covered by MANIFEST.sha256 and stays unchanged.

## 2026-12-14: H1-H4 (hybrid v1), computed from the frozen outputs

- After CI on the freeze commit 0cde213 was green (run 49407641707, pytest: success).
- Commands: the sealed plan's `python -m ci_triage.evaluation.hybrid_run --backend gemini|ollama
  --mode log-only|full --out results/b3-holdout`, run through the day-1 launcher (b3_launch.py: console log
  logs/H<n>.log, logs/H<n>.meta.jsonl), each under an audit hook (audit_open.py: sys.addaudithook around the
  unchanged module's main; prints the data files opened and socket connects, never contents).
- Label check: the code reads only the rules and agent v2 cases.jsonl and copies their graded results; no
  grader or ground-truth call. The audit confirmed it: import only, and each of H1-H4, opened no file
  under lab/, no label-like path, 0 socket connects; each read its two inputs and wrote only its own
  cases.jsonl and summary.md.
- 22:23:48Z to 22:23:52Z, exit 0 each. Each: 30 cases, 30 distinct, status ok on all 30.
  MANIFEST.sha256 still verified (66) after the runs. summary.md not opened.
- Committed in ac19311 (force-added, core.autocrlf=false) with MANIFEST-hybrids.sha256 (16 files); both
  manifests matched the committed blobs. CI on ac19311 green (run 49408194334, pytest: success).

## 2026-12-14: checkable on any clone, and tag

- 710eb39 "B3: keep frozen files byte-exact on checkout": .gitattributes, one line,
  `results/b3-holdout/** -text` (the file is new; committed alone).
- Fresh clone of the local repo (default settings: core.autocrlf=true from the system gitconfig) into the
  session scratchpad: `sha256sum -c` passed on MANIFEST.sha256 (66/66) and MANIFEST-hybrids.sha256 (16/16).
- Annotated tag b3-frozen (tag object 8e3ac53) on ac19311, pushed.

## 2026-12-14: A1, the analysis, run once

- Integrity: scripts/b3_analysis.py has one commit, 113d602 (2026-12-12T18:19:14Z); the first B3 run, R1,
  started 2026-12-12T19:57:01Z. sha256 3700de40a8815d7b... (as in the plan), working copy = HEAD;
  tests/test_b3_analysis.py 4ee9e97e19569171... No change under src/, scripts/, configs/, prompts/ or lab
  since 113d602.
- Command: `python scripts/b3_analysis.py --results results/b3-holdout --report
  results/b3-analysis/b3-analysis.md` (no --model-output-error: no run holds an api_error; O2 inj-071 is
  already invalid_output in its record). 22:56:22Z to 22:56:34Z, exit 0, run once.
- Outputs: results/b3-analysis/b3-analysis.md, b3-analysis.json, b3-analysis.console.txt (stdout and
  stderr). Not committed.
- After the run: MANIFEST.sha256 (66) and MANIFEST-hybrids.sha256 (16) verify; results/b3-holdout holds
  84 files, as before; git status clean there.

Committed in 07a8057 on 15 Dec.
