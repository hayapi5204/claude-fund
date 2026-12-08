#!/bin/bash
# .claude/hooks/guard.sh: exit 2 blocks the call (Listing 7, original form; needs jq)
f=$(jq -r '.tool_input.file_path // empty')
case "$f" in *risk/*|*.env*)
  echo "blocked: $f is operator-only" >&2; exit 2 ;;
esac
