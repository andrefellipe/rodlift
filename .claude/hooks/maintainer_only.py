#!/usr/bin/env python3
"""Refuse the shell commands that only a maintainer of the project runs.

This is a hook of Claude Code, set in ``.claude/settings.json`` to run before every call
of the tools that run a shell command (``Bash``, ``Monitor`` and ``PowerShell``). It reads
the call as JSON on its standard input. When the command would merge or approve a pull
request, push to ``main``, push a tag, publish or change a release, publish the package,
approve a deployment, change the settings of the repository or handle its credentials,
the hook writes the reason to its standard error and exits with status 2, which refuses
the call. The same list, in words, is in ``AGENTS.md`` under *What only a maintainer
does*. Two more kinds of command are refused, each with the way to write it so that it
can be checked: a write through ``gh api`` that is not known here as part of an agent's
work, and a push or a command of ``gh`` that leaves open what it does, such as a push
whose branch the shell fills in. A line that nests command lines deeper than the hook
reads, and a call that cannot be read at all, are refused too. Every other command
passes, with status 0.

It is a check against slips, not a security boundary. It reads the command line as it is
usually written, with its quotes, pipes, substitutions, here-documents and wrappers, by
the rules of a POSIX shell, and not every spelling that a shell accepts. A command for
PowerShell is read by the same rules, which finds its plain forms. The hook does not see
what a script, a pipe or another program gives a shell to run, nor a command that is
reached through an alias, under another name or behind a word that the shell fills in.
It follows the branch that is checked out through ``git switch``, ``git checkout``,
``git rebase`` and ``gh pr checkout``, and no further, and it takes each of them to
succeed: after a ``;`` or a new line the shell goes on when one fails, and a push that
follows then leaves from the branch before it. It asks git how the repository is set to
push, and takes a branch that is named in a push to go to the branch of that name. The
boundary is on GitHub: the ruleset of ``main`` and the environment of the release.

Only the standard library is used, and nothing newer than Python 3.9, so that the
``python3`` of any machine runs it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from typing import TextIO

UNREAD = "\0"
"""Stands in a word for what the shell fills in when it runs: a variable, a substitution."""

PROTECTED = frozenset({"main"})
RELEASE_TAG = re.compile(
    r"v\d+(\.\d+)+([-_.]?(a|b|c|rc|alpha|beta|pre|preview|post|dev)([-_.]?\d+)?)*(\+[\w.]+)?"
)
"""A name that is taken for the tag of a release where git cannot be asked what it is."""
MAX_DEPTH = 8
MAX_VALUE = 4096
"""The longest value of a variable that is followed; a longer one counts as unread."""

NAME = re.compile(r"[A-Za-z_]\w*")
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)(\+?)=(.*)", re.DOTALL)
ARRAY = re.compile(r"[A-Za-z_]\w*\+?=")
REDIRECTION = re.compile(r"<<<|<<-|<<|<&|<>|<|>>|>&|>\||>")
IFS = " \t\n"
"""The characters at which the shell splits what it fills in outside quotes."""
BLANKS = re.compile(r"[ \t\n]+")
BRACES = re.compile(r"\{[^{}\s;|&()<>'\"\\$`]*(,|\.\.)[^{}\s;|&()<>'\"\\$`]*\}")
"""A part of a word that the shell writes out as several words, as in ``{main,dev}``."""
GLOB = re.compile(r"[*?\[]")
"""A character with which a word stands for the names that match it."""
PYTHON = re.compile(r"python[\d.]*|py")
PINNED = re.compile(r"[=<>!~@\[]")
"""Where the version of a tool starts in a word such as ``twine==7.0.0``."""
KEYWORDS = frozenset(
    {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "{", "}", "!", "coproc"}
)
DECLARATIONS = frozenset({"export", "local", "declare", "typeset", "readonly"})
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
MOVES = frozenset({"cd", "pushd", "popd"})
SOURCES = frozenset({"source", "."})
RUNS_HERE = SOURCES | {"eval"}
BUILTINS = MOVES | SOURCES | DECLARATIONS
"""Commands that change the shell itself, and so only where the shell is what runs them."""
SHELL_VALUED = frozenset({"--rcfile", "--init-file"})
CHECKED = SHELLS | MOVES | {"git", "gh", "eval", "twine", "uv"}
WRAPPERS = frozenset(
    {
        "arch",
        "builtin",
        "caffeinate",
        "chronic",
        "command",
        "direnv",
        "doas",
        "env",
        "exec",
        "find",
        "flock",
        "gtimeout",
        "ionice",
        "mise",
        "nice",
        "nocorrect",
        "noglob",
        "nohup",
        "npx",
        "op",
        "parallel",
        "pipx",
        "script",
        "setsid",
        "ssh",
        "stdbuf",
        "sudo",
        "time",
        "timeout",
        "unbuffer",
        "uv",
        "uvx",
        "watch",
        "xargs",
    }
)
"""Programs that run the program named in their arguments (and Python, with ``-m``)."""
IN_SHELL = frozenset({"builtin", "command", "nocorrect", "noglob", "time"})
"""The wrappers behind which a builtin such as ``cd`` still runs in this shell."""
APPENDS = frozenset({"parallel", "xargs"})
"""The wrappers that add words of their own, read from elsewhere, to the command."""
CHDIR = ("-C", "--chdir", "--cwd", "--directory")
"""Options of a wrapper that run its program in another directory."""

GIT_VALUED = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"}
)
PUSH_VALUED = frozenset({"--repo", "--push-option", "--receive-pack", "--exec", "-o"})
PUSH_EVERYTHING = frozenset({"--all", "--branches", "--mirror"})
PUSH_TAGS = frozenset({"--tags", "--follow-tags"})
NO_TAGS = "--no-follow-tags"
# The options below are named as `_options` gives them: without their dashes.
BRANCH_CREATED = ("b", "B", "c", "C", "create", "force-create", "orphan")
CHECKOUT_VALUED = frozenset({"create", "force-create", "orphan", "conflict", "pathspec-from-file"})
CHECKOUT_FILES = frozenset(
    {"ours", "theirs", "p", "patch", "pathspec-from-file", "overlay", "no-overlay"}
)
CHECKOUT_TRACKS = frozenset({"t", "track"})
CHECKOUT_DETACHED = frozenset({"d", "detach"})
TAG_LISTED = frozenset(
    {
        "l",
        "list",
        "d",
        "delete",
        "v",
        "verify",
        "n",
        "contains",
        "no-contains",
        "merged",
        "no-merged",
        "points-at",
    }
)
TAG_VALUED = frozenset({"message", "file", "local-user", "cleanup", "sort", "format"})
BRANCH_MOVED = frozenset({"m", "M", "move"})
BRANCH_FOLLOWS = frozenset({"u", "set-upstream-to", "unset-upstream", "t", "track"})
BRANCH_VALUED = frozenset({"set-upstream-to"})
REBASE_VALUED = frozenset({"onto", "exec", "strategy", "strategy-option", "empty", "whitespace"})
CONFIG_READ = frozenset(
    {
        "--get",
        "--get-all",
        "--get-regexp",
        "--get-urlmatch",
        "--get-color",
        "--get-colorbool",
        "-l",
        "--list",
    }
)
CONFIG_WRITTEN = frozenset(
    {
        "--add",
        "--replace-all",
        "--unset",
        "--unset-all",
        "--rename-section",
        "--remove-section",
        "-e",
        "--edit",
    }
)
CONFIG_SHOWN = frozenset({"get", "list"})
CONFIG_CHANGED = frozenset({"set", "unset", "rename-section", "remove-section", "edit"})
REMOTE_CHANGED = frozenset({"add", "rename", "remove", "rm", "set-url", "set-branches"})
PUSH_SETTINGS = r"^(push\.(default|followtags)|remote\..*\.push)$"
"""The settings of git that add to what a push sends, as ``git config`` names them."""
GIT_FALSE = frozenset({"false", "no", "off", "0"})
ELSEWHERE = ("GIT_DIR=", "GIT_WORK_TREE=")

GH_REFUSED = {
    ("pr", "merge"): "merges a pull request",
    ("release", "edit"): "changes a release, and publishing one is such a change",
    ("release", "delete"): "deletes a release",
    ("release", "delete-asset"): "changes the files of a release",
    ("release", "upload"): "changes the files of a release",
    ("repo", "edit"): "changes the settings of the repository",
    ("repo", "rename"): "changes the settings of the repository",
    ("repo", "archive"): "changes the settings of the repository",
    ("repo", "unarchive"): "changes the settings of the repository",
    ("repo", "delete"): "deletes the repository",
    ("secret", "set"): "changes a secret of the repository",
    ("secret", "delete"): "changes a secret of the repository",
    ("secret", "remove"): "changes a secret of the repository",
    ("variable", "set"): "changes a variable of the repository",
    ("variable", "delete"): "changes a variable of the repository",
    ("variable", "remove"): "changes a variable of the repository",
    ("workflow", "enable"): "turns a workflow of the repository on",
    ("workflow", "disable"): "turns a workflow of the repository off",
    ("auth", "token"): "prints the token of the account",
    ("auth", "login"): "changes the account that `gh` and `git` use",
    ("auth", "logout"): "changes the account that `gh` and `git` use",
    ("auth", "refresh"): "changes what the token of the account allows",
    ("auth", "switch"): "changes the account that `gh` and `git` use",
    ("auth", "setup-git"): "changes the account that `gh` and `git` use",
    ("auth", "git-credential"): "hands out the token of the account",
    ("ssh-key", "add"): "changes the keys of the account",
    ("ssh-key", "delete"): "changes the keys of the account",
    ("gpg-key", "add"): "changes the keys of the account",
    ("gpg-key", "delete"): "changes the keys of the account",
}
GH_NESTED = {
    ("repo", "deploy-key"): frozenset({"add", "delete"}),
    ("repo", "autolink"): frozenset({"create", "new", "delete"}),
}
"""Groups one level down, with the commands of each that change the repository."""
GH_SHOWN = frozenset({"list", "ls", "view"})
GH_GUARDED = frozenset(group for group, _ in GH_REFUSED) | {"pr", "release"}
"""The groups of ``gh`` in which a command is refused, so that an unread one is too."""
AUTH_STATUS_VALUED = frozenset({"hostname", "jq", "json", "template"})
REPO_SYNC_VALUED = frozenset({"branch", "source"})
PR_REVIEW_VALUED = frozenset({"body", "body-file", "repo"})
RELEASE_VALUED = frozenset(
    {"title", "notes", "notes-file", "target", "discussion-category", "notes-start-tag", "repo"}
)
API_VALUED = frozenset(
    {
        "method",
        "header",
        "raw-field",
        "field",
        "input",
        "jq",
        "template",
        "cache",
        "hostname",
        "preview",
    }
)
NOT_SET = frozenset({"false", "f", "0"})

API_REPOSITORY = re.compile(r"repos/[^/]+/[^/]+/(?P<rest>.+)")
API_WRITES = tuple(
    re.compile(pattern)
    for pattern in (
        r"issues(/\d+)?",
        r"issues/\d+/(comments|labels(/[^/]+)?|assignees|lock|reactions(/\d+)?)",
        r"issues/\d+/(sub_issues?(/priority)?|dependencies/blocked_by(/\d+)?)",
        r"issues/comments/\d+(/reactions(/\d+)?)?",
        r"milestones(/\d+)?",
        r"labels(/[^/]+)?",
        r"pulls(/\d+)?",
        r"pulls/\d+/(comments(/\d+/replies)?|requested_reviewers|update-branch)",
        r"pulls/comments/\d+(/reactions(/\d+)?)?",
        r"actions/runs/\d+/(rerun|rerun-failed-jobs|cancel|force-cancel)",
        r"actions/jobs/\d+/rerun",
        r"check-(suites|runs)/\d+/rerequest",
        r"actions/workflows/[^/]+/dispatches",
        r"releases/generate-notes",  # gives the text of the notes and creates nothing
    )
)
API_PART = re.compile(r"(?<![^/])\0(?![^/])")
"""An unread word that is a whole part of a path: it stands for a number or a name."""
GRAPHQL_MUTATION = re.compile(r"\bmutation\b")
GRAPHQL_FIELD = re.compile(r"\b(\w+)\s*\(\s*input\s*:")
GRAPHQL_TEXT = re.compile(r'"""(?:\\"""|[^"]|"(?!""))*"""|"(?:\\.|[^"\\\n])*"|#[^\n]*')
"""The strings and comments of a GraphQL document, which name nothing that it does."""
GRAPHQL_WRITES = frozenset(
    {
        "addAssigneesToAssignable",
        "addBlockedBy",
        "addComment",
        "addDiscussionComment",
        "addLabelsToLabelable",
        "addPullRequestReviewThreadReply",
        "addReaction",
        "addSubIssue",
        "closeIssue",
        "closePullRequest",
        "convertPullRequestToDraft",
        "createDiscussion",
        "createIssue",
        "createLabel",
        "createPullRequest",
        "deleteIssueComment",
        "deleteLabel",
        "deletePullRequestReviewComment",
        "lockLockable",
        "markPullRequestReadyForReview",
        "minimizeComment",
        "pinIssue",
        "removeAssigneesFromAssignable",
        "removeBlockedBy",
        "removeLabelsFromLabelable",
        "removeReaction",
        "removeSubIssue",
        "reopenIssue",
        "reopenPullRequest",
        "reprioritizeSubIssue",
        "requestReviews",
        "resolveReviewThread",
        "unlockLockable",
        "unminimizeComment",
        "unpinIssue",
        "unresolveReviewThread",
        "updateDiscussion",
        "updateDiscussionComment",
        "updateIssue",
        "updateIssueComment",
        "updateLabel",
        "updatePullRequest",
        "updatePullRequestBranch",
        "updatePullRequestReviewComment",
    }
)


