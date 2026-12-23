"""The hook that stops Claude Code from merging pull requests, including known workarounds."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).parent.parent / ".claude" / "hooks" / "block-merge.sh"

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="jq fehlt")

BLOCKED = [
    "gh pr merge 9",
    "G=gh; $G pr merge 9 --squash",
    "/opt/homebrew/bin/gh pr merge 9",
    "gh -R owner/repo pr merge 9",
    "gh pr --repo owner/repo merge 9",
    "gh pr merge 9 --auto",
    "gh alias set m 'pr merge'",
    "gh alias set m 'api -X PUT repos/o/r/pulls/9/MERGE'",
    "gh alias import aliases.yml",
    "gh api -X PUT repos/o/r/pulls/9/merge",
    "gh api repos/o/r/merges -f base=main",
    "gh api graphql -f query='mutation{enablePullRequestAutoMerge}'",
    "gh pr checks 9 &&\n  gh  pr\tmerge 9",
]

ALLOWED = [
    "gh pr create --title x",
    "gh pr checks 9",
    "gh pr view 9 --json mergeable,mergeStateStatus",
    "git merge main",
    "gh alias list",
    "git commit -m 'Merge-Konflikt gelöst'",
    "gh api repos/o/r --jq .allow_merge_commit",
]


def decision(command: str) -> str:
    result = subprocess.run(
        ["sh", str(HOOK)],
        input=json.dumps({"tool_input": {"command": command}}),
        capture_output=True,
        text=True,
        check=True,
    )
    if not result.stdout.strip():
        return "allow"
    return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"]


@pytest.mark.parametrize("command", BLOCKED)
def test_merge_attempts_are_blocked(command):
    assert decision(command) == "deny"


@pytest.mark.parametrize("command", ALLOWED)
def test_everyday_commands_pass(command):
    assert decision(command) == "allow"
