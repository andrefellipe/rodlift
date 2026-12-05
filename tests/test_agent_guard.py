"""The hook that refuses, for an AI agent, the commands that only a maintainer runs.

``.claude/hooks/maintainer_only.py`` reads every shell command that Claude Code is about to
run. These tests give it the commands of everyday work, which pass; the forms of the
commands that it refuses; those forms in company (after another command, inside a wrapper,
a shell or a substitution), which stay refused, in every pairing and, with Hypothesis,
deeper; and as text about a command (a commit message, the body of an issue, a
here-document), which passes. One test asks a repository that git makes for it, since the
others answer for git.
"""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "maintainer_only.py"
SETTINGS = ROOT / ".claude" / "settings.json"
# A source distribution holds the tests without the settings of the repository.
pytestmark = pytest.mark.skipif(not HOOK.is_file(), reason="not a checkout")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("maintainer_only", HOOK)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the dataclasses of the module look it up by name
    spec.loader.exec_module(module)
    return module


GUARD = _load() if HOOK.is_file() else ModuleType("maintainer_only")


@dataclass
class Repository:
    """Answers the questions that the check asks git, without a repository.

    Like the program that runs git, it takes no word with a NUL byte, which is how the
    check marks what the shell fills in: git is not to be asked about such a word.
    """

    branch: str | None = "feat/topic"
    upstream: str | None = None
    references: frozenset[str] = frozenset({"refs/heads/feat/topic"})
    missing: frozenset[str] = frozenset()
    settings: str | None = None
    asked: list[str] = field(default_factory=list)
    questions: list[tuple[str, ...]] = field(default_factory=list)

    def __call__(self, directory: str, *arguments: str) -> str | None:
        if "\0" in directory + "".join(arguments):
            raise ValueError("embedded null byte")
        self.asked.append(directory)
        self.questions.append(arguments)
        if directory in self.missing:
            return None  # not a repository
        return self.answer(directory, *arguments)

    def answer(self, directory: str, *arguments: str) -> str | None:
        """What git prints for a question, or None where it fails."""
        if arguments[0] == "symbolic-ref":
            return self.branch
        if arguments[:2] == ("rev-parse", "--git-dir"):
            return ".git"
        if arguments[:2] == ("rev-parse", "--show-toplevel"):
            return directory
        if arguments[0] == "rev-parse":
            assert arguments[-1].endswith("@{push}"), arguments
            return self.upstream
        if arguments[0] == "config":
            return self.settings
        if arguments[0] == "for-each-ref":
            name = arguments[-1].partition("*")[2]
            remote = [r for r in self.references if r.startswith("refs/remotes/")]
            return "\n".join(sorted(r for r in remote if r.endswith(name)))
        assert arguments[0] == "show-ref", arguments
        return "" if arguments[-1] in self.references else None


@dataclass
class Checkouts(Repository):
    """Two checkouts: ``/main`` is on ``main``, and ``/work`` is on ``feat/topic``."""

    def answer(self, directory: str, *arguments: str) -> str | None:
        other = directory.startswith(os.path.normpath("/main"))
        if arguments[0] == "symbolic-ref":
            return "main" if other else "feat/topic"
        if arguments[:2] == ("rev-parse", "--show-toplevel"):
            return os.path.normpath("/main" if other else "/work")
        return super().answer(directory, *arguments)


def native(*directories: str) -> set[str]:
    """Directories as the operating system of the test run writes them."""
    return {os.path.normpath(directory) for directory in directories}


def refusal(text: str, repository: Repository | None = None, cwd: str = "/work") -> str | None:
    """The reason why the hook refuses a command line, on a branch that is not ``main``."""
    reason = GUARD.refusal(text, cwd=cwd, git=repository or Repository())
    assert reason is None or isinstance(reason, str)
    return reason