@dataclass
class Command:
    """One simple command of a command line."""

    words: list[str] = field(default_factory=list)
    """Its words, without their quotes."""
    stdin: list[str] = field(default_factory=list)
    """The here-documents and here-strings that it reads."""
    nested: list[Reader] = field(default_factory=list)
    """The command lines that the shell runs to fill in its words, in their order."""
    level: int = 0
    """How many subshells, as in ``( … )``, it runs in."""
    apart: bool = False
    """Whether it may run in a shell of its own: a side of a pipe, a command left with ``&``."""


class Reader:
    """A shell command line, read into its simple commands.

    It follows the quoting of the shell far enough to tell a command from text about a
    command: what is quoted stays in one word, a here-document is data of the command that
    reads it, and a command substitution is a command line of its own, kept with the
    command whose word it fills in. A substitution inside a here-document is such a line
    too, unless the delimiter of the document is quoted, as the shell has it.

    Parameters
    ----------
    text : str
        The command line.
    variables : dict of str to str, optional
        The variables already set by the line that this one is part of.
    start : int, optional
        Where in the text the line starts.
    level : int, optional
        How many lines this one is nested in.
    closes : bool, optional
        Whether the line ends at the bracket that closes a ``$(`` before ``start``.
    """

    def __init__(
        self,
        text: str,
        variables: dict[str, str] | None = None,
        *,
        start: int = 0,
        level: int = 0,
        closes: bool = False,
    ) -> None:
        self.text = text
        self.at = start
        self.level = level
        self.closes = closes
        self.too_deep = False
        self.commands: list[Command] = [Command()]
        self.variables = dict(variables or {})
        self._word: list[str] | None = None
        self._quoted = False  # whether a piece of the word being read was quoted
        self._role = ""  # of the next word: "" an argument, or what a redirection makes it
        # The here-documents to read after this line: for each its delimiter, whether tabs
        # lead its lines, the command that reads it, and whether the shell fills it in.
        self._documents: list[tuple[str, bool, Command, bool]] = []
        self._open = 0  # brackets opened in this line and not closed yet

    def read(self) -> Reader:
        """Read the whole line; its commands are then in ``commands``."""
        text = self.text
        while self.at < len(text):
            character = text[self.at]
            if character in " \t":
                self._end_word()
                self.at += 1
            elif character == "\n":
                self._end_command()
                self.at += 1
                self._read_documents()
            elif character == "(" and self._bracket():
                pass  # arithmetic, which is read where it stands
            elif character in ";|(":
                around = text[max(self.at - 1, 0) : self.at] + text[self.at + 1 : self.at + 2]
                self._end_command(apart=character == "|" and "|" not in around)
                self._open += int(character == "(")
                self.at += 1
            elif character == ")":
                self._end_command()
                self.at += 1
                if self.closes and not self._open:
                    break  # the end of the substitution that this line is
                self._open = max(self._open - 1, 0)
            elif text.startswith("\\\n", self.at):
                self.at += 2  # the line goes on
            elif character == "#" and self._word is None:
                self._skip_comment()
            elif character == "&":
                self._ampersand()
            elif character in "<>":
                self._redirection()
            else:
                self._add(self._piece())
        self._end_command()
        self.commands = [c for c in self.commands if c.words or c.stdin or c.nested]
        return self

    def _add(self, piece: str | None) -> None:
        """Add a piece to the word being read; None adds nothing and starts no word."""
        if piece is None:
            return
        if self._word is None:
            self._word = []
        self._word.append(piece)

    def _bracket(self) -> bool:
        """Read a ``(`` that opens no subshell, and say whether it is read to its end.

        ``name=(…)`` sets an array, whose words this check does not follow. ``(( … ))`` is
        arithmetic for most shells and a subshell in a subshell for the others, so it is
        read as a line that the command holds, apart from the line around it.
        """
        word = None if self._word is None else "".join(self._word)
        if word is not None and ARRAY.fullmatch(word):
            self._add(UNREAD)  # the variable holds several words from here on
            return False
        if not self.text.startswith("((", self.at) or (word is not None and word not in KEYWORDS):
            return False
        start = self.at
        inner = self._balanced(start + 2, "(", ")")
        if not self.text.startswith(")", self.at):
            self.at = start  # a subshell in a subshell, as in ((a); b)
            return False
        self.at += 1
        self._end_word()
        self._held(inner)
        self._add(UNREAD)
        return True

    def _piece(self) -> str | None:
        """The next piece of a word, as the shell reads it; None when it adds nothing."""
        text, character = self.text, self.text[self.at]
        self._quoted = self._quoted or character in "\\'\""
        if character == "\\":
            self.at += 2
            return text[self.at - 1 : self.at]
        if character == "'":
            return self._until("'", self.at + 1)
        if character == '"':
            return self._double_quoted()
        if character == "`":
            return self._spread(self._held(self._until("`", self.at + 1)), bare=True)
        if character == "$":
            return self._dollar()
        braces = BRACES.match(text, self.at) if character == "{" else None
        if braces:
            self.at = braces.end()
            return UNREAD  # the shell writes several words here
        self.at += 1
        return character

    def _until(self, closer: str, start: int) -> str:
        end = self.text.find(closer, start)
        if end < 0:
            end = len(self.text)
        self.at = end + 1
        return self.text[start:end]

    def _substitution(self, start: int) -> str:
        """Read the command line of a ``$(`` in place, up to the bracket that closes it."""
        if self.level >= MAX_DEPTH:
            self.too_deep = True
            self._balanced(start, "(", ")")
            return UNREAD
        inner = Reader(self.text, self.variables, start=start, level=self.level + 1, closes=True)
        self.at = inner.read().at
        return self._nest(inner)

    def _held(self, text: str) -> str:
        """Read a command line that the line holds as text, as between backticks."""
        if self.level >= MAX_DEPTH:
            self.too_deep = True
            return UNREAD
        return self._nest(Reader(text, self.variables, level=self.level + 1).read())

    def _nest(self, inner: Reader) -> str:
        """Keep a line that the command holds, and give what it prints where that is read."""
        command = self.commands[-1]
        command.nested.append(inner)
        if not command.words:
            command.level = self._open
        self.too_deep = self.too_deep or inner.too_deep
        (only,) = inner.commands if len(inner.commands) == 1 else [Command()]
        if only.words == ["cat"] and len(only.stdin) == 1:
            return only.stdin[0]  # "$(cat <<'EOF' … EOF)": the text of the document
        return UNREAD

    def _double_quoted(self) -> str:
        self.at += 1
        value = self._filled('"')
        self.at += 1
        return value

    def _filled(self, closer: str) -> str:
        """Read text that the shell fills in and does not split, up to ``closer``.

        This is what double quotes hold and, with no ``closer``, a here-document whose
        delimiter is not quoted: quotes mean nothing in it, and ``$``, a backtick and a
        backslash do.
        """
        text, pieces = self.text, []
        while self.at < len(text) and text[self.at] != closer:
            character = text[self.at]
            if character == "\\":
                escaped = text[self.at + 1 : self.at + 2]
                self.at += 2
                if escaped != "\n":
                    pieces.append(escaped if escaped in "$`\\" + closer else "\\" + escaped)
            elif character == "`":
                pieces.append(self._held(self._until("`", self.at + 1)))
            elif character == "$":
                pieces.append(self._dollar(bare=False) or "")  # in quotes it is never None
            else:
                pieces.append(character)
                self.at += 1
        return "".join(pieces)

    def _dollar(self, *, bare: bool = True) -> str | None:
        """What follows a ``$``: a substitution, a variable, or the character itself.

        ``bare`` says that the ``$`` stands outside quotes, where ``$'…'`` is a quoted
        string and the shell splits the value of a variable into words.
        """
        text, start = self.text, self.at + 1
        opener = text[start : start + 1]
        if opener == "(":
            return self._spread(self._substitution(start + 1), bare)
        if opener == "{":
            inner = self._balanced(start + 1, "{", "}")
            if NAME.fullmatch(inner):
                return self._spread(self.variables.get(inner, UNREAD), bare)
            self._held(inner)  # ${name:-$(command)}: read what it holds
            return UNREAD
        if opener == "'" and bare:
            self._quoted = True
            return self._ansi_quoted(start + 1)
        name = NAME.match(text, start)
        if name:
            self.at = name.end()
            return self._spread(self.variables.get(name.group(), UNREAD), bare)
        if opener and opener in "?!$#@*-0123456789":
            self.at = start + 1
            return UNREAD
        self.at = start
        return "$"

    def _spread(self, value: str, bare: bool) -> str | None:
        """Add what the shell fills in for a variable or a substitution, where it is read.

        Outside quotes (``bare``) the shell splits it into words: the words before the last
        one are added to the command here, and the last one is given to go on with; None
        says that nothing is left to add. A value is not split where it is assigned or
        where a redirection reads it. (``zsh`` does not split the value of a variable, and
        then it runs the one long word, which names no command that is refused.)
        """
        words = [word for word in BLANKS.split(value) if word]
        if not bare or words == [value] or self._role or self._assigning():
            return value
        if value != value.lstrip(IFS):
            self._end_word()
        for word in words[:-1]:
            self._add(word)
            self._end_word()
        if words and value == value.rstrip(IFS):
            return words[-1]
        if words:
            self._add(words[-1])
        if value != value.rstrip(IFS):
            self._end_word()
        return None

    def _assigning(self) -> bool:
        """Whether the word being read sets a variable, as in ``B=$A`` and ``export B=$A``."""
        if self._word is None or not ASSIGNMENT.fullmatch("".join(self._word)):
            return False
        before = [word for word in self.commands[-1].words if word not in KEYWORDS]
        declares = bool(before) and before[0] in DECLARATIONS
        return declares or all(ASSIGNMENT.fullmatch(word) for word in before)

    def _ansi_quoted(self, start: int) -> str:
        text, pieces, at = self.text, [], start
        while at < len(text) and text[at] != "'":
            if text[at] == "\\":
                at += 1
            pieces.append(text[at : at + 1])
            at += 1
        self.at = at + 1
        return "".join(pieces)

    def _balanced(self, start: int, opener: str, closer: str) -> str:
        """The text up to the bracket that closes the one before ``start``."""
        text, depth, at = self.text, 1, start
        while at < len(text):
            character = text[at]
            if character == "\\":
                at += 1
            elif character in "'\"":
                at = self._past_quoted(at) - 1
            elif character == opener:
                depth += 1
            elif character == closer:
                depth -= 1
                if depth == 0:
                    break
            at += 1
        self.at = at + 1
        return text[start:at]

    def _past_quoted(self, start: int) -> int:
        text, quote, at = self.text, self.text[start], start + 1
        while at < len(text) and text[at] != quote:
            at += 2 if text[at] == "\\" and quote == '"' else 1
        return at + 1

    def _skip_comment(self) -> None:
        end = self.text.find("\n", self.at)
        self.at = len(self.text) if end < 0 else end

    def _ampersand(self) -> None:
        if self.text.startswith("&>", self.at):  # both streams to a file
            self._end_word()
            self.at += 1
            self._redirection()
        else:
            around = self.text[max(self.at - 1, 0) : self.at] + self.text[self.at + 1 : self.at + 2]
            self._end_command(apart="&" not in around and "|" not in around)
            self.at += 1

    def _redirection(self) -> None:
        if self._word is not None and not self._quoted and "".join(self._word).isdigit():
            self._word = None  # the number of the stream, as in 2>
        else:
            self._end_word()
        operator = REDIRECTION.match(self.text, self.at)
        kind = operator.group() if operator else self.text[self.at]
        self.at += len(kind)
        if kind in ("<", ">") and self.text.startswith("(", self.at):
            self._substitution(self.at + 1)  # <(command): the word is a file that the shell makes
            self._add(UNREAD)
        else:
            roles = {"<<": "document", "<<-": "document-", "<<<": "string"}
            self._role = roles.get(kind, "target")

    def _end_word(self) -> None:
        if self._word is None:
            return
        word, self._word = "".join(self._word), None
        role, self._role = self._role, ""
        quoted, self._quoted = self._quoted, False
        command = self.commands[-1]
        if not role:
            if not command.words:
                command.level = self._open
            command.words.append(word)
        elif role == "string":
            command.stdin.append(word)
        elif role.startswith("document"):
            self._documents.append((word, role.endswith("-"), command, not quoted))
        # the file of any other redirection is not a word of the command

    def _end_command(self, *, apart: bool = False) -> None:
        """End the command being read; ``apart`` says that a pipe or a ``&`` ends it."""
        self._end_word()
        self._role = ""
        command = self.commands[-1]
        command.apart = command.apart or apart
        announced = any(command is document[2] for document in self._documents)
        if command.words or command.stdin or command.nested or announced:
            self._assign(command.words)
            self.commands.append(Command(apart=apart))

    def _assign(self, words: list[str]) -> None:
        """Remember the variables that a command made of assignments sets.

        A variable has a value here only while the line sets it once and nothing else may
        have set it. A second value, a word of another command that names it (``read name``,
        ``for name in``, ``env name=value``) or a command that runs text in this shell
        (``eval``, ``source``) leaves it unread from there on. The text that a shell or
        ``eval`` is given to run names nothing here: it is read as a line of its own.
        """
        start = 0
        while start < len(words) and words[start] in KEYWORDS:
            start += 1
        if words[start : start + 1] and words[start] in DECLARATIONS:
            start += 1
            while start < len(words) and words[start].startswith("-"):
                start += 1
        pairs = [pair for pair in map(ASSIGNMENT.fullmatch, words[start:]) if pair]
        if pairs and len(pairs) == len(words) - start:
            for pair in pairs:
                name, added, value = pair.groups()
                once = not added and self.variables.get(name, value) == value
                self.variables[name] = value if once and len(value) <= MAX_VALUE else UNREAD
            return
        texts = [at for at, _ in _programs(words) if _name(words[at]) in SHELLS | RUNS_HERE]
        if any(_name(words[at]) in RUNS_HERE for at in texts):
            self.variables = dict.fromkeys(self.variables, UNREAD)
        for word in words[: min(texts, default=len(words))]:
            named = ASSIGNMENT.fullmatch(word)
            if named or word in self.variables:
                self.variables[named.group(1) if named else word] = UNREAD

    def _read_documents(self) -> None:
        """Take the lines of the here-documents that the line just ended announced."""
        text = self.text
        for delimiter, strip_tabs, command, filled in self._documents:
            lines = []
            while self.at < len(text):
                end = text.find("\n", self.at)
                end = len(text) if end < 0 else end
                line = text[self.at : end]
                body = line.lstrip("\t") if strip_tabs else line
                if self.closes and delimiter and body.startswith(delimiter + ")"):
                    # Some shells end the document here, and the substitution with it.
                    self.at = end - len(body) + len(delimiter)
                    break
                self.at = min(end + 1, len(text))
                if body == delimiter:
                    break
                lines.append(line)
            document = "\n".join(lines)
            command.stdin.append(self._document(document, command) if filled else document)
        self._documents = []

    def _document(self, text: str, command: Command) -> str:
        """Fill in a here-document as the shell does, and keep what it runs for that."""
        inner = Reader(text, self.variables, level=self.level)
        value = inner._filled("")
        command.nested.extend(inner.commands[0].nested)
        self.too_deep = self.too_deep or inner.too_deep
        return value


