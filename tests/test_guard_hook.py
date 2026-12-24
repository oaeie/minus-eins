"""The hook that keeps merges, hook bypasses, force pushes and GitHub changes with the human."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).parent.parent / ".claude" / "hooks" / "guard-bash.sh"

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
    # git hooks
    "git commit --no-verify -m x",
    "git commit -m x --no-verify",
    "git commit -nm x",
    "git commit -a -n -m x",
    "git push --no-verify",
    "git config core.hooksPath /dev/null",
    "git -c core.hooksPath=/tmp commit -m x",
    "git config --unset core.hooksPath",
    # force push
    "git push --force",
    "git push origin main --force",
    "git push --force-with-lease",
    "git push -uf origin x",
    "git push origin +main",
    "git push --mirror",
    # GitHub API writes
    "gh api -X PATCH repos/o/r -F allow_auto_merge=true",
    "gh api --method=PUT repos/o/r/rulesets/1 --input r.json",
    "gh api repos/o/r/rulesets -f name=x",
    "gh api repos/o/r --input settings.json",
    "gh api -XDELETE repos/o/r/branches/main/protection",
    "gh api graphql -f query='{ viewer { login } }'",
    "G=gh; $G api -X PATCH repos/o/r -F has_wiki=true",
    "/opt/homebrew/bin/gh api -X POST repos/o/r/forks",
]

ASKED = [
    "gh repo edit --enable-auto-merge",
    "gh secret set TOKEN",
    "gh pr close 9",
    "gh pr review 9 --approve",
    "gh ruleset list",
    "gh pr view 9 && gh repo delete o/r --yes",
]

ALLOWED = [
    "gh pr create --title x",
    "gh pr checks 9",
    "gh pr view 9 --json mergeable,mergeStateStatus",
    "git merge main",
    "gh alias list",
    "git commit -m 'Merge-Konflikt gelöst'",
    "gh api repos/o/r --jq .allow_merge_commit",
    "gh api -X GET search/issues -f q=repo:o/r",
    "gh pr edit 9 --body-file body.md",
    "gh pr checks 9 --watch --fail-fast",
    "gh run view 1 --log-failed",
    "gh event listen --resource x",
    "git push",
    "git push -u origin review-umsetzung",
    "git commit -m 'Nachtrag' -m 'nicht verifiziert'",
    "git config --get user.email",
    "uv run pytest tests/test_api.py",
    "npm run lint -- --fix",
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


@pytest.mark.parametrize("command", ASKED)
def test_unusual_gh_commands_ask_first(command):
    assert decision(command) == "ask"


def test_without_jq_everything_is_denied(tmp_path):
    """Fail closed: a check that cannot read the command must not let it through."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ["tr", "grep", "sed"]:  # what the hook needs, except jq
        found = shutil.which(tool)
        assert found
        (bin_dir / tool).symlink_to(found)
    result = subprocess.run(
        ["/bin/sh", str(HOOK)],
        input=json.dumps({"tool_input": {"command": "ls"}}),
        capture_output=True,
        text=True,
        check=True,
        env={"PATH": str(bin_dir)},
    )
    answer = json.loads(result.stdout)["hookSpecificOutput"]
    assert answer["permissionDecision"] == "deny"
    assert "jq" in answer["permissionDecisionReason"]


@pytest.mark.parametrize("command", ALLOWED)
def test_everyday_commands_pass(command):
    assert decision(command) == "allow"