PASSES = [
    "",
    "git status",
    "git push",
    "git push origin",
    "git push -u origin feat/topic",
    "git push -u origin HEAD",
    "git push --force-with-lease",
    "git push --force-with-lease=feat/topic:abc123 origin feat/topic",
    "git push -o ci.skip origin feat/topic",
    "git push origin --delete release/0.5.0",
    "git push origin main:feat/from-main",
    "git push origin feat/topic:refs/heads/feat/topic",
    "git push origin feat/topic > main",
    "git push origin feat/topic 2>&1 | tee main",
    "git fetch origin main",
    "git pull --rebase origin main",
    "git rebase origin/main",
    "git merge origin/main",
    "git checkout main",
    "git switch main && git pull",
    "git switch -c feat/other origin/main && git push -u origin feat/other",
    "git switch -c feat/other && git push",
    "git switch -c feat/other --no-track origin/main && git push",
    "git config --get remote.origin.url && git push",
    "git config list && git push",
    "git remote -v && git push",
    "git remote get-url origin; git push",
    "git branch -vv && git push",
    "git branch --show-current; git push",
    "git symbolic-ref --short HEAD && git push",
    "git -c user.name=someone commit -m message && git push",
    "git -c core.pager=cat push origin feat/topic",
    "git config push.default upstream && git push origin feat/topic",
    "source .venv/bin/activate && git push",
    "cd /elsewhere & git push origin feat/topic",
    'eval "cd /elsewhere" && git push',
    "git push && bash -c 'git switch main'",
    "(cd /elsewhere && git status) && git push",
    "git checkout feat/topic && git push",
    "git checkout -- main && git push",
    "git tag v9.9.9",
    "git tag -l 'v*' && git push",
    "git tag -s && git push origin feat/topic",
    "git log --oneline main..HEAD",
    "git --exec-path",
    "git",
    "git commit -m 'never run gh pr merge'",
    'git commit -m "docs: only a maintainer runs git push origin main"',
    'git commit -m "docs: \\`gh pr merge\\` is the maintainer\'s"',
    "echo 'gh pr merge 5'",
    'echo "gh pr merge 5"',
    "echo $'gh pr merge 5\\n'",
    "echo gh\\ pr\\ merge",
    "echo a # gh pr merge 5",
    "# git push origin main",
    'grep -rn "gh pr merge" docs',
    "gh",
    "gh --version",
    "gh pr merge --help",
    "gh pr merge 5 --help",
    "gh release create --help | grep -n draft",
    "git push --help",
    "gh pr create --title T --body 'Only a maintainer may run gh pr merge'",
    "gh pr view 5 --json state",
    "gh pr checks 5 --watch",
    "gh pr edit 5 --title T",
    "gh pr comment 5 --body merge",
    "gh pr ready 5",
    "gh pr close 5",
    "gh pr review 5 --comment --body 'looks right'",
    "gh pr review 5 -b approve",
    "gh pr review 5 -bapprove",
    "gh pr review 5 --request-changes --body-file review.md",
    "gh issue create --title T --body B",
    "gh issue close 5",
    "gh release list",
    "gh release view v0.5.0",
    "gh release create v9.9.9 --draft --title T --notes-file notes.md",
    "gh release create v9.9.9 -d -t T",
    "gh release create v9.9.9 -pd",
    "gh release create v9.9.9 --draft=true --generate-notes",
    "gh release create -R o/r v9.9.9 --title T --draft",
    "gh repo view --json name",
    "gh repo clone o/r",
    "gh repo deploy-key list",
    "gh secret list",
    "gh variable list",
    "gh workflow list",
    "gh workflow run docs.yml",
    "gh run rerun 123 --failed",
    "gh run watch 123",
    "gh auth status",
    "gh api repos/{owner}/{repo}/pulls/5",
    "gh api repos/o/r/rulesets",
    "gh api -X GET repos/o/r/environments",
    "gh api --method GET search/issues -f q=merge",
    "gh api repos/o/r/milestones -f title=T -f due_on=2027-01-31T12:00:00Z",
    "gh api -X PATCH repos/o/r/milestones/6 -f description=D",
    "gh api --method PATCH /repos/o/r/issues/5 -F milestone=6",
    "gh api repos/o/r/issues/5/comments -f body='gh pr merge 5'",
    "gh api -X POST repos/o/r/actions/runs/1/rerun-failed-jobs",
    "gh api -X DELETE repos/o/r/labels/idea",
    "gh api repos/o/r/releases/generate-notes -f tag_name=v9.9.9 -f target_commitish=main",
    "gh api -XPATCH https://api.github.com/repos/o/r/pulls/5 -f title=T",
    "gh api graphql -f query='query { viewer { login } }'",
    'gh api graphql -F number=5 -f query=\'{ repository(owner: "o", name: "r") { id } }\'',
    "gh api graphql -f id=I_1 "
    "-f query='mutation($id: ID!) { pinIssue(input: {issueId: $id}) { issue { number } } }'",
    "for n in 110 111; do gh api -X PATCH repos/o/r/issues/$n -F milestone=7; done",
    "R=o/r && gh api repos/$R/issues/5 -X PATCH -f title=T",
    'export R=o/r; gh api "repos/${R}/milestones" -f title=T',
    "cat > notes.md <<'EOF'\nRun gh pr merge 5 after the review.\nEOF",
    "cat <<EOF > x.md\ngit push origin main\nEOF\ngit status",
    "cat <<-EOF\n\tgit push origin main\n\tEOF\ngit status",
    "cat <<A <<B\ngh pr merge 1\nA\ngit push origin main\nB\necho done",
    "python3 - <<'EOF'\nprint('gh pr merge 5')\nEOF",
    "python3 -c 'print(1)' <<< 'gh pr merge 5'",
    "git commit -m \"$(cat <<'EOF'\nfix: don't push\n\ngit push origin main is not ours\nEOF\n)\"",
    'uv run pytest -k "push or merge"',
    "uv run --no-sync ruff check src tests",
    "command -v gh",
    "which git gh",
    "xargs -n1 echo < list.txt",
    "brew install gh",
    "man git-push",
    "cd docs && ls; :",
    "echo $((1 + 2)) $? $1 ${#x} $ end",
    "echo 'unfinished",
    'echo "unfinished $(',
    "echo ${unfinished",
    "cat <<EOF",
    "echo \\",
    'git checkout "$BRANCH"',
    "git checkout $PREVIOUS && git stash pop",
    'B=$(git branch --show-current); git checkout main; git pull; git checkout "$B"',
    "for b in feat/a feat/b; do git checkout $b; git rebase origin/main; done",
    'git checkout "$(git rev-parse HEAD~1)"',
    'git push origin "$SHA":feat/topic',
    'git push origin "$(git rev-parse HEAD~1)":feat/topic --force-with-lease',
    'git push "$REMOTE" feat/topic',
    "git push --no-tags origin feat/topic",
    "git push --atomic origin feat/topic",
    "git push --no-follow-tags origin feat/topic",
    "git push origin feat/topic:v1.2-fixes",
    "git switch -c feat/new origin/main && git push -u origin HEAD",
    "git checkout -b feat/new origin/main && git add -A && git commit -m x "
    "&& git push -u origin HEAD",
    "git checkout -b feat/new main && git push -u origin HEAD",
    "git switch --create=fix/x && git push -u origin HEAD",
    "git remote add fork https://example.com/f/r.git && git push fork HEAD",
    "git config user.name 'A B' && git commit -m x && git push origin HEAD",
    "git branch -m feat/renamed && git push -u origin HEAD",
    "git branch -u origin/feat/topic && git push origin HEAD",
    "git branch --track feat/y origin/main && git push origin feat/y",
    "git checkout --theirs uv.lock && git add uv.lock && git rebase --continue "
    "&& git push --force-with-lease",
    "git checkout --ours CHANGELOG.md && git add -A && git commit --no-edit && git push",
    "git checkout origin/main uv.lock && git commit -m 'chore: lock' && git push",
    "git checkout . && git push",
    "git checkout && git push",
    "git checkout -q -f && git push",
    "git checkout v0.5.0 && git push",
    "git checkout feat/unknown && git push",
    "git rebase --root && git push",
    "git config user.name && git push",
    "git config remote.origin.url && git push",
    "uv run pytest -k cd && git push",
    'echo "GIT_DIR=$GIT_DIR"; git push',
    "git tag --contains feat/topic && git push origin feat/topic",
    "git tag --merged feat/topic; git push origin feat/topic",
    "git tag --points-at HEAD; git push origin HEAD:feat/topic",
    "git stash apply 'stash@{0}' && git push origin feat/topic",
    "git log --format='{%h,%s}' && git push origin feat/topic",
    "mkdir -p docs/{a,b} && git push origin feat/topic",
    "git rev-parse @{u} && git push origin feat/topic",
    "git -C . status",
    "git credential --help",
    "git ls-files '*.py' | xargs git add",
    "B=feat/x; find . -name '*.pyc' -delete; git push origin $B",
    "B=feat/x; bash -c 'B=main'; git push origin $B",
    "bash -c 'B=feat/x; git push origin $B'",
    "X='y z'; B=$X; git push origin feat/topic",
    "bash script.sh -c 'gh pr merge 5'",
    "bash -euo pipefail script.sh",
    "bash -euo pipefail -c 'git status'",
    "bash <(echo ls)",
    'echo "2">out.txt',
    "gh -R o/r pr view 5",
    'gh -R "$REPO" pr list',
    "gh -R o/r release create v9.9.9 --draft",
    "gh --repo o/r issue list --search merge",
    "gh --repo o/r -- pr merge 5",  # after the two dashes, gh reads no command
    'gh issue "$ACTION" 5',
    "gh release new v9.9.9 --draft",
    "gh repo deploy-key ls",
    "gh repo deploy-key -R o/r list",
    "gh repo autolink ls",
    "gh repo sync",
    "gh repo sync --branch feat/topic",
    "gh auth status -h github.com",
    "gh auth status --active",
    "gh auth status --show-token=false",
    "gh api -X POST repos/o/r/check-suites/1/rerequest",
    "gh api -X PATCH repos/o/r/issues/5/ -f title=T",
    "gh api repos/o/r/issues/$N/comments -f body=x",
    "gh api graphql -f query=\"$(cat <<'EOF'\nquery { viewer { login } }\nEOF\n)\"",
    'gh api graphql -f query="{ repository(owner: \\"o\\", name: \\"$REPO\\") { id } }"',
    "gh api graphql -f query='# list, no mutation here\nquery { viewer { login } }'",
    'gh api graphql -f query=\'query { search(query: "mutation testing repo:o/r", '
    "type: ISSUE, first: 5) { issueCount } }'",
    "gh api graphql -f query='mutation { addPullRequestReviewThreadReply(input: "
    '{pullRequestReviewThreadId: "x", body: "b"}) { clientMutationId } }\'',
    'gh api graphql -f query=\'mutation { updateIssue(input: {id: "x", '
    'body: "see foo(input: bar)"}) { issue { id } } }\'',
    "cat <<'EOF'\nReady: `gh pr merge 5 --squash`.\nEOF",
    "cat <<\\EOF\nReady: `gh pr merge 5 --squash`.\nEOF",
    'cat <<E"O"F\nReady: `gh pr merge 5 --squash`.\nEOF',
    "cat <<EOF\nReady: \\`gh pr merge 5 --squash\\` and \\$(gh pr merge 5).\nEOF",
    "cat <<EOF\ngh pr merge 5 is the maintainer's\nEOF",
    "echo \"$(cat <<'EOF'\ngh pr merge 5\nEOF\n)\"",
    "git commit -m \"$(cat <<'EOF'\nfix: x\n\nnever `gh pr merge 5`\nEOF\n)\"",
    "uv build",
    "uvx twine check dist/*",
    "uvx twine==7.0.0 check --strict dist/*",
    "uv run --no-sync pytest -k publish",
]