class GitQuery(Protocol):
    """A question to git about a repository, which changes nothing in it."""

    def __call__(self, directory: str, *arguments: str) -> str | None:
        """Give the output of ``git -C directory arguments``, or None when git fails."""


def ask_git(directory: str, *arguments: str) -> str | None:
    """Ask git about the repository of a directory.

    Parameters
    ----------
    directory : str
        A directory of the repository.
    *arguments : str
        A git command that only reads, such as ``symbolic-ref --short HEAD``.

    Returns
    -------
    str or None
        What git printed, without the space around it, or None when git reported a
        failure or could not be run.
    """
    command = ["git", "-C", directory, *arguments]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None  # git is missing or slow, or a word cannot be given to a program
    return done.stdout.strip() if done.returncode == 0 else None


def _shown(text: str) -> str:
    """A reason as it is shown: an unread part of a word is written as ``$…``."""
    return text.replace(UNREAD, "$…")


def _maintainer(what: str) -> str:
    return _shown(
        f"Refused: {what}. Only a maintainer does this (AGENTS.md, 'What only a maintainer "
        "does'). Stop here and say what is ready; the maintainer can run the command at the "
        "prompt with `! `."
    )


def _outside(what: str, known: str) -> str:
    return _shown(
        f"Refused: {what} writes to GitHub, and this check lets through only the writes that "
        f"it knows as an agent's ({known}). Use the command of `gh` for it if it has one. "
        "Otherwise stop here and say what is ready; the maintainer can run the command at "
        "the prompt with `! `."
    )


