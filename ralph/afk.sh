#!/usr/bin/env bash
set -euo pipefail

if [ -z "${1:-}" ]; then
  echo "Usage: $0 <iterations>"
  exit 1
fi

for ((i=1; i<=$1; i++)); do
  tmpfile=$(mktemp)
  echo "Ralph iteration $i/$1"

  commits=$(git log -n 5 --format="%H%n%ad%n%B---" --date=short 2>/dev/null || echo "No commits found")
  issues="$(
    found=0
    for issue in docs/issues/*.md; do
      if [ -f "$issue" ]; then
        found=1
        printf '\n--- %s ---\n' "$issue"
        cat "$issue"
        printf '\n'
      fi
    done
    if [ "$found" -eq 0 ]; then
      echo "No issues found"
    fi
  )"
  prompt=$(cat ralph/prompt.md)

  codex -c approval_policy="never" exec \
    --sandbox danger-full-access \
  --model gpt-6.2-sol \
  -c model_reasoning_effort="high" \
  -c service_tier="fast" \
      --output-last-message "$tmpfile" \
    "Previous commits: $commits Issues: $issues $prompt"

  result=$(cat "$tmpfile")
  rm -f "$tmpfile"

  if [[ "$result" == *"<promise>NO MORE TASKS</promise>"* ]]; then
    echo "Ralph complete after $i iterations."
    exit 0
  fi

  echo "Ralph iteration $i complete. Starting next iteration with a fresh Codex process."
done