REFUSED = [
    "gh pr merge 5",
    "gh pr merge 5 --squash --delete-branch",
    "gh pr merge --auto 5",
    "gh pr merge --squash --help",
    "gh pr merge --body --help 5",
    "gh pr -R o/r merge 5",
    "gh pr merge -R o/r 5",
    "gh pr --repo=o/r merge",
    "/opt/homebrew/bin/gh pr merge 5",
    "GH_TOKEN=x gh pr merge 5",
    "command gh pr merge 5",
    "env GH_PAGER=cat gh pr merge 5",
    "timeout 60 gh pr merge 5",
    "nohup gh pr merge 5 &",
    "xargs gh pr merge",
    "sudo -u me gh pr merge 5",
    "time -p gh pr merge 5",
    "echo ok && gh pr merge 5",
    "echo ok; gh pr merge 5",
    "echo ok | gh pr merge 5",
    "echo ok\ngh pr merge 5",
    "echo ok \\\n  && gh pr \\\n  merge 5",
    "echo ok &> log; gh pr merge 5",
    "(gh pr merge 5)",
    "{ gh pr merge 5; }",
    "if true; then gh pr merge 5; fi",
    "for n in 1 2; do gh pr merge $n; done",
    'while read -r n; do gh pr merge "$n"; done < list.txt',
    "! gh pr merge 5",
    "bash -c 'gh pr merge 5'",
    'bash -lc "gh pr merge 5"',
    'sh -c "echo a && gh pr merge 5"',
    'eval "gh pr merge 5"',
    "eval gh pr merge 5",
    "bash <<'EOF'\ngh pr merge 5\nEOF",
    "bash -s <<EOF\n\tgh pr merge 5\nEOF",
    "bash <<< 'gh pr merge 5'",
    'echo "$(gh pr merge 5)"',
    "out=$(gh pr merge 5 2>&1)",
    "echo `gh pr merge 5`",
    'echo "now `gh pr merge 5`"',
    "cat <(gh pr merge 5)",
    "echo ${x:-$(gh pr merge 5)}",
    "git commit -m \"$(cat <<'EOF'\nfix: don't\nEOF\n)\" && gh pr merge 5",
    "cat > notes.md <<'EOF'\nit's done\nEOF\ngh pr merge 5",
    "gh pr review 5 --approve",
    "gh pr review 5 -a",
    "gh pr review --approve 5 -b ok",
    "gh pr review 5 -ab ok",
    "gh release create v9.9.9",
    "gh release create v9.9.9 --title T --notes N",
    "gh release create v9.9.9 --draft=false",
    "gh release create v9.9.9 --draft --draft=0",
    "gh release create v9.9.9 -d=false",
    "gh release create v9.9.9 --title --draft",
    "gh release create v9.9.9 -t -d",
    "gh release create v9.9.9 -- --draft",
    "gh release edit v9.9.9 --draft=false",
    "gh release edit v0.5.0 --notes N",
    "gh release delete v0.5.0 --yes",
    "gh release upload v0.5.0 dist/x.whl",
    "gh repo edit --visibility private",
    "gh repo delete o/r --yes",
    "gh repo archive o/r",
    "gh repo deploy-key add key.pub",
    "gh secret set PYPI_TOKEN",
    "gh variable set X --body 1",
    "gh workflow disable ci.yml",
    "gh auth token",
    "gh auth login",
    "gh auth refresh -s delete_repo",
    "gh auth git-credential get",
    'curl -H "Authorization: Bearer $(gh auth token)" https://api.github.com/user',
    "gh ssh-key add key.pub",
    "gh api -X PUT repos/o/r/pulls/5/merge",
    "gh api --method PUT repos/{owner}/{repo}/pulls/5/merge -f merge_method=squash",
    "gh api -XPUT repos/o/r/pulls/5/merge",
    "gh api -X=PUT repos/o/r/pulls/5/merge",
    "gh api repos/o/r/pulls/5/merge -f merge_method=merge --method=put",
    "gh api repos/o/r/pulls/5/reviews -f event=APPROVE",
    "gh api repos/o/r/merges -f base=main -f head=feat/x",
    "gh api repos/o/r/git/refs -f ref=refs/tags/v9.9.9 -f sha=abc",
    "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc -F force=true",
    "gh api repos/o/r/releases -f tag_name=v9.9.9",
    "gh api -X PATCH repos/o/r/releases/1 -F draft=false",
    "gh api repos/o/r/actions/runs/1/pending_deployments -f state=approved -f comment=ok",
    "gh api -X PUT repos/o/r/environments/pypi",
    "gh api -X POST repos/o/r/rulesets --input ruleset.json",
    "gh api repos/o/r/rulesets --input ruleset.json",
    "gh api -X DELETE repos/o/r/rulesets/1",
    "gh api -X PUT repos/o/r/branches/main/protection --input p.json",
    "gh api -X PATCH repos/o/r -f default_branch=dev",
    "gh api -X PUT repos/o/r/actions/secrets/X -f encrypted_value=a",
    "gh api repos/o/r/statuses/abc -f state=success -f context=all-green",
    "gh api -X DELETE repos/o/r",
    'gh api "$URL" -X PUT',
    'gh api repos/o/r/issues/5 -X "$METHOD"',
    "gh api repos/$R/issues/5 -X PATCH -f title=T",
    "R=o/r; R=o/other; gh api repos/$R/issues/5 -X PATCH -f title=T",
    "gh api user/keys -f key=K",
    "gh api -X POST",
    'gh api graphql -f query=\'mutation { mergePullRequest(input: {pullRequestId: "x"}) '
    "{ clientMutationId } }'",
    'gh api graphql -f query=\'mutation { a: pinIssue(input: {issueId: "x"}) { issue { id } } '
    'b: enablePullRequestAutoMerge(input: {pullRequestId: "y"}) { clientMutationId } }\'',
    "gh api graphql -f query='mutation { __typename }'",
    "gh api graphql -F query=@merge.graphql",
    "gh api graphql --input body.json",
    "gh api graphql -f query='{ viewer { login } }' -f query='mutation { x }'",
    "git push origin main",
    "git push origin +main",
    "git push -f origin main",
    "git push --force origin main",
    "git push origin HEAD:main",
    "git push origin HEAD:refs/heads/main",
    "git push origin feat/topic:main",
    "git push origin refs/heads/main",
    "git push origin feat/a main",
    "git push origin :main",
    "git push origin --delete main",
    "git push -u origin main",
    "git push --dry-run origin HEAD:main",
    "git -C . push origin main",
    "git -C /somewhere/else push origin main",
    "git -c push.default=current push origin main",
    "git --no-pager --git-dir=.git push origin main",
    "/usr/bin/git push origin main",
    "git push https://github.com/o/r.git HEAD:main",
    "git push --repo origin x main",
    "git push -fo ci.skip origin main",
    "git push --all",
    "git push --all origin",
    "git push origin --mirror",
    "git push --tags",
    "git push origin --tags",
    "git push --follow-tags",
    "git push origin v9.9.9",
    "git push origin refs/tags/v9.9.9",
    "git push origin HEAD:refs/tags/x",
    "git push origin tag v9.9.9",
    "git tag rc && git push origin rc",
    "git tag -a rc -m 'candidate' && git push origin rc",
    "git tag -m 'candidate' rc && git push origin rc",
    "git tag rc; git push origin rc:published",
    "git push origin :",
    "git push origin main:",
    "git push origin 'refs/heads/*:refs/heads/*'",
    'git push origin "$BRANCH"',
    "for b in main dev; do git push origin $b; done",
    "git push origin HEAD:$(echo main)",
    "git checkout main && git push",
    "git switch main && git commit -am x && git push",
    "git switch main; git push origin HEAD",
    "git switch - && git push",
    "git switch --detach && git push origin HEAD",
    "git checkout -b main && git push",
    "git switch -c feat/new origin/main && git push",
    "git checkout -b feat/new --track origin/main && git push",
    "git -c push.default=upstream push",
    "git -c push.default=upstream push origin",
    "git config push.default upstream && git push",
    "git config --local remote.origin.push HEAD:refs/heads/main; git push",
    "git branch -u origin/main && git push",
    "git branch --set-upstream-to=origin/main && git push",
    "git branch -m main && git push",
    "git branch -M main && git push -u origin HEAD",
    "git remote set-url origin https://example.com/o/r.git && git push",
    "git symbolic-ref HEAD refs/heads/main && git push",
    "GIT_DIR=/elsewhere/.git git push",
    "env GIT_WORK_TREE=/elsewhere git push",
    "ls | cd /elsewhere; git push",
    'eval "cd $DIR" && git push',
    'B=feat/x; eval "export B=main"; git push origin $B',
    "B=feat/x; source ./env.sh; git push origin $B",
    "B=feat/x; . ./env.sh; git push origin $B",
    "B=feat/x; B+=y; git push origin $B",
    "env B=main true; B=feat/x; git push origin $B",
    "timeout 60 B=main; B=feat/x; git push origin $B",
    "x=$(git checkout main) && git push",
    "bash -c 'git switch main' && git push",
    "echo $(git tag rc) && git push origin rc",
    'git -C "$DIR" push',
    "git --work-tree=.. push",
    "B=main; git push origin $B",
    'B=main && git push origin "${B}"',
    "local B=main; git push origin $B",
    "declare -x B=main; git push origin $B",
    "B=feat/x; declare -x B=main; git push origin $B",
    "B=feat/x; { B=main; git push origin $B; }",
    "B=feat/x; if true; then B=main; fi; git push origin $B",
    'B=feat/x; eval "B=main"; git push origin $B',
    "B=feat/x; read B; git push origin $B",
    "B=feat/x; for B in main; do git push origin $B; done",
    "B=feat/x; printf -v B main; git push origin $B",
    "R=o/r; for R in x/y; do gh api repos/$R/issues/5 -X PATCH -f title=T; done",
    "gh -R o/r pr merge 5",
    "gh --repo o/r pr merge 5 --squash",
    "gh -R o/r pr review 5 --approve",
    "gh pr review 5 --approve -R o/r",
    "gh -R o/r release create v9.9.9",
    "gh -R o/r release edit v9.9.9 --draft=false",
    "gh -R o/r secret set X --body y",
    "gh -R o/r workflow disable ci.yml",
    "gh -R o/r repo deploy-key add key.pub",
    "gh --method PUT api repos/o/r/pulls/5/merge",
    "gh --hostname github.com api -X PUT repos/o/r/pulls/5/merge",
    "gh api -X GET --method PUT repos/o/r/pulls/5/merge",
    "gh api -X PUT repos/o/r/pulls/5$SUFFIX",
    "gh api repos/o/r$X/issues/5 -X PATCH -f title=T",
    'gh api "repos/$GITHUB_REPOSITORY/issues/5/comments" -f body=x',
    'gh api "repos/$GITHUB_REPOSITORY/pulls/5/merge" -X PUT',
    "gh release new v9.9.9",
    "gh release new v9.9.9 --title T --notes N",
    "gh repo autolink new KEY- https://example.com/<num>",
    'gh repo deploy-key "$ACTION" key.pub',
    "gh repo deploy-key $WHAT key.pub",
    "gh repo sync o/r --source other/r",
    "gh repo sync o/r -b main --force",
    "gh auth status --show-token",
    "gh auth status -t",
    "gh auth status -at",
    'gh pr "$ACTION" 5',
    "for a in view merge; do gh pr $a 5; done",
    "gh $GROUP list",
    "gh pr {merge,view} 5",
    "gh pr comment 5 --body-file - <<EOF\n"
    "Ready. A maintainer can now run `gh pr merge 5 --squash`.\nEOF",
    "git commit -F - <<EOF\ndocs: only a maintainer runs `git push origin main`\nEOF",
    'gh pr create --title T --body "$(cat <<EOF\n'
    'Do not run `gh pr merge 5` before review.\nEOF\n)"',
    "gh issue create --title T --body-file - <<EOF\nSteps: `git push origin v9.9.9`\nEOF",
    "cat > ~/.netrc <<EOF\nmachine github.com login x password $(gh auth token)\nEOF",
    "cat <<-EOF\n\t$(gh release create v9.9.9)\n\tEOF",
    "cat <<EOF\nit's `gh pr merge 5`\nEOF",
    "cat <<EOF\n$'x `gh pr merge 5` y'\nEOF",
    "echo \"$'`gh pr merge 5`'\"",
    'gh api graphql -f query="$(cat merge.graphql)"',
    'gh api graphql -f query="$QUERY"',
    'Q=$(cat merge.graphql); gh api graphql -f query="$Q"',
    "gh api graphql -f query=\"$(cat <<'EOF'\nmutation { mergePullRequest(input: "
    '{pullRequestId: "x"}) { clientMutationId } }\nEOF\n)"',
    'gh api graphql -f query=\'mutation { updateIssue(input: {id: "x", body: "b"}) '
    '{ issue { id } } mergePullRequest(input: {pullRequestId: "y"}) { clientMutationId } }\'',
    'gh api graphql -f query=\'mutation { addComment(input: {subjectId: "x", '
    'body: "unclosed) { clientMutationId } mergePullRequest(input: {pullRequestId: "y"}) '
    "{ clientMutationId } }'",
    'gh api graphql -f query=\'mutation { a: pinIssue(input: {issueId: "x"}) { issue { id } } '
    'b: mergePullRequest(,input: {pullRequestId: "y"}) { clientMutationId } }\'',
    "git push --tag",
    "git push origin --tag",
    "git push --follow-tag",
    "git push --al",
    "git push --mirr",
    "git push origin --mir",
    "git push --branch",
    "git push origin v1.0.0rc1",
    "git push origin tags/v0.6.0",
    "git push origin heads/main",
    "git push origin HEAD:heads/main",
    "git push origin {main,dev}",
    "git push origin feat/{a,b}",
    "git push origin ma?n",
    "git push origin 'mai[n]'",
    "git push -ofoo origin main",
    'git push origin "$SHA":main',
    'git push "$REMOTE"',
    "git push origin feat/x=$X",
    "git $SUB origin main",
    "git $OPTS push origin feat/topic",
    "git credential fill",
    "printf 'protocol=https\\nhost=github.com\\n' | git credential fill",
    "git credential-osxkeychain get",
    "git switch -c main origin/main && git push -u origin HEAD",
    "git checkout -bmain && git push origin HEAD",
    "git branch -m main && git push -u origin HEAD",
    "git config user.name x && git push",
    "git config --unset branch.feat/topic.merge && git push",
    "git config remote.origin.push list && git push",
    "gh pr checkout 181 && git push",
    "gh co 181 && git push",
    "git tag -am 'Release candidate' rc1 && git push origin rc1",
    "git switch -t origin/main && git push",
    "git checkout main -- && git push",
    "git checkout - && git push",
    "git checkout @{-1} && git push origin HEAD",
    "git checkout --detach main && git push origin HEAD",
    "git switch -d && git push",
    "git switch && git push",
    "git --git-dir=.git checkout feat/other && git push",
    "git rebase origin/main main && git push",
    "git rebase --root main && git push",
    "git branch --track feat/y origin/main && git switch feat/y && git push",
    "git symbolic-ref HEAD refs/heads/main && git push origin HEAD",
    "env -C /main git push",
    "git commit -m \"$(cat <<'EOF'\nfix: x\nEOF)\" && git push origin main",
    "gh pr create --title T --body \"$(cat <<'EOF'\nbody\nEOF)\" && gh pr merge --auto --squash",
    "uv publish",
    "uv build && uv publish",
    "uvx twine upload dist/*",
    "twine upload dist/*",
    "python3 -m twine upload dist/*",
    "uv run twine upload dist/*",
    "uvx twine==7.0.0 upload dist/*",
    "uv tool run twine@latest upload dist/*",
    "pipx run twine[keyring]>=6 upload dist/*",
    "ARGS='origin main'; git push $ARGS",
    "X='y main'; git push origin x=$X",
    "X='origin main'; export A=1; git push $X",
    'A=(origin main); git push "${A[@]}"',
    "echo main | xargs git push origin",
    "git branch --merged | xargs git push origin --delete",
    "bash -c -- 'gh pr merge 5'",
    "sh -c -e 'gh pr merge 5'",
    "bash --rcfile x -c 'gh pr merge 5'",
    "bash --login -c 'gh pr merge 5'",
    "bash -euo pipefail -c 'gh pr merge 5'",
    "bash -eo pipefail -c 'gh pr merge 5'",
    "bash +o posix -c 'gh pr merge 5'",
    "bash -c - 'gh pr merge 5'",
    "bash -c \"$(cat <<'EOF'\ngh pr merge 5\nEOF\n)\"",
    "bash -c 'CMD=\"gh pr merge 5\"; $CMD'",
    "eval 'CMD=\"gh pr merge 5\"; $CMD'",
    "env B=main bash -c 'git push origin $B'",
    "$(cat <<'EOF'\ngh pr merge 5\nEOF\n)",
    "(( x = 1 << 3 ))\ngh pr merge 5",
    "((gh pr merge 5); echo done)",
    '> "$(gh pr merge 5)"',
    "{ gh pr merge 5, x; }",
    "find . -name x -exec gh pr merge 5 \\;",
    "npx gh pr merge 5",
    "uvx gh pr merge 5",
    "arch -arm64 gh pr merge 5",
    "sudo -u git gh pr merge 5",
    "function f { gh pr merge 5; }; f",
    "command . ./env.sh; B=feat/x; builtin source ./env.sh; git push origin $B",
]