def _unclear(what: str, instead: str) -> str:
    return _shown(f"Refused: {what}, so it cannot be checked. {instead}.")


def _unsaid() -> str:
    return _unclear(
        "this push does not say in words where it goes",
        "Write the branch out, as in `git push origin feat/name` (`HEAD` stands for the "
        "branch that is checked out)",
    )


def _unnamed(program: str) -> str:
    return _unclear(
        f"this command of `{program}` does not say in words which command it runs",
        "Write the command out",
    )


def _name(word: str, *, pinned: bool = False) -> str:
    """The name of a program, without the folder that it is in.

    With ``pinned`` the word may name a tool with its version, as ``uvx twine==7.0.0`` does.
    """
    name = os.path.basename(word)
    return PINNED.split(name, maxsplit=1)[0] if pinned else name


def _programs(words: list[str]) -> Iterator[tuple[int, bool]]:
    """Where the programs of a command start in its words, and whether another runs each.

    The first is the program that the shell runs. Behind a program that runs another one,
    as in ``timeout 60 git push``, each later word that names a program read by this check
    is given as well, since the options of the first are not known here.
    """
    start = 0
    while start < len(words):
        if words[start] == "function":
            start += 1  # `function name { … }`: the name follows, and then the body
        elif words[start] not in KEYWORDS and not ASSIGNMENT.fullmatch(words[start]):
            break
        start += 1
    if start >= len(words):
        return
    yield start, False
    name = _name(words[start])
    if name not in WRAPPERS and not PYTHON.fullmatch(name):
        return
    here = name in IN_SHELL  # whether a builtin behind the wrappers so far runs in this shell
    for at in range(start + 1, len(words)):
        name = _name(words[at], pinned=True)
        if (name in CHECKED and name not in MOVES) or (here and name in BUILTINS):
            yield at, True
        here = here and (name in IN_SHELL or words[at].startswith("-"))


