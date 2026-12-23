#!/bin/sh
# PreToolUse hook for Bash: blocks every attempt to merge a pull request.
# Merging is done by hand only. Complements the deny rule "Bash(gh pr merge *)" in settings.json,
# which only matches that exact spelling. The message to the user stays German.

command=$(jq -r '.tool_input.command // empty')
# Normalise line breaks, tabs and repeated spaces
norm=$(printf '%s' "$command" | tr '\n\t' '  ' | tr -s ' ')

reason=""
if printf '%s' "$norm" | grep -Eq '(^|[^a-z])gh( +(-R|--repo)[ =][^ ]+)? +pr +merge'; then
  reason="gh pr merge"
elif printf '%s' "$norm" | grep -Eq 'pulls/[0-9]+/merge'; then
  reason="Merge über die REST-API"
elif printf '%s' "$norm" | grep -Eqi 'mergePullRequest|enablePullRequestAutoMerge'; then
  reason="Merge über GraphQL"
fi

[ -z "$reason" ] && exit 0

jq -n --arg r "$reason" '{
  hookSpecificOutput: {
    hookEventName: "PreToolUse",
    permissionDecision: "deny",
    permissionDecisionReason: ("Gesperrt (" + $r + "): Pull Requests mergt nur der Mensch, nie Claude.")
  }
}'