# Refused where the shell itself runs the first word, which a program such as `timeout` cannot.
IN_THIS_SHELL = [
    "export GIT_DIR=/elsewhere/.git; git push",
    "builtin cd /elsewhere && git push",
    "command cd /elsewhere && git push",
    "cd /elsewhere | cat; git push",
    "cd /elsewhere & git push",
    'cd "$DIR" && git push',
    "cd && git push",
    "pushd sub && git push",
    "command export GIT_DIR=/elsewhere/.git; git push",
    "builtin export GIT_WORK_TREE=/elsewhere; git push",
    "time cd /elsewhere && git push",
]

COMPANY: list[Callable[[str], str]] = [
    lambda c: f"echo before && {c}",
    lambda c: f"{c} || echo after",
    lambda c: f"cd /tmp; {c}",
    lambda c: f"ls | {c}",
    lambda c: f"true\n{c}",
    lambda c: f"({c})",
    lambda c: f"{{ {c}; }}",
    lambda c: f"if true; then {c}; fi",
    lambda c: f"FOO=1 {c}",
    lambda c: f"timeout 60 {c}",
    lambda c: f"bash -c {shlex.quote(c)}",
    lambda c: f"eval {shlex.quote(c)}",
    lambda c: f'echo "$({c})"',
    lambda c: f"sh <<'END'\n{c}\nEND",
]