def _configures(rest: list[str]) -> bool:
    """Whether ``git config`` with these words changes a setting."""
    names = [word for word in rest if not word.startswith("-")]
    if names[:1] and names[0] in CONFIG_SHOWN:
        return False
    if CONFIG_WRITTEN.intersection(rest) or (names[:1] and names[0] in CONFIG_CHANGED):
        return True
    return not CONFIG_READ.intersection(rest) and len(names) != 1


def _reconfigures(command: str, rest: list[str]) -> bool:
    """Whether a git command changes where a push that names no branch goes."""
    if command == "config":
        return _configures(rest)
    if command == "remote":
        return bool(REMOTE_CHANGED.intersection(rest))
    return command == "symbolic-ref" and len([w for w in rest if not w.startswith("-")]) > 1


def _only_help(arguments: list[str]) -> bool:
    """Whether a command does nothing but show its help: ``--help`` is its one option."""
    return [word for word in arguments if word.startswith("-")] == ["--help"]


def _long(option: str, names: Iterable[str]) -> str:
    """The long option, among some, that git takes a shortened one for."""
    if option.startswith("--") and len(option) > 2:
        for name in sorted(names):
            if name.startswith(option):
                return name
    return option


def _options(
    arguments: Iterable[str], valued: frozenset[str], valued_letters: str
) -> tuple[dict[str, list[str]], list[str]]:
    """The options of a command, named without their dashes, and its other words.

    ``valued`` and ``valued_letters`` name the options that take a value. Any other is a
    switch, whose value is ``""`` unless one is attached to it with ``=``.
    """
    options: dict[str, list[str]] = {}
    others: list[str] = []
    words = iter(arguments)
    for word in words:
        if word == "--":
            others.extend(words)
        elif word.startswith("--"):
            name, attached, value = word[2:].partition("=")
            if not attached and name in valued:
                value = next(words, "")
            options.setdefault(name, []).append(value)
        elif word.startswith("-") and len(word) > 1:
            for at, letter in enumerate(word[1:], start=2):
                rest = word[at:]
                if letter in valued_letters:
                    options.setdefault(letter, []).append(rest.lstrip("=") or next(words, ""))
                    break
                options.setdefault(letter, []).append(rest[1:] if rest.startswith("=") else "")
                if rest.startswith("="):
                    break
        else:
            others.append(word)
    return options, others


def _commands(arguments: list[str]) -> Iterator[tuple[str, list[str], bool]]:
    """The words that may be the next command of a program such as ``gh``.

    A flag written before a command takes the next word as its value or not, which the
    command decides, so each word that may be the command is given, with the other words
    and with whether it is surely the command: no flag before it could take it.
    """
    for at, word in enumerate(arguments):
        if word == "--":
            return
        if word.startswith("-"):
            continue
        sure = at == 0 or not arguments[at - 1].startswith("-") or "=" in arguments[at - 1]
        yield word, arguments[:at] + arguments[at + 1 :], sure
        if sure:
            return


def _script(arguments: list[str]) -> list[str]:
    """The command line that a shell is given with ``-c``, if it is given one."""
    words = iter(arguments)
    given = False
    for word in words:
        if word in ("-", "--"):
            break
        if word in SHELL_VALUED:
            next(words, None)
        elif word[:1] in ("-", "+") and not word.startswith("--"):
            given = given or (word[0] == "-" and "c" in word)
            for _ in range(word.lower().count("o")):
                next(words, None)  # -o and -O take the name of an option of the shell
        elif not word.startswith("-"):
            return [word] if given else []
    return list(words)[:1] if given else []


def _checks_out(arguments: list[str]) -> bool:
    """Whether a command of ``gh`` checks out the branch of a pull request."""
    for group, rest, _ in _commands(arguments):
        actions = [action for action, _, _ in _commands(rest)]
        if group == "co" or (group == "pr" and {"checkout", "co"}.intersection(actions)):
            return True
    return False


def _gh(arguments: list[str]) -> str | None:
    """Why a command of ``gh`` is refused, if it is."""
    for group, rest, sure in _commands(arguments):
        if UNREAD in group:
            reason = _unnamed("gh") if sure else None
        elif group == "api":
            reason = _gh_api(rest)
        else:
            reason = _gh_group(group, rest, sure)
        if reason:
            return reason
    return None


