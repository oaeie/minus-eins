#!/bin/sh
# PreToolUse hook for Bash: blocks every attempt to merge a pull request.
# Merging is done by hand only. Complements the deny rule "Bash(gh pr merge *)" in settings.json,
# which only matches that exact spelling. The message to the user stays German.

command=$(jq -r '.tool_input.command // empty')
# Normalise line breaks, tabs and repeated spaces
norm=$(printf '%s' "$command" | tr '\n\t' '  ' | tr -s ' ')

reason=""
# "pr merge" anywhere, not only after "gh": also catches $GH, a full path or env prefixes.
if printf '%s' "$norm" | grep -Eq '(^|[^a-z])pr( +(-R|--repo)[ =][^ ]+)? +merge([^a-z]|$)'; then
  reason="gh pr merge"
# An alias would hide the merge in a later, harmless-looking call.
elif printf '%s' "$norm" | grep -Eq '(^|[^a-z])gh +alias +import'; then
  reason="Alias-Import (Inhalt nicht prüfbar)"
elif printf '%s' "$norm" | grep -Eq '(^|[^a-z])gh +alias +set' &&
  printf '%s' "$norm" | grep -Eqi 'merge'; then
  reason="Alias für einen Merge"
elif printf '%s' "$norm" | grep -Eq 'pulls/[0-9]+/merge'; then
  reason="Merge über die REST-API"
elif printf '%s' "$norm" | grep -Eqi 'mergePullRequest|enablePullRequestAutoMerge|mergeBranch'; then
  reason="Merge über GraphQL"
elif printf '%s' "$norm" | grep -Eq 'repos/[^ ]+/merges([^a-z]|$)'; then
  reason="Merge über die REST-API"
fi

[ -z "$reason" ] && exit 0

jq -n --arg r "$reason" '{
  hookSpecificOutput: {
    hookEventName: "PreToolUse",
    permissionDecision: "deny",
    permissionDecisionReason: ("Gesperrt (" + $r + "): Pull Requests mergt nur der Mensch, nie Claude.")
  }
}'