ABOUT: list[Callable[[str], str]] = [
    lambda c: f"echo {shlex.quote(c)}",
    lambda c: f"git commit -m {shlex.quote(c)}",
    lambda c: f"gh issue create --title T --body {shlex.quote(c)}",
    lambda c: f"gh pr comment 5 --body {shlex.quote(c)}",
    lambda c: f"printf '%s\\n' {shlex.quote(c)} >> notes.md",
    lambda c: f"grep -rn -- {shlex.quote(c)} docs",
    lambda c: f"cat > notes.md <<'END'\n{c}\nEND",
    lambda c: f"python3 - <<'END'\nprint({c!r})\nEND",
    lambda c: f"git commit -m \"$(cat <<'END'\n{c}\nEND\n)\" && git status",
]


@pytest.mark.parametrize("command", PASSES)
def test_everyday_commands_pass(command: str) -> None:
    assert refusal(command) is None


@pytest.mark.parametrize("command", REFUSED + IN_THIS_SHELL)
def test_maintainer_only_commands_are_refused(command: str) -> None:
    reason = refusal(command)
    assert reason is not None
    assert reason.startswith("Refused: ")
    assert "\0" not in reason


def _in_company(depth: int) -> list[str]:
    """The refused commands, each wrapped ``depth`` times in every way."""
    commands = REFUSED
    for _ in range(depth):
        commands = [wrap(command) for command in commands for wrap in COMPANY]
    return commands


@pytest.mark.parametrize("depth", [1, 2])
def test_a_refused_command_stays_refused_in_company(depth: int) -> None:
    passed = [command for command in _in_company(depth) if refusal(command) is None]
    assert passed == []


@settings(max_examples=200, deadline=None)
@given(
    command=st.sampled_from(REFUSED),
    company=st.lists(st.sampled_from(COMPANY), min_size=3, max_size=4),
)
def test_a_refused_command_stays_refused_in_more_company(
    command: str, company: list[Callable[[str], str]]
) -> None:
    for wrap in company:
        command = wrap(command)
    assert refusal(command) is not None


def test_a_builtin_of_the_shell_is_not_run_by_a_program() -> None:
    wrappers = [wrap for wrap in COMPANY if not wrap("x").startswith("timeout")]
    assert len(wrappers) == len(COMPANY) - 1
    for command in IN_THIS_SHELL:
        company = [wrap(command) for wrap in wrappers]
        assert [wrapped for wrapped in company if refusal(wrapped) is None] == []
        assert refusal(f"timeout 60 {command}") is None, command  # it moves no shell


def test_text_about_a_command_is_not_the_command() -> None:
    refused = [about(command) for command in REFUSED + IN_THIS_SHELL for about in ABOUT]
    assert [command for command in refused if refusal(command) is not None] == []


# Each variable holds the one before it twice: written out, the last is longer than any memory.
DOUBLING = "V0=x; " + "".join(f"V{n + 1}=$V{n}$V{n}; " for n in range(64)) + "echo $V64"
SHELL = st.text(
    alphabet="git push main gh pr merge api -X'\"`$(){}<>|&;\\\n\t#=:@*!~-", max_size=60
)


@settings(max_examples=500, deadline=None)
@given(text=st.one_of(st.text(max_size=80), SHELL))
@example("$(" * 2000)
@example("`" * 2001)
@example("${" * 2000)
@example("bash -c " * 500 + "true")
@example("cd ~\ud800 && git push")  # a name that the system may not take
@example(DOUBLING)
def test_any_text_is_read_to_its_end(text: str) -> None:
    reason = refusal(text)
    assert reason is None or reason.startswith("Refused: ")


WORD = st.text(max_size=12).filter(lambda word: "\0" not in word)


@settings(max_examples=300, deadline=None)
@given(words=st.lists(WORD, min_size=1, max_size=6), more=st.lists(WORD, min_size=1, max_size=4))
def test_quoted_text_stays_in_one_word(words: list[str], more: list[str]) -> None:
    def read(text: str) -> list[list[str]]:
        return [command.words for command in GUARD.Reader(text).read().commands]

    assert read(shlex.join(words)) == [words]
    double = " ".join('"' + re.sub(r'([\\"$`])', r"\\\1", word) + '"' for word in words)
    assert read(double) == [words]
    for separator in (" ; ", " && ", " | ", "\n", " & "):
        assert read(shlex.join(words) + separator + shlex.join(more)) == [words, more]


def test_a_here_document_is_data_of_the_command_that_reads_it() -> None:
    text = "cat <<A <<-'B' > out.txt; echo next\none\nA\n\ttwo\n\tB\necho last <<< three"
    commands = GUARD.Reader(text).read().commands
    assert [command.words for command in commands] == [["cat"], ["echo", "next"], ["echo", "last"]]
    assert [command.stdin for command in commands] == [["one", "\ttwo"], [], ["three"]]