def _gh_group(group: str, arguments: list[str], sure: bool) -> str | None:
    """Why a command of one of the groups of ``gh``, such as ``pr``, is refused, if it is."""
    for action, rest, certain in _commands(arguments):
        if UNREAD in action:
            reason = _unnamed("gh") if sure and certain and group in GH_GUARDED else None
        else:
            reason = _gh_command(group, action, rest)
        if reason:
            return reason
    return None


def _gh_command(group: str, action: str, rest: list[str]) -> str | None:
    """Why one command of ``gh`` is refused, if it is; ``rest`` holds its other words."""
    what = GH_REFUSED.get((group, action))
    if what:
        return _maintainer(f"`gh {group} {action}` {what}")
    changes = GH_NESTED.get((group, action), frozenset())
    for third, _, sure in _commands(rest) if changes else ():
        if sure and UNREAD in third:
            return _unnamed("gh")
        if third in changes or (sure and third not in GH_SHOWN):
            return _maintainer(f"`gh {group} {action} {third}` changes the repository's settings")
    if (group, action) == ("repo", "sync"):
        _, repositories = _options(rest, REPO_SYNC_VALUED, "bs")
        if repositories:  # without one it brings the local repository up to date
            return _maintainer(
                "`gh repo sync <repository>` rewrites a branch of that repository on GitHub, "
                "`main` unless another is named"
            )
    if (group, action) == ("pr", "review"):
        options, _ = _options(rest, PR_REVIEW_VALUED, "bFR")
        if "approve" in options or "a" in options:
            return _maintainer("`gh pr review --approve` approves a pull request")
    if (group, action) == ("auth", "status"):
        options, _ = _options(rest, AUTH_STATUS_VALUED, "h")
        shown = options.get("show-token", []) + options.get("t", [])
        if any(value.lower() not in NOT_SET for value in shown):
            return _maintainer("`gh auth status --show-token` prints the token of the account")
    if group == "release" and action in ("create", "new"):
        options, _ = _options(rest, RELEASE_VALUED, "tnFR")
        draft = options.get("draft", []) + options.get("d", [])
        if not draft or draft[-1].lower() in NOT_SET:
            return _maintainer(
                f"`gh release {action}` without `--draft` publishes a release (an agent "
                "prepares the draft)"
            )
    return None


def _gh_api(arguments: list[str]) -> str | None:
    """Why a call of the GitHub API is refused, if it is: it may read, and write little."""
    options, others = _options(arguments, API_VALUED, "XHfFqtp")
    fields = [value for name in ("field", "F", "raw-field", "f") for value in options.get(name, [])]
    methods = [value.upper() for name in ("method", "X") for value in options.get(name, [])]
    if not methods:
        methods = ["POST" if fields or "input" in options else "GET"]
    writes = [method for method in methods if method not in ("GET", "HEAD")]
    if not writes:
        return None
    endpoint = others[0] if others else ""
    path = endpoint.replace("https://api.github.com/", "").lstrip("/").partition("?")[0]
    path = path.rstrip("/")
    if path == "graphql":
        return _graphql(fields)
    filled = API_PART.sub("0", path)
    repository = API_REPOSITORY.fullmatch(filled)
    rest = repository.group("rest") if repository else ""
    read = UNREAD not in filled + "".join(writes)
    if read and any(pattern.fullmatch(rest) for pattern in API_WRITES):
        return None
    if UNREAD in path + "".join(writes):
        return _unclear(
            f"`gh api` with `{writes[-1]} {endpoint}` leaves its method or its path to the shell",
            "Write them out (`repos/{owner}/{repo}/…` stands for this repository)",
        )
    return _outside(
        f"`gh api` with `{writes[-1]} {endpoint}`",
        "issues, milestones, labels, pull requests short of a merge or an approval, runs of "
        "workflows",
    )


def _graphql(fields: list[str]) -> str | None:
    """Why a GraphQL call is refused, if it is: queries pass, and few mutations."""
    queries = [value[len("query=") :] for value in fields if value.startswith("query=")]
    carried = len(queries) == 1 and not queries[0].startswith("@")
    query = GRAPHQL_TEXT.sub(_emptied, queries[0]) if carried else ""
    mutates = GRAPHQL_MUTATION.search(query) is not None
    asks = query.lstrip().startswith(("query", "{"))
    if not carried or (UNREAD in query and (mutates or not asks)):
        return _unclear(
            "this GraphQL call does not carry its whole query on the command line",
            "Pass it as `-f query='…'`, and what changes in it as variables (`-f name=value`)",
        )
    if not mutates:
        return None
    names = GRAPHQL_FIELD.findall(query.replace(",", " "))  # a comma is space in GraphQL
    other = [name for name in names if name not in GRAPHQL_WRITES]
    if names and not other and '"' not in query:
        return None
    shown = other[0] if other else "one that this check cannot read"
    return _outside(
        f"the GraphQL mutation `{shown}`",
        "issues, labels, pull requests short of a merge or an approval",
    )


def _emptied(text: re.Match[str]) -> str:
    """What is left of a string or a comment of a GraphQL document: it names no field."""
    return " " if text.group().startswith('"') else ""


def _named(reference: str) -> tuple[str, str]:
    """The kind of a reference of a push and its name.

    The kind is ``heads`` for a branch and ``tags`` for a tag when the reference says so,
    as in ``refs/heads/main`` and ``tags/v1.0``, ``refs`` for another full reference, and
    ``""`` for a bare name, which git looks up.
    """
    short = reference[len("refs/") :] if reference.startswith("refs/") else reference
    for kind in ("heads", "tags"):
        if short.startswith(kind + "/"):
            return kind, short[len(kind) + 1 :]
    return ("refs" if short != reference else ""), reference


def _moved(directory: str | None, arguments: list[str]) -> str | None:
    """The directory after ``cd``, or None when the line does not say it."""
    targets = [word for word in arguments if not word.startswith("-")]
    if directory is None or len(targets) != 1 or len(targets) != len(arguments):
        return None
    return _joined(directory, targets[0])


def _joined(directory: str | None, target: str) -> str | None:
    if directory is None or UNREAD in target:
        return None
    try:
        return os.path.normpath(os.path.join(directory, os.path.expanduser(target)))
    except ValueError:
        return None  # a name that the system does not take


