"""Print a per-task table (score, seconds, tokens, verdict) for eval runs.

Usage: python3 tools/summarize_run.py DIR
DIR is any folder that contains one or more results.json files.
"""
import glob
import json
import os
import sys


def verdict_for(run_dir: str, task_id: str) -> str:
  """Returns the first verdict found in a metrics.json of the task, or '-'."""
  pattern = os.path.join(run_dir, "**", f"{task_id}__*", "**", "metrics.json")
  for path in glob.glob(pattern, recursive=True):
    try:
      with open(path, encoding="utf-8") as f:
        text = f.read()
    except OSError:
      continue
    marker = '"verdict": "'
    if marker in text:
      return text.split(marker, 1)[1].split('"', 1)[0]
  return "-"


def main() -> None:
  root = sys.argv[1] if len(sys.argv) > 1 else "."
  files = sorted(glob.glob(os.path.join(root, "**", "results.json"), recursive=True))
  if not files:
    sys.exit("no results.json found under " + root)
  for path in files:
    run_dir = os.path.dirname(path)
    with open(path, encoding="utf-8") as f:
      data = json.load(f)
    print("==", os.path.relpath(run_dir, root))
    print("%-34s %6s %7s %10s %9s  %s" % (
        "task", "score", "sec", "tok_in", "tok_out", "verdict"))
    total = 0.0
    tasks = data.get("tasks", [])
    for t in tasks:
      tok = t.get("tokens") or {}
      score = t.get("score") or 0.0
      total += score
      print("%-34s %6.3f %7s %10s %9s  %s" % (
          t.get("id", "?"), score, t.get("seconds", "-"),
          tok.get("input", "-"), tok.get("output", "-"),
          verdict_for(run_dir, t.get("id", ""))))
    if tasks:
      print("mean score: %.3f over %d task(s)" % (total / len(tasks), len(tasks)))


if __name__ == "__main__":
  main()