def test_a_variable_is_read_when_the_line_sets_it_once() -> None:
    def words(text: str) -> list[str]:
        result = GUARD.Reader(text).read().commands[-1].words
        assert isinstance(result, list)
        return result

    assert words("A=1; B=$A/2; echo $A ${B} $C") == ["echo", "1", "1/2", "\0"]
    assert words("A=1; A=2; echo $A") == ["echo", "\0"]
    assert words("A=1; A=1; echo $A") == ["echo", "1"]
    assert words("A=1 true; echo $A") == ["echo", "\0"]
    assert words("A=$(pwd); echo $A") == ["echo", "\0"]
    assert words("{ A=1; export -n B=2; }; echo $A $B") == ["echo", "1", "2"]
    assert words("A=1; read -r A; echo $A") == ["echo", "\0"]
    assert words("A=1; for A in x y; do true; done; echo $A") == ["echo", "\0"]
    assert words("A=1; B=2; A+=3; echo $A $B") == ["echo", "\0", "2"]
    assert words("A+=1; echo $A") == ["echo", "\0"]
    assert words("timeout 5 A=1; A=2; echo $A") == ["echo", "\0"]
    assert words("A=1; B=2; eval true; C=3; echo $A $B $C") == ["echo", "\0", "\0", "3"]
    assert words("A=1; . ./env; echo $A") == ["echo", "\0"]
    assert words("A=1; git add .; echo $A") == ["echo", "1"]
    assert words("A=1; B=2; env A=3 true; echo $A $B") == ["echo", "\0", "2"]
    # The text that a shell is given names nothing in this one; that of `eval` runs here.
    assert words("A=1; bash -c 'A=2'; echo $A") == ["echo", "1"]
    assert words("A=1; eval 'A=2'; echo $A") == ["echo", "\0"]
    assert words("A=1; env A=2 sh -c true; echo $A") == ["echo", "\0"]


def test_what_the_shell_fills_in_is_one_piece_of_a_word() -> None:
    def words(text: str) -> list[str]:
        result = GUARD.Reader(text).read().commands[-1].words
        assert isinstance(result, list)
        return result

    assert words('echo "a\\\nb" c\\\nd') == ["echo", "ab", "cd"]
    assert words('echo ${a:-\\}}z ${b:-\'}\'}z ${c:-"}\\""}z') == ["echo", "\0z", "\0z", "\0z"]
    assert words("echo $(echo ')' \")\" \\) )z `echo \\)`z <(echo a)z") == [
        "echo",
        "\0z",
        "\0z",
        "\0z",
    ]
    assert words("echo $'it\\'s' $x$y ${x}y") == ["echo", "it's", "\0\0", "\0y"]


def test_the_shell_fills_in_a_here_document_unless_its_delimiter_is_quoted() -> None:
    def read(text: str) -> tuple[list[str], list[list[list[str]]]]:
        (command,) = GUARD.Reader(text).read().commands
        return command.stdin, [[line.words for line in held.commands] for held in command.nested]

    filled = "cat <<EOF\nrun `gh a` and $(gh b) with $X, \\$Y and \\`z\\`\nEOF"
    assert read(filled) == (["run \0 and \0 with \0, $Y and `z`"], [[["gh", "a"]], [["gh", "b"]]])
    for delimiter in ("'EOF'", "\\EOF", 'E"O"F', "$'EOF'"):
        kept = f"cat <<{delimiter}\nrun `gh a` and $(gh b)\nEOF"
        assert read(kept) == (["run `gh a` and $(gh b)"], []), delimiter
    # In a document an apostrophe quotes nothing, and neither does $'…'.
    assert read("cat <<EOF\nit's `gh a` in $'b'\nEOF") == (["it's \0 in $'b'"], [[["gh", "a"]]])
    assert read("cat <<-EOF\n\t$(gh a)\n\tEOF") == (["\t\0"], [[["gh", "a"]]])


def test_a_here_document_may_end_at_the_bracket_of_its_substitution() -> None:
    def read(text: str) -> list[list[str]]:
        return [command.words for command in GUARD.Reader(text).read().commands]

    text = "git commit -m \"$(cat <<'EOF'\nfix: x\nEOF)\" && git push origin main"
    assert read(text) == [["git", "commit", "-m", "fix: x"], ["git", "push", "origin", "main"]]
    assert read("cat <<'EOF'\nfix: x\nEOF)\ngit status") == [["cat"]]  # outside one, it is text


def test_brackets_that_open_no_subshell_are_read_where_they_stand() -> None:
    def read(text: str) -> list[list[str]]:
        return [command.words for command in GUARD.Reader(text).read().commands]

    assert read("(( x = 1 << 3 ))\necho next") == [["\0"], ["echo", "next"]]
    assert read("for ((i = 0; i < 3; i++)); do echo $i; done") == [
        ["for", "\0"],
        ["do", "echo", "\0"],
        ["done"],
    ]
    assert read("((echo a); echo b)") == [["echo", "a"], ["echo", "b"]]
    assert read('A=(origin main); echo "${A[@]}" $A') == [
        ["A=\0"],
        ["origin", "main"],
        ["echo", "\0", "\0"],
    ]


def test_the_shell_splits_what_it_fills_in_outside_quotes() -> None:
    def words(text: str) -> list[str]:
        result = GUARD.Reader(text).read().commands[-1].words
        assert isinstance(result, list)
        return result

    spread = ["echo", "b", "c", "xb", "cb", "c.y", "b  c"]
    assert words("A='b  c'; echo $A x$A$A.y \"$A\"") == spread
    assert words("A=' b '; echo x${A}y") == ["echo", "x", "b", "y"]
    assert words('A=; echo x$A "$A" $A') == ["echo", "x", ""]
    assert words("A='b c'; B=$A; export C=$A; echo $B.$C") == ["echo", "b", "c.b", "c"]
    assert words("A='b c'; env D=$A true") == ["env", "D=b", "c", "true"]
    assert words("A='b c'; cat <<< $A > $A") == ["cat"]
    assert words("echo $(cat <<'EOF'\na b\nEOF\n) `cat <<< 'c d'`") == ["echo", "a", "b", "c", "d"]
    assert words("A='b c'; echo $A") == ["echo", "b c"]  # not a space for the shell


def test_a_word_that_the_shell_writes_out_as_several_is_not_read() -> None:
    def read(text: str) -> list[list[str]]:
        return [command.words for command in GUARD.Reader(text).read().commands]

    text = "echo {a,b} x{1..3}y {} {a} '{a,b}' \"{a,b}\" @{u} {a,{b,c}}"
    assert read(text) == [["echo", "\0", "x\0y", "{}", "{a}", "{a,b}", "{a,b}", "@{u}", "{a,\0}"]]
    assert read("{ echo a, b; }") == [["{", "echo", "a,", "b"], ["}"]]


def test_a_command_may_come_from_a_variable() -> None:
    assert refusal("CMD='gh pr merge 5'; $CMD") is not None
    assert refusal("GH=gh; $GH pr merge 5") is not None
    assert refusal('CMD="gh pr merge 5"; "$CMD"') is None  # one word, which names no program
    assert refusal("timeout 60 CMD='gh pr merge 5'; $CMD") is None  # nothing sets the variable


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin",
        "git push origin HEAD",
        "git push --force-with-lease",
        "git push origin @",
        "git push origin +HEAD",
        "git push origin head",  # HEAD, where the file system takes the two as one name
    ],
)
def test_a_push_from_main_is_refused(command: str) -> None:
    on_main = Repository(branch="main", references=frozenset({"refs/heads/main"}))
    assert refusal(command, on_main) is not None
    assert refusal(command) is None


def test_head_is_the_checked_out_branch_only_where_it_stands_alone() -> None:
    on_main = Repository(branch="main", references=frozenset({"refs/heads/main"}))
    assert refusal("git push origin HEAD:feat/x", on_main) is None
    assert refusal("git push origin feat/x:HEAD", on_main) is None  # a branch of that name
    assert refusal("git push origin feat/x:main") is not None