class Check:
    """The commands of one line, checked in the order in which they run.

    Parameters
    ----------
    git : GitQuery
        Answers questions about the repository, such as the branch that is checked out.
    directory : str or None
        Where the line starts, or None when that is not known.
    depth : int, optional
        How many lines this one is nested in.
    """

    def __init__(self, git: GitQuery, directory: str | None, depth: int = 0) -> None:
        self.git = git
        self.directory = directory
        self.depth = depth
        # The branch that the line leaves checked out, for each repository where it checks
        # one out (None stands for a place that the line does not say).
        self.heads: dict[str | None, str] = {}
        self.unsettled = False  # whether the line changed where a push that names no branch goes
        self.tags: set[str] = set()  # the tags that the line creates before a push
        self.variables: dict[str, str] = {}

    def line(self, text: str) -> str | None:
        """Give the reason why a command line is refused, or None when it passes."""
        return self._read(Reader(text, self.variables).read())

    def _read(self, reader: Reader) -> str | None:
        if reader.too_deep:
            return _unclear("the command nests others deeper than this check reads", "Split it")
        self.variables = reader.variables
        around: list[str | None] = []  # the directories of the shells around a subshell
        for command in reader.commands:
            while len(around) > command.level:
                self.directory = around.pop()  # the subshell ended, and its directory with it
            while len(around) < command.level:
                around.append(self.directory)
            for nested in command.nested:  # the shell runs them before the command itself
                reason = self._within(nested)
                if reason:
                    return reason
            reason = self._command(command)
            if reason:
                return reason
        self.directory = around[0] if around else self.directory
        return None

    def _within(self, reader: Reader, *, here: bool = False) -> str | None:
        """Check a line that this one holds: a substitution, the text given to a shell.

        With ``here`` the line runs in this shell, as with ``eval``, and its directory stays.
        """
        if self.depth >= MAX_DEPTH:
            return _unclear("the command nests others deeper than this check reads", "Split it")
        inner = Check(self.git, self.directory, self.depth + 1)
        inner.heads, inner.tags, inner.variables = self.heads, self.tags, self.variables
        inner.unsettled = self.unsettled
        reason = inner._read(reader)
        self.unsettled = inner.unsettled  # what a line in there changed stays changed
        if here:
            self.directory = inner.directory
        return reason

    def _inner(self, text: str, *, here: bool = False) -> str | None:
        return self._within(Reader(text, self.variables).read(), here=here)

    def _command(self, command: Command) -> str | None:
        words = command.words
        programs = list(_programs(words))
        declares = any(_name(words[at]) in DECLARATIONS for at, _ in programs)
        if (declares or not programs) and any(word.startswith(ELSEWHERE) for word in words):
            self.directory = None  # git then works in a place that this check does not follow
        for at, wrapped in programs:
            reason = self._program(command, at, wrapped)
            if reason:
                return reason
        return None

    def _program(self, command: Command, at: int, wrapped: bool) -> str | None:
        """Check one program of a command, which starts at one of its words."""
        before, arguments = command.words[:at], command.words[at + 1 :]
        name = _name(command.words[at], pinned=wrapped)
        if wrapped and APPENDS.intersection(map(_name, before)):
            arguments = [*arguments, UNREAD]  # with the words that the wrapper reads elsewhere
        if name in SHELLS:
            return self._shell(arguments, command.stdin)
        if name == "eval":
            start = self.directory
            reason = self._inner(" ".join(arguments), here=True)
            if (wrapped or command.apart) and self.directory != start:
                self.directory = None  # it moved, in a shell that may not be this one
            return reason
        if name in ("git", "gh") and _only_help(arguments):
            return None
        if name == "git":
            elsewhere = any(word.startswith((*ELSEWHERE, *CHDIR)) for word in before)
            return self._git(arguments, None if elsewhere else self.directory)
        if name == "gh":
            if _checks_out(arguments):
                self._switched(UNREAD, self.directory)
            return _gh(arguments)
        sends = {"uv": "publish", "twine": "upload"}.get(name)
        if sends and any(word == sends for word, _, _ in _commands(arguments)):
            return _maintainer(
                f"`{name} {sends}` publishes the package (an agent prepares a release, and it "
                "is published once a maintainer approves it)"
            )
        if name in MOVES:
            followed = name == "cd" and not wrapped and not command.apart
            self.directory = _moved(self.directory, arguments) if followed else None
        return None

    def _shell(self, arguments: list[str], stdin: list[str]) -> str | None:
        """Check what a shell is given to run: its ``-c`` text and what it reads."""
        for text in [*stdin, *_script(arguments)]:
            reason = self._inner(text)
            if reason:
                return reason
        return None

    def _git(self, arguments: list[str], directory: str | None) -> str | None:
        at, configured = 0, False
        while at < len(arguments) and arguments[at].startswith("-"):
            option = arguments[at]
            if option == "-C":
                directory = _joined(directory, "".join(arguments[at + 1 : at + 2]) or UNREAD)
            elif option.startswith(("--git-dir", "--work-tree")):
                directory = None
            elif option == "-c" or option.startswith("--config-env"):
                configured = True
            at += 2 if option in GIT_VALUED else 1
        command, rest = "".join(arguments[at : at + 1]), arguments[at + 1 :]
        if UNREAD in command:
            return _unnamed("git")
        if command == "push":
            return self._push(rest, directory, configured)
        if command.startswith("credential"):
            return _maintainer(f"`git {command}` reads or changes the logins that git keeps")
        self._noted(command, rest, directory)
        return None

    def _noted(self, command: str, rest: list[str], directory: str | None) -> None:
        """Note what a git command changes for the pushes that follow it on the line."""
        if command in ("switch", "checkout"):
            self._checked_out(command, rest, directory)
        elif command == "rebase":
            options, names = _options(rest, REBASE_VALUED, "sXx")
            first = 0 if "root" in options else 1  # git rebase <upstream> <branch>
            for name in names[first : first + 1]:  # the branch is checked out first
                self._switched(name, directory)
        elif command == "branch":
            options, names = _options(rest, BRANCH_VALUED, "u")
            if BRANCH_MOVED.intersection(options):
                self._switched(names[0] if len(names) == 1 else UNREAD, directory)
            if (BRANCH_MOVED | BRANCH_FOLLOWS).intersection(options):
                self.unsettled = True
        elif command == "tag":
            options, names = _options(rest, TAG_VALUED, "mFu")
            if names and not TAG_LISTED.intersection(options):
                self.tags.add(names[0])
        elif _reconfigures(command, rest):
            self.unsettled = True  # a push that names no branch no longer goes where git says now
            if command == "symbolic-ref":
                self._switched(UNREAD, directory)

    def _where(self, directory: str | None) -> str | None:
        """The repository of a directory, as git names it, or else the directory itself."""
        if directory is None:
            return None
        return self.git(directory, "rev-parse", "--show-toplevel") or directory

    def _switched(self, name: str, directory: str | None) -> None:
        """Note the branch that a command leaves checked out in a repository."""
        self.heads[self._where(directory)] = UNREAD if name.startswith(("-", "@{-")) else name

    def _checked_out(self, command: str, rest: list[str], directory: str | None) -> None:
        """Note the branch that ``git switch`` or ``git checkout`` leaves checked out."""
        cut = rest.index("--") if "--" in rest else len(rest)
        options, names = _options(rest[:cut], CHECKOUT_VALUED, "bBcC")
        if rest[cut + 1 :] or CHECKOUT_FILES.intersection(options):
            return  # files, not a branch
        created = [name for option in BRANCH_CREATED for name in options.get(option, [])]
        tracks = bool(CHECKOUT_TRACKS.intersection(options))
        detached = bool(CHECKOUT_DETACHED.intersection(options))
        if created:
            name = created[-1]
            if (names or tracks) and "no-track" not in options:
                self.unsettled = True  # the new branch may push to the one that it starts from
        elif detached:
            name = UNREAD  # on no branch
        elif tracks and len(names) == 1:  # the new branch takes the name of the remote one
            name = names[0].replace("refs/remotes/", "", 1).partition("/")[2] or UNREAD
        elif len(names) != 1:
            if command == "checkout":
                return  # files of another commit, or nothing at all: the branch stays
            name = UNREAD
        elif command == "checkout" and not self._is_branch(names[0], directory):
            name = names[0]
            known = UNREAD not in name and not name.startswith(("-", "@{-"))
            if directory is not None and known and not self._followed(name, directory):
                return  # a file, or a commit from which git pushes nothing: the branch stays
        else:
            name = names[0]
        self._switched(name, directory)

    def _exists(self, reference: str, directory: str | None) -> bool:
        """Whether git has a reference; one with an unread part is not asked for."""
        if directory is None or UNREAD in reference:
            return False
        return self.git(directory, "show-ref", "--verify", "--quiet", reference) is not None

    def _is_branch(self, name: str, directory: str | None) -> bool:
        return name in PROTECTED or self._exists(f"refs/heads/{name}", directory)

    def _followed(self, name: str, directory: str) -> bool:
        """Whether a remote has a branch of this name, which ``git checkout`` then follows."""
        pattern = f"refs/remotes/*/{name}"
        found = self.git(directory, "for-each-ref", "--count=1", "--format=%(refname)", pattern)
        return bool(found)

    def _push(self, arguments: list[str], directory: str | None, configured: bool) -> str | None:
        others: list[str] = []
        tags = True  # whether git may send tags along, where it is set to
        words = iter(arguments)
        for word in words:
            name = _long(word.partition("=")[0], PUSH_EVERYTHING | PUSH_TAGS | {NO_TAGS})
            if name in PUSH_EVERYTHING:
                return _maintainer(f"`git push {name}` pushes every branch, `main` among them")
            if name in PUSH_TAGS:
                return _maintainer(f"`git push {name}` pushes tags")
            tags = tags and name != NO_TAGS
            if not word.startswith("-"):
                others.append(word)
            elif word in PUSH_VALUED or (
                not word.startswith("--") and word.find("o") == len(word) - 1
            ):
                next(words, None)
        specs = others[1:]
        if not specs and UNREAD in "".join(others):
            return _unsaid()  # the one word may hold the remote and the branch
        if "tag" in specs:
            return _maintainer("`git push … tag <name>` pushes a tag")
        if specs:
            reasons = (self._refspec(spec, directory) for spec in specs)
            reason = next(filter(None, reasons), None)  # the first one that is refused
        else:
            reason = self._plain_push(directory, configured)
        return reason or self._set_up(directory, plain=not specs, tags=tags)

    def _plain_push(self, directory: str | None, configured: bool) -> str | None:
        """Check a push that names no branch: it goes where the checked-out branch goes."""
        instead = "Write the remote and the branch out, as in `git push origin feat/name`"
        head = self._head(directory)
        if directory is None or configured or self.unsettled or (head is None and self.heads):
            return _unclear(
                "this push does not say where it goes, and the line itself changes what that "
                "depends on (the branch, the folder or the configuration of git)",
                f"{instead}, or run the push in a call of its own",
            )
        if head is None:
            return _unclear(
                "this push does not say where it goes, and git does not say which branch is "
                f"checked out in `{directory}`",
                instead,
            )
        goes_to = f"{head}@{{push}}"
        upstream = head and self.git(
            directory, "rev-parse", "--abbrev-ref", "--symbolic-full-name", goes_to
        )
        if {head, (upstream or "").partition("/")[2]} & PROTECTED:
            return _maintainer("`git push` from this branch pushes to `main`")
        return None

    def _set_up(self, directory: str | None, *, plain: bool, tags: bool) -> str | None:
        """Why a push is refused for the way git is set up in its repository, if it is.

        ``plain`` says that the push names no branch, and ``tags`` that it does not turn
        off the sending of tags along with a branch.
        """
        if directory is None:
            return None  # the push names its branch, and git cannot be asked here
        found = self.git(directory, "config", "--get-regexp", PUSH_SETTINGS) or ""
        settings = dict(line.partition(" ")[::2] for line in found.splitlines())  # the last counts
        more = [
            f"{key} {value}".strip()
            for key, value in settings.items()
            if key.startswith("remote.") or (key, value) == ("push.default", "matching")
        ]
        if plain and more:
            return _unclear(
                "this push does not say where it goes, and git is set to send more than the "
                f"branch that is checked out (`{more[0]}`)",
                "Write the remote and the branch out, as in `git push origin feat/name`",
            )
        if tags and settings.get("push.followtags", "false").lower() not in GIT_FALSE:
            return _unclear(
                "this push may take tags with it, since git is set to send them along with a "
                "branch (`push.followTags`)",
                f"Add `{NO_TAGS}` to it",
            )
        return None

    def _head(self, directory: str | None) -> str | None:
        """The branch checked out where a command runs: "" for none, None when not known."""
        if directory is None or None in self.heads:
            return None  # the command, or a checkout before it, runs where the line does not say
        head = self.heads.get(self._where(directory))
        if head is not None:
            return None if UNREAD in head else head
        branch = self.git(directory, "symbolic-ref", "--quiet", "--short", "HEAD")
        if branch is None and self.git(directory, "rev-parse", "--git-dir") is None:
            return None  # not a repository, or not yet: the line itself may make it
        return branch or ""

    def _refspec(self, spec: str, directory: str | None) -> str | None:
        """Check one ``source:destination`` of a push."""
        source, colon, destination = spec.lstrip("+").partition(":")
        if colon and not source and not destination:
            return _maintainer(
                "`git push` of `:` pushes every branch that both sides have, `main` among them"
            )
        if not colon:
            destination = source
            # Alone, HEAD stands for the branch that is checked out. Where the file system
            # takes capitals and small letters as one, git reads `head` as HEAD too.
            if source.upper() == "HEAD" or source == "@":
                destination = self._head(directory) or UNREAD
        if not destination or UNREAD in destination or GLOB.search(destination):
            return _unsaid()
        kind, name = _named(destination)
        given, tag = _named(source)
        from_tag = bool(colon) and (
            given == "tags" or (not given and bool(tag) and self._is_tag(tag, directory))
        )
        if kind == "tags" or (not kind and (self._is_tag(name, directory) or from_tag)):
            return _maintainer(f"`git push` of `{spec}` pushes a tag")
        if kind in ("heads", "") and name in PROTECTED:
            return _maintainer(f"`git push` of `{spec}` pushes to `{name}`")
        return None

    def _is_tag(self, name: str, directory: str | None) -> bool:
        """Whether a bare name is a tag: git is asked, and without an answer its form decides."""
        if name in self.tags or self._exists(f"refs/tags/{name}", directory):
            return True
        is_branch = self._exists(f"refs/heads/{name}", directory)
        return not is_branch and bool(RELEASE_TAG.fullmatch(name))


