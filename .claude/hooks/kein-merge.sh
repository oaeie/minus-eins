#!/bin/sh
# PreToolUse-Hook für Bash: blockiert jeden Versuch, einen Pull Request zu mergen.
# Gemergt wird nur von Hand. Ergänzt die deny-Regel "Bash(gh pr merge *)" in settings.json,
# die nur genau diese Schreibweise erkennt.

befehl=$(jq -r '.tool_input.command // empty')
# Zeilenumbrüche, Tabs und doppelte Leerzeichen vereinheitlichen
norm=$(printf '%s' "$befehl" | tr '\n\t' '  ' | tr -s ' ')

grund=""
if printf '%s' "$norm" | grep -Eq '(^|[^a-z])gh( +(-R|--repo)[ =][^ ]+)? +pr +merge'; then
  grund="gh pr merge"
elif printf '%s' "$norm" | grep -Eq 'pulls/[0-9]+/merge'; then
  grund="Merge über die REST-API"
elif printf '%s' "$norm" | grep -Eqi 'mergePullRequest|enablePullRequestAutoMerge'; then
  grund="Merge über GraphQL"
fi

[ -z "$grund" ] && exit 0

jq -n --arg g "$grund" '{
  hookSpecificOutput: {
    hookEventName: "PreToolUse",
    permissionDecision: "deny",
    permissionDecisionReason: ("Gesperrt (" + $g + "): Pull Requests mergt nur der Mensch, nie Claude.")
  }
}'