def test_a_push_follows_the_branch_that_git_would_push_to() -> None:
    tracking_main = Repository(upstream="origin/main")
    assert refusal("git push", tracking_main) is not None
    assert refusal("git push origin feat/topic", tracking_main) is None
    assert refusal("git push", Repository(upstream="origin/feat/topic")) is None
    detached = Repository(branch=None)
    assert refusal("git push", detached) is None  # git itself refuses it
    assert refusal("git push origin HEAD", detached) is not None
    other = Repository(upstream="origin/main", references=frozenset({"refs/heads/feat/other"}))
    assert refusal("git switch feat/other && git push", other) is not None
    assert other.questions[-1][-1] == "feat/other@{push}"


def test_a_push_needs_a_repository_that_is_there() -> None:
    cloned = "git clone https://example.com/o/r.git copy && cd copy && git commit -m x && git push"
    assert refusal(cloned, Repository(missing=frozenset(native("/work/copy")))) is not None
    assert refusal(cloned) is None  # the folder is a repository on a branch of its own
    assert refusal("git push", Repository(missing=frozenset({"/work"}))) is not None
    assert refusal("git push origin feat/topic", Repository(missing=frozenset({"/work"}))) is None


def test_a_subshell_keeps_its_directory_to_itself() -> None:
    def asked(command: str) -> set[str]:
        repository = Repository()
        assert refusal(command, repository, cwd="/work") is None
        return native(*repository.asked)

    assert asked("(cd /elsewhere && git status) && git push") == native("/work")
    assert asked("(cd /elsewhere && git push)") == native("/elsewhere")
    nested = "(cd a; (cd b; git push); git push); git push origin HEAD"
    assert asked(nested) == native("/work/a/b", "/work/a", "/work")
    assert asked("{ cd /elsewhere; } && git push") == native("/elsewhere")
    assert asked("x=$(cd /elsewhere && pwd); git push") == native("/work")
    assert asked("bash -c 'cd /elsewhere'; git push") == native("/work")
    assert asked('eval "cd /elsewhere"; git push') == native("/elsewhere")


def test_a_tag_is_a_tag_whatever_its_name() -> None:
    tagged = Repository(references=frozenset({"refs/tags/candidate"}))
    assert refusal("git push origin candidate", tagged) is not None
    assert refusal("git push origin candidate:refs/heads/feat/from-tag", tagged) is None
    assert refusal("git push origin candidate:published", tagged) is not None
    assert refusal("git push origin candidate") is None  # a branch, where no such tag exists
    assert refusal("git push origin v2-rewrite") is None  # a branch that begins like a version
    assert refusal("git push origin v1.0-rc.1") is not None
    assert refusal("git push origin v1.0_post2-dev") is not None
    # A long name is read in one pass: no part of it can be taken in two ways.
    assert refusal("git push origin v1.0" + "-a" * 400 + "-x") is None
    assert refusal("git push origin v1.0" + "-a" * 400) is not None


def test_git_is_asked_where_the_command_runs() -> None:
    def asked(command: str) -> set[str]:
        repository = Repository()
        assert refusal(command, repository, cwd="/work") is None
        return native(*repository.asked)

    assert asked("git push") == native("/work")
    assert asked("cd sub/dir && git push") == native("/work/sub/dir")
    assert asked("cd /other && cd .. && git push") == native("/")
    assert asked("git -C ../side push") == native("/side")
    assert asked("git -C a -C b push origin HEAD") == native("/work/a/b")
    assert asked("git push origin feat/a:refs/heads/feat/b") == native("/work")  # its settings
    assert asked('git -C "$DIR" push origin feat/a:refs/heads/feat/b') == set()


def test_a_checkout_is_followed_only_to_a_branch() -> None:
    def pushes(command: str, *references: str) -> str | None:
        """The branch whose destination git is asked for when a plain push follows."""
        repository = Repository(references=frozenset({"refs/heads/feat/topic", *references}))
        refusal(f"{command} && git push", repository)
        asked = [question[-1] for question in repository.questions]
        branches = [name[: -len("@{push}")] for name in asked if name.endswith("@{push}")]
        return branches[-1] if branches else None

    assert pushes("git checkout feat/other", "refs/heads/feat/other") == "feat/other"
    assert pushes("git checkout feat/remote", "refs/remotes/origin/feat/remote") == "feat/remote"
    assert pushes("git switch feat/anything") == "feat/anything"
    assert pushes("git checkout main --") == "main"
    assert pushes("git switch -t origin/main") == "main"
    assert pushes("git checkout --track origin/feat/remote") == "feat/remote"
    assert pushes("git rebase origin/main feat/other") == "feat/other"
    assert pushes("git rebase --onto origin/main feat/a feat/other") == "feat/other"
    assert pushes("git rebase --root feat/other") == "feat/other"
    for stays in (
        "git checkout README.md",  # a file
        "git checkout v0.5.0",  # a commit, from which git pushes nothing
        "git checkout feat/other -- README.md",
        "git checkout --theirs uv.lock",
        "git checkout origin/main uv.lock",
        "git checkout .",
        "git checkout",
        "git rebase origin/main",
        "git rebase --continue",
    ):
        assert pushes(stays, "refs/heads/feat/other") == "feat/topic", stays
    for unknown in ("git checkout -", "git checkout @{-1}", "git switch --detach", "gh co 5"):
        assert pushes(unknown) is None, unknown  # refused before git is asked where it pushes


def test_a_branch_is_checked_out_in_one_repository_only() -> None:
    def refused(command: str) -> bool:
        return refusal(command, Checkouts()) is not None

    assert refused("cd /main && git push")
    assert refused("git -C /main push origin HEAD")
    assert not refused("git -C /main switch feat/other && git push")
    assert refused("git switch main && git -C /main switch feat/other && git push")
    assert not refused("git -C /main switch feat/other && git -C /main push")
    assert not refused("cd /main && git switch feat/other && cd /work/docs && git push")
    assert refused("cd /main && git switch feat/other && cd /work && git switch main && git push")
    assert refused("git --git-dir=/main/.git switch feat/other && git push")  # no telling where


def test_a_push_goes_no_further_than_git_is_set_to_send() -> None:
    def reason(command: str, settings: str) -> str:
        return refusal(command, Repository(settings=settings)) or ""

    wide = "remote.origin.push refs/heads/*:refs/heads/*"
    assert "push.default matching" in reason("git push", "push.default matching")
    assert "remote.origin.push" in reason("git push origin", wide)
    assert reason("git push", "push.default matching\npush.default simple") == ""  # the last counts
    assert reason("git push origin feat/topic", f"push.default matching\n{wide}") == ""
    assert "--no-follow-tags" in reason("git push origin feat/topic", "push.followtags true")
    assert "--no-follow-tags" in reason("git push", "push.followtags")  # no value means true
    assert reason("git push --no-follow-tags origin feat/topic", "push.followtags true") == ""
    assert reason("git push --no-fol", "push.followtags true") == ""  # git takes the short form
    assert reason("git push", "push.followtags true\npush.followtags false") == ""
    detached = Repository(branch=None, settings="push.default matching")
    assert refusal("git push", detached) is not None  # git then sends the branches of both sides
    unknown = Repository(settings="push.followtags true")
    assert refusal('git -C "$DIR" push origin feat/topic', unknown) is None
    assert unknown.questions == []  # the push names its branch, and there is no telling where


def test_nesting_has_a_limit() -> None:
    def nested(levels: int, command: str = "true") -> str:
        for _ in range(levels):
            command = f"bash -c {shlex.quote(command)}"
        return command

    assert refusal(nested(3)) is None
    assert refusal(nested(3, "gh pr merge 5")) is not None
    reason = refusal(nested(GUARD.MAX_DEPTH + 1))
    assert reason is not None
    assert "deeper" in reason
    assert "deeper" in (refusal("echo " + "$(" * 9 + "true" + ")" * 9) or "")
    assert "deeper" in (refusal("echo " + "$(" * 8 + "`true`" + ")" * 8) or "")
    assert "deeper" in (refusal("echo " + "${a:-" * 9 + "}" * 9) or "")
    assert refusal("echo " + "$(" * 3 + "true" + ")" * 3) is None


