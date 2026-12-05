#!/usr/bin/env bash
set -euo pipefail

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
commits=$(git log -n 5 --format="%H%n%ad%n%B---" --date=short 2>/dev/null || echo "No commits found")
prompt=$(cat ralph/prompt.md)

codex -c approval_policy="never" exec \
  --sandbox danger-full-access \
  --model gpt-6.2-sol \
  -c model_reasoning_effort="high" \
  -c service_tier="fast" \
  "Previous commits: $commits Issues: $issues $prompt"