def refusal(text: str, *, cwd: str | None = None, git: GitQuery = ask_git) -> str | None:
    """Give the reason why a shell command line is refused.

    Parameters
    ----------
    text : str
        The command line, as it would be given to the shell.
    cwd : str, optional
        The directory in which it would run. The current directory by default.
    git : GitQuery, optional
        Answers questions about the repository of a directory. By default it runs git.

    Returns
    -------
    str or None
        The reason, to show to the agent that wrote the command, or None when the command
        passes.
    """
    return Check(git, cwd or os.getcwd()).line(text)


def main(stdin: TextIO | None = None) -> int:
    """Run the hook on a tool call read as JSON, and give its exit status.

    Parameters
    ----------
    stdin : text stream, optional
        Where the call is read from. The standard input by default.

    Returns
    -------
    int
        0 when the command passes, 2 when it is refused; the reason is then on the
        standard error. A call that cannot be read is refused.
    """
    try:
        call = json.load(stdin or sys.stdin)
        command = call["tool_input"].get("command")
        if command is None and call.get("tool_name", "Bash") != "Bash":
            return 0  # a call that runs no shell command, such as a monitor of a socket
        reason = refusal(command, cwd=call.get("cwd"))
    except Exception as error:  # a check that fails must not let the command pass
        reason = f"Refused: the check for maintainer-only actions failed ({error!r})."
    if reason is None:
        return 0
    print(reason, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
