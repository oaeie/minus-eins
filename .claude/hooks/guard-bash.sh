#!/bin/sh
# PreToolUse hook for Bash: stops what stays with the human, including known workarounds.
#
# Denied:
# - merging pull requests (gh, alias, REST, GraphQL)
# - skipping or rerouting the git hooks (--no-verify, commit -n, core.hooksPath)
# - every kind of force push, which rewrites the shared history
# - changing GitHub through the API: anything but reading
# Asked first: gh commands outside the everyday list below.
#
# Complements the deny rules in settings.json, which only match one exact spelling each.
# Fails closed: a check that cannot read the command must not let it through.
# Messages to the user stay German; they hold no quotes, so printf builds valid JSON.

answer() {
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"%s","permissionDecisionReason":"%s"}}\n' "$1" "$2"
  exit 0
}
deny() { answer deny "Gesperrt ($1): $2"; }

command -v jq >/dev/null 2>&1 ||
  deny "jq fehlt" "Ohne jq lässt sich der Befehl nicht prüfen. Installieren mit: brew install jq"
command=$(jq -r '.tool_input.command // empty') ||
  deny "Eingabe unlesbar" "Der Befehl lässt sich nicht prüfen."

# Normalise line breaks, tabs and repeated spaces
norm=$(printf '%s' "$command" | tr '\n\t' '  ' | tr -s ' ')
# -e: a pattern like --no-verify must not be read as an option of grep.
has() { printf '%s' "$norm" | grep -Eq -e "$1"; }
has_i() { printf '%s' "$norm" | grep -Eqi -e "$1"; }

MERGE="Pull Requests mergt nur der Mensch, nie Claude."
HOOKS="Die Prüfungen vor dem Commit laufen immer. Meldet gitleaks etwas: Ursache entfernen."
FORCE="Die gemeinsame Historie wird nicht überschrieben."
API="Einstellungen auf GitHub ändert nur der Mensch. Lesen ist erlaubt."

# A gh call, also through a variable ($G) or a full path (/opt/homebrew/bin/gh).
GH='(^|[^a-z0-9_-])(gh|\$\{?[A-Za-z_]+\}?)( +(-R|--repo)[ =][^ ]+)?'

# 1. Merging. "pr merge" anywhere, not only after "gh".
has '(^|[^a-z])pr( +(-R|--repo)[ =][^ ]+)? +merge([^a-z]|$)' && deny "gh pr merge" "$MERGE"
has "$GH +alias +import" && deny "Alias-Import, Inhalt nicht prüfbar" "$MERGE"
has "$GH +alias +set" && has_i 'merge' && deny "Alias für einen Merge" "$MERGE"
has 'pulls/[0-9]+/merge' && deny "Merge über die REST-API" "$MERGE"
has_i 'mergePullRequest|enablePullRequestAutoMerge|mergeBranch' && deny "Merge über GraphQL" "$MERGE"
has 'repos/[^ ]+/merges([^a-z]|$)' && deny "Merge über die REST-API" "$MERGE"

# 2. Git hooks. A cluster of short flags with n after commit is --no-verify as well (-an, -nm).
has '--no-verify' && deny "--no-verify" "$HOOKS"
has '(^|[^a-z])commit( [^;&|]*)? -[a-zA-Z]*n[a-zA-Z]*( |$)' && deny "commit -n" "$HOOKS"
has_i 'core\.hookspath' && deny "core.hooksPath" "$HOOKS"

# 3. Force push: --force, --force-with-lease, a cluster with f (-uf), a +refspec, --mirror.
has '(^|[^a-z])push( [^;&|]*)?( --force| -[a-zA-Z]*f[a-zA-Z]*( |$)| \+[^ ]| --mirror)' &&
  deny "Force-Push" "$FORCE"

# 4. GitHub API: only reads. Fields switch gh to POST unless GET is named explicitly.
if has "$GH +api( |$)"; then
  has "$GH +api +graphql" && deny "GraphQL" "$API"
  if has ' (-X|--method)[ =]?[A-Za-z]+'; then
    has ' (-X|--method)[ =]?(GET|get)( |$)' || deny "gh api mit Schreibmethode" "$API"
  elif has ' (-f|-F|--field|--raw-field|--input)( |=)'; then
    deny "gh api mit Feldern, also POST" "$API"
  fi
fi

# 5. Everyday gh commands pass; any other gh command asks first.
EVERYDAY='^(pr (create|view|checks|list|diff|edit|status|comment)|run (list|view|watch|download)|repo view|api|auth status|event listen|alias list|workflow (list|view)|issue (list|view)|release (list|view)|search)( |$)'
printf '%s' "$norm" | grep -oE "$GH +[a-z-]+( +[a-z-]+)?" | sed -E 's/^[^a-z]*[^ ]*( +(-R|--repo)[ =][^ ]+)? +//' |
  while read -r call; do
    printf '%s\n' "$call" | grep -Eq -e "$EVERYDAY" || {
      echo ask
      break
    }
  done | grep -q ask &&
  answer ask "Dieser gh-Befehl gehört nicht zu den alltäglichen. Bitte bestätigen."

exit 0