def _run(call: object) -> tuple[int, str]:
    stderr = io.StringIO()
    stdin = io.StringIO(call if isinstance(call, str) else json.dumps(call))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "stderr", stderr)
        status = GUARD.main(stdin)
    assert isinstance(status, int)
    return status, stderr.getvalue()


def test_the_hook_answers_with_its_exit_status() -> None:
    assert _run({"tool_name": "Bash", "tool_input": {"command": "echo hi"}, "cwd": "/work"}) == (
        0,
        "",
    )
    status, reason = _run({"tool_name": "Bash", "tool_input": {"command": "gh pr merge 5"}})
    assert status == 2
    assert reason.startswith("Refused: `gh pr merge` merges a pull request.")
    assert "AGENTS.md" in reason
    assert _run({"tool_name": "Edit", "tool_input": {"file_path": "gh pr merge"}}) == (0, "")
    assert _run({"tool_name": "Monitor", "tool_input": {"ws": {"url": "wss://x.test"}}}) == (0, "")
    watch = {"command": "while true; do gh pr merge 5; sleep 30; done", "description": "merge"}
    assert _run({"tool_name": "Monitor", "tool_input": watch})[0] == 2
    assert _run({"tool_name": "PowerShell", "tool_input": {"command": "& gh pr merge 5"}})[0] == 2
    assert _run({"tool_name": "PowerShell", "tool_input": {"command": "git status"}}) == (0, "")


@pytest.mark.parametrize(
    "call", ["", "not json", "[]", {"tool_input": {}}, {"tool_input": {"command": 5}}]
)
def test_a_call_that_cannot_be_read_is_refused(call: object) -> None:
    status, reason = _run(call)
    assert status == 2
    assert reason.startswith("Refused: the check for maintainer-only actions failed")


def test_the_hook_runs_as_the_settings_start_it() -> None:
    def run(command: str) -> subprocess.CompletedProcess[str]:
        call = json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(ROOT)}
        )
        return subprocess.run(
            [sys.executable, "-I", str(HOOK)],
            input=call,
            capture_output=True,
            text=True,
            check=False,
        )

    passed = run("git status && git push origin feat/topic")
    assert (passed.returncode, passed.stdout, passed.stderr) == (0, "", "")
    refused = run("git status && git push origin HEAD:main")
    assert refused.returncode == 2
    assert refused.stdout == ""
    assert "pushes to `main`" in refused.stderr


def _git(directory: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(directory), *arguments], check=True, capture_output=True)


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository that git made: on ``main``, with a remote, a tag and another branch there."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    settings = tmp_path / "gitconfig"
    settings.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))  # not the settings of this machine
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    remote.mkdir()
    work.mkdir()
    _git(remote, "init", "--quiet", "--bare", "--initial-branch=main")
    _git(work, "init", "--quiet", "--initial-branch=main")
    author = ("-c", "user.name=A Test", "-c", "user.email=test@example.com")
    _git(work, *author, "commit", "--quiet", "--allow-empty", "--message", "first")
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "push", "--quiet", "--set-upstream", "origin", "main")
    _git(work, "push", "--quiet", "origin", "main:feat/remote")
    _git(work, "tag", "candidate")
    return work


def test_a_repository_that_git_made_is_asked(checkout: Path) -> None:
    def reason(command: str) -> str:
        return GUARD.refusal(command, cwd=str(checkout)) or ""

    assert "pushes to `main`" in reason("git push")
    assert "pushes to `main`" in reason("git push origin HEAD")
    assert "pushes a tag" in reason("git push origin candidate")
    assert reason("git push origin feat/topic") == ""
    assert reason('git checkout "$BRANCH" && git push origin feat/topic') == ""
    _git(checkout, "switch", "--quiet", "--create", "feat/topic", "--track", "origin/main")
    assert reason("git push origin HEAD") == ""
    assert reason("git push") == ""  # git refuses it: the names of the two branches differ
    assert "pushes to `main`" in reason("git checkout main && git push")
    assert reason("git checkout feat/remote && git push") == ""  # the branch of the remote
    assert reason("git checkout candidate && git push") == ""  # a tag: the branch stays
    _git(checkout, "config", "push.default", "upstream")
    assert "pushes to `main`" in reason("git push")
    _git(checkout, "config", "push.default", "matching")
    assert "push.default matching" in reason("git push")
    _git(checkout, "config", "push.default", "simple")
    _git(checkout, "config", "push.followTags", "true")
    assert "--no-follow-tags" in reason("git push origin feat/topic")
    assert reason("git push --no-follow-tags origin feat/topic") == ""
    _git(checkout, "config", "--unset", "push.followTags")
    _git(checkout, "worktree", "add", "--quiet", str(checkout.parent / "beside"), "main")
    assert "pushes to `main`" in reason("cd ../beside && git push")
    assert "pushes to `main`" in reason("git -C ../beside push origin HEAD")
    there = "git -C ../beside switch --create feat/x"  # the line is read and not run
    assert reason(f"{there} && git -C ../beside push origin HEAD") == ""
    assert reason(f"{there} && git push origin HEAD") == ""
    assert "pushes to `main`" in reason(f"git switch main && {there} && git push")


def test_git_is_asked_without_changing_anything() -> None:
    assert GUARD.ask_git(str(ROOT), "rev-parse", "--is-inside-work-tree") == "true"
    assert GUARD.ask_git(str(ROOT), "show-ref", "--verify", "--quiet", "refs/heads/no/such") is None
    assert GUARD.ask_git(str(ROOT / "no" / "such" / "folder"), "status") is None
    assert GUARD.ask_git(str(ROOT), "show-ref", "--verify", "refs/heads/\0") is None  # no such word
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PATH", "")
        assert GUARD.ask_git(str(ROOT), "status") is None


def test_the_hook_runs_on_the_python_of_any_machine() -> None:
    source = HOOK.read_text(encoding="utf-8")
    ast.parse(source, feature_version=(3, 9))
    imports = {
        node.module if isinstance(node, ast.ImportFrom) else alias.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert imports <= set(sys.stdlib_module_names) | {"__future__", "collections.abc"}


def test_the_settings_start_the_hook_and_only_restrict() -> None:
    shared = json.loads(SETTINGS.read_text(encoding="utf-8"))
    (group,) = shared["hooks"]["PreToolUse"]
    (hook,) = group["hooks"]
    assert group["matcher"] == "Bash|Monitor|PowerShell"  # the tools that run a shell command
    assert hook["type"] == "command"
    assert hook["onFailure"] == "block"  # a check that cannot run must not pass a command
    script = hook["args"][-1].replace("${CLAUDE_PROJECT_DIR}", str(ROOT))
    assert Path(script) == HOOK
    assert set(shared["permissions"]) == {"deny", "ask"}  # nothing is allowed from here
    denied = shared["permissions"]["deny"]
    for rule in denied:
        pattern = re.fullmatch(r"Bash\((.+)\)", rule)
        assert pattern is not None, rule
        assert refusal(pattern.group(1).replace("*", "origin x")) is not None, rule
    for name, action in GUARD.GH_REFUSED:  # the plain form of each is refused without the hook
        assert f"Bash(gh {name} {action} *)" in denied
    for rule in shared["permissions"]["ask"]:  # a release, which an agent prepares as a draft
        pattern = re.fullmatch(r"Bash\((.+) \*\)", rule)
        assert pattern is not None, rule
        assert refusal(f"{pattern.group(1)} v9.9.9") is not None, rule
        assert refusal(f"{pattern.group(1)} v9.9.9 --draft") is None, rule
