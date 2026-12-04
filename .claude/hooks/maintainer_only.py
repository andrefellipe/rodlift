#!/usr/bin/env python3
"""Refuse the shell commands that only a maintainer of the project runs.

This is a hook of Claude Code, set in ``.claude/settings.json`` to run before every call
of the tools that run a shell command (``Bash`` and ``Monitor``). It reads the call as
JSON on its standard input. When the command would merge or approve a pull request, push
to ``main``, push a tag, publish or change a release, approve a deployment, change the
settings of the repository or handle its credentials, the hook writes the reason to its
standard error and exits with status 2, which refuses the call. Every other command
passes, with status 0. The same list, in words, is in ``AGENTS.md`` under *What only a
maintainer does*.

It is a check against slips, not a security boundary. It reads the command line as it is
written, with its quotes, pipes, substitutions and wrappers, and it does not see what a
script or another program runs. The boundary is on GitHub: the ruleset of ``main`` and the
environment of the release.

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
    from collections.abc import Iterable
    from typing import TextIO

UNREAD = "\0"
"""Stands in a word for what the shell fills in when it runs: a variable, a substitution."""

PROTECTED = frozenset({"main"})
RELEASE_TAG = re.compile(r"v\d+\.\d+")
MAX_DEPTH = 8

NAME = re.compile(r"[A-Za-z_]\w*")
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)(\+?)=(.*)", re.DOTALL)
REDIRECTION = re.compile(r"<<<|<<-|<<|<&|<>|<|>>|>&|>\||>")
KEYWORDS = frozenset(
    {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "{", "}", "!", "coproc"}
)
DECLARATIONS = frozenset({"export", "local", "declare", "typeset", "readonly"})
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
MOVES = frozenset({"cd", "pushd", "popd"})
RUNS_HERE = frozenset({"eval", "source", "."})
CHECKED = SHELLS | MOVES | {"git", "gh", "eval"}
WRAPPERS = frozenset(
    {
        "builtin",
        "caffeinate",
        "command",
        "doas",
        "env",
        "exec",
        "flock",
        "gtimeout",
        "ionice",
        "nice",
        "nocorrect",
        "noglob",
        "nohup",
        "setsid",
        "stdbuf",
        "sudo",
        "time",
        "timeout",
        "uv",
        "watch",
        "xargs",
    }
)

GIT_VALUED = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"}
)
PUSH_VALUED = frozenset({"--repo", "--push-option", "--receive-pack", "--exec", "-o"})
PUSH_EVERYTHING = frozenset({"--all", "--branches", "--mirror"})
PUSH_TAGS = frozenset({"--tags", "--follow-tags"})
BRANCH_CREATED = frozenset({"-c", "-C", "-b", "-B", "--create", "--force-create", "--orphan"})
TAG_LISTED = frozenset({"-l", "--list", "-d", "--delete", "-v", "--verify"})
TAG_VALUED = frozenset({"-m", "-F", "-u", "--message", "--file", "--local-user", "--cleanup"})
CONFIG_READ = frozenset(
    {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list", "get", "list"}
)
BRANCH_MOVED = ("-u", "--set-upstream-to", "--unset-upstream", "-m", "-M", "--move")
REMOTE_CHANGED = frozenset({"add", "rename", "remove", "rm", "set-url", "set-branches"})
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
    ("ssh-key", "add"): "changes the keys of the account",
    ("ssh-key", "delete"): "changes the keys of the account",
    ("gpg-key", "add"): "changes the keys of the account",
    ("gpg-key", "delete"): "changes the keys of the account",
}
GH_NESTED = frozenset({("repo", "deploy-key"), ("repo", "autolink")})
GH_REPO = frozenset({"repo"})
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
        r"issues/\d+/(comments|labels(/[^/]+)?|assignees|lock|sub_issues?|reactions(/\d+)?)",
        r"issues/comments/\d+(/reactions(/\d+)?)?",
        r"milestones(/\d+)?",
        r"labels(/[^/]+)?",
        r"pulls(/\d+)?",
        r"pulls/\d+/(comments(/\d+/replies)?|requested_reviewers|update-branch)",
        r"pulls/comments/\d+(/reactions(/\d+)?)?",
        r"actions/runs/\d+/(rerun|rerun-failed-jobs|cancel|force-cancel)",
        r"actions/jobs/\d+/rerun",
        r"actions/workflows/[^/]+/dispatches",
        r"releases/generate-notes",  # gives the text of the notes and creates nothing
    )
)
GRAPHQL_MUTATION = re.compile(r"\bmutation\b")
GRAPHQL_FIELD = re.compile(r"\b(\w+)\s*\(\s*input\s*:")
GRAPHQL_WRITES = frozenset(
    {
        "addAssigneesToAssignable",
        "addComment",
        "addDiscussionComment",
        "addLabelsToLabelable",
        "addReaction",
        "addSubIssue",
        "closeIssue",
        "closePullRequest",
        "convertPullRequestToDraft",
        "createDiscussion",
        "createIssue",
        "createLabel",
        "deleteIssueComment",
        "deleteLabel",
        "markPullRequestReadyForReview",
        "minimizeComment",
        "pinIssue",
        "removeAssigneesFromAssignable",
        "removeLabelsFromLabelable",
        "removeReaction",
        "removeSubIssue",
        "reopenIssue",
        "reopenPullRequest",
        "requestReviews",
        "resolveReviewThread",
        "unminimizeComment",
        "unpinIssue",
        "unresolveReviewThread",
        "updateDiscussion",
        "updateDiscussionComment",
        "updateIssue",
        "updateIssueComment",
        "updateLabel",
        "updatePullRequest",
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
    command whose word it fills in.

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
        self._role = ""  # of the next word: "" an argument, or what a redirection makes it
        self._documents: list[tuple[str, bool, Command]] = []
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
        self.commands = [command for command in self.commands if command.words or command.stdin]
        return self

    def _add(self, piece: str) -> None:
        if self._word is None:
            self._word = []
        self._word.append(piece)

    def _piece(self) -> str:
        """The next piece of a word, as the shell reads it."""
        text, character = self.text, self.text[self.at]
        if character == "\\":
            self.at += 2
            return text[self.at - 1 : self.at]
        if character == "'":
            return self._until("'", self.at + 1)
        if character == '"':
            return self._double_quoted()
        if character == "`":
            return self._held(self._until("`", self.at + 1))
        if character == "$":
            return self._dollar()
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
        self.commands[-1].nested.append(inner)
        self.too_deep = self.too_deep or inner.too_deep
        return UNREAD

    def _double_quoted(self) -> str:
        text, pieces = self.text, []
        self.at += 1
        while self.at < len(text) and text[self.at] != '"':
            character = text[self.at]
            if character == "\\":
                escaped = text[self.at + 1 : self.at + 2]
                self.at += 2
                if escaped != "\n":
                    pieces.append(escaped if escaped in '"$`\\' else "\\" + escaped)
            elif character == "`":
                pieces.append(self._held(self._until("`", self.at + 1)))
            elif character == "$":
                pieces.append(self._dollar())
            else:
                pieces.append(character)
                self.at += 1
        self.at += 1
        return "".join(pieces)

    def _dollar(self) -> str:
        """What follows a ``$``: a substitution, a variable, or the character itself."""
        text, start = self.text, self.at + 1
        opener = text[start : start + 1]
        if opener == "(":
            return self._substitution(start + 1)
        if opener == "{":
            inner = self._balanced(start + 1, "{", "}")
            if NAME.fullmatch(inner):
                return self.variables.get(inner, UNREAD)
            return self._held(inner)  # ${name:-$(command)}: read what it holds
        if opener == "'":
            return self._ansi_quoted(start + 1)
        name = NAME.match(text, start)
        if name:
            self.at = name.end()
            return self.variables.get(name.group(), UNREAD)
        if opener and opener in "?!$#@*-0123456789":
            self.at = start + 1
            return UNREAD
        self.at = start
        return "$"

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
        if self._word is not None and "".join(self._word).isdigit():
            self._word = None  # the number of the stream, as in 2>
        else:
            self._end_word()
        operator = REDIRECTION.match(self.text, self.at)
        kind = operator.group() if operator else self.text[self.at]
        self.at += len(kind)
        if kind in ("<", ">") and self.text.startswith("(", self.at):
            self._add(self._substitution(self.at + 1))  # <(command)
        else:
            roles = {"<<": "document", "<<-": "document-", "<<<": "string"}
            self._role = roles.get(kind, "target")

    def _end_word(self) -> None:
        if self._word is None:
            return
        word, self._word = "".join(self._word), None
        role, self._role = self._role, ""
        command = self.commands[-1]
        if not role:
            if not command.words:
                command.level = self._open
            command.words.append(word)
        elif role == "string":
            command.stdin.append(word)
        elif role.startswith("document"):
            self._documents.append((word, role.endswith("-"), command))
        # the file of any other redirection is not a word of the command

    def _end_command(self, *, apart: bool = False) -> None:
        """End the command being read; ``apart`` says that a pipe or a ``&`` ends it."""
        self._end_word()
        self._role = ""
        command = self.commands[-1]
        command.apart = command.apart or apart
        if command.words or command.stdin or any(command is c for _, _, c in self._documents):
            self._assign(command.words)
            self.commands.append(Command(apart=apart))

    def _assign(self, words: list[str]) -> None:
        """Remember the variables that a command made of assignments sets.

        A variable has a value here only while the line sets it once and nothing else may
        have set it. A second value, a word of another command that names it (``read name``,
        ``for name in``, ``env name=value``) or a command that runs text in this shell
        (``eval``, ``source``) leaves it unread from there on.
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
                self.variables[name] = value if once else UNREAD
            return
        if RUNS_HERE.intersection(_program(words)[0][:1]):
            self.variables = dict.fromkeys(self.variables, UNREAD)
        for word in words:
            named = ASSIGNMENT.fullmatch(word)
            if named or word in self.variables:
                self.variables[named.group(1) if named else word] = UNREAD

    def _read_documents(self) -> None:
        """Take the lines of the here-documents that the line just ended announced."""
        text = self.text
        for delimiter, strip_tabs, command in self._documents:
            lines = []
            while self.at < len(text):
                end = text.find("\n", self.at)
                end = len(text) if end < 0 else end
                line = text[self.at : end]
                self.at = min(end + 1, len(text))
                if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                    break
                lines.append(line)
            command.stdin.append("\n".join(lines))
        self._documents = []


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
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _maintainer(what: str) -> str:
    return (
        f"Refused: {what}. Only a maintainer does this (AGENTS.md, 'What only a maintainer "
        "does'). Stop here and say what is ready; the maintainer can run the command at the "
        "prompt with `! `."
    )


def _unclear(what: str, instead: str) -> str:
    return f"Refused: {what}, so it cannot be checked. {instead}."


def _program(words: list[str]) -> tuple[list[str], bool]:
    """The words of a command from the program that it runs.

    Behind a program that runs another one, as in ``timeout 60 git push``, these are the
    words from the first program that this check reads, and the second value is True.
    """
    start = 0
    while start < len(words) and (words[start] in KEYWORDS or ASSIGNMENT.fullmatch(words[start])):
        start += 1
    words = words[start:]
    if words and os.path.basename(words[0]) in WRAPPERS:
        for at in range(1, len(words)):
            if os.path.basename(words[at]) in CHECKED:
                return words[at:], True
        return [], True
    return words, False


def _reconfigures(command: str, rest: list[str]) -> bool:
    """Whether a git command changes where a push that names no branch goes."""
    if command == "config":
        return not CONFIG_READ.intersection(rest)
    if command == "branch":
        return any(word.startswith(BRANCH_MOVED) for word in rest)
    if command == "remote":
        return bool(REMOTE_CHANGED.intersection(rest))
    return command == "symbolic-ref" and len([w for w in rest if not w.startswith("-")]) > 1


def _only_help(arguments: list[str]) -> bool:
    """Whether a command does nothing but show its help: ``--help`` is its one option."""
    return [word for word in arguments if word.startswith("-")] == ["--help"]


def _options(
    arguments: Iterable[str], valued: frozenset[str], valued_letters: str
) -> tuple[dict[str, list[str]], list[str]]:
    """The options of a command of ``gh`` and its other words.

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


def _gh(arguments: list[str]) -> str | None:
    """Why a command of ``gh`` is refused, if it is."""
    if not arguments or arguments[0].startswith("-"):
        return None
    group, rest = arguments[0], arguments[1:]
    if group == "api":
        return _gh_api(rest)
    _, others = _options(rest, GH_REPO, "R")
    action = others[0] if others else ""
    what = GH_REFUSED.get((group, action))
    if what:
        return _maintainer(f"`gh {group} {action}` {what}")
    if (group, action) in GH_NESTED and others[1:2] not in ([], ["list"], ["view"]):
        return _maintainer(f"`gh {group} {action} {others[1]}` changes the repository's settings")
    if (group, action) == ("pr", "review"):
        options, _ = _options(rest, PR_REVIEW_VALUED, "bFR")
        if "approve" in options or "a" in options:
            return _maintainer("`gh pr review --approve` approves a pull request")
    if (group, action) == ("release", "create"):
        options, _ = _options(rest, RELEASE_VALUED, "tnFR")
        draft = options.get("draft", []) + options.get("d", [])
        if not draft or draft[-1].lower() in NOT_SET:
            return _maintainer(
                "`gh release create` without `--draft` publishes a release (an agent prepares "
                "the draft)"
            )
    return None


def _gh_api(arguments: list[str]) -> str | None:
    """Why a call of the GitHub API is refused, if it is: it may read, and write little."""
    options, others = _options(arguments, API_VALUED, "XHfFqtp")
    fields = [value for name in ("field", "F", "raw-field", "f") for value in options.get(name, [])]
    method = "".join((options.get("method", []) + options.get("X", []))[-1:]).upper()
    if not method:
        method = "POST" if fields or "input" in options else "GET"
    if method in ("GET", "HEAD"):
        return None
    endpoint = others[0] if others else ""
    path = endpoint.replace("https://api.github.com/", "").lstrip("/").partition("?")[0]
    if path == "graphql":
        return _graphql(fields)
    repository = API_REPOSITORY.fullmatch(path.replace(UNREAD, "0"))
    rest = repository.group("rest") if repository else ""
    if UNREAD not in method and any(pattern.fullmatch(rest) for pattern in API_WRITES):
        return None
    shown = f"{method} {endpoint}".replace(UNREAD, "$…")
    return _maintainer(
        f"`gh api` with `{shown}` writes to GitHub outside what an agent writes there (issues, "
        "milestones, labels, the text and comments of pull requests, a workflow run again)"
    )


def _graphql(fields: list[str]) -> str | None:
    """Why a GraphQL call is refused, if it is: queries pass, and few mutations."""
    queries = [value[len("query=") :] for value in fields if value.startswith("query=")]
    if len(queries) != 1 or queries[0].startswith("@"):
        return _unclear(
            "this GraphQL call does not carry its query on the command line",
            "Pass it as `-f query='…'`",
        )
    if not GRAPHQL_MUTATION.search(queries[0]):
        return None
    names = GRAPHQL_FIELD.findall(queries[0])
    other = [name for name in names if name not in GRAPHQL_WRITES]
    if names and not other:
        return None
    shown = other[0] if other else "one that this check cannot read"
    return _maintainer(
        f"the GraphQL mutation `{shown}` writes to GitHub outside what an agent writes there "
        "(issues, labels, the text and comments of pull requests)"
    )


def _moved(directory: str | None, arguments: list[str]) -> str | None:
    """The directory after ``cd``, or None when the line does not say it."""
    targets = [word for word in arguments if not word.startswith("-")]
    if directory is None or len(targets) != 1 or len(targets) != len(arguments):
        return None
    return _joined(directory, targets[0])


def _joined(directory: str | None, target: str) -> str | None:
    if directory is None or UNREAD in target:
        return None
    return os.path.normpath(os.path.join(directory, os.path.expanduser(target)))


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
        self.head: str | None = None  # a branch that the line checks out before a push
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
        inner.head, inner.tags, inner.variables = self.head, self.tags, self.variables
        reason = inner._read(reader)
        self.head = inner.head  # a branch checked out in there stays checked out
        if here:
            self.directory = inner.directory
        return reason

    def _inner(self, text: str, *, here: bool = False) -> str | None:
        return self._within(Reader(text, self.variables).read(), here=here)

    def _command(self, command: Command) -> str | None:
        if any(word.startswith(ELSEWHERE) for word in command.words):
            self.directory = None  # git then works in a place that this check does not follow
        words, wrapped = _program(command.words)
        if not words:
            return None
        name, arguments = os.path.basename(words[0]), words[1:]
        if name in SHELLS:
            return self._shell(arguments, command.stdin)
        if name == "eval":
            before = self.directory
            reason = self._inner(" ".join(arguments), here=True)
            if (wrapped or command.apart) and self.directory != before:
                self.directory = None  # it moved, in a shell that may not be this one
            return reason
        if name in ("git", "gh") and _only_help(arguments):
            return None
        if name == "git":
            return self._git(arguments)
        if name == "gh":
            return _gh(arguments)
        if name in MOVES:
            followed = name == "cd" and not wrapped and not command.apart
            self.directory = _moved(self.directory, arguments) if followed else None
        return None

    def _shell(self, arguments: list[str], stdin: list[str]) -> str | None:
        """Check what a shell is given to run: its ``-c`` text and what it reads."""
        texts = list(stdin)
        for at, word in enumerate(arguments):
            if word.startswith("-") and not word.startswith("--") and "c" in word:
                texts += arguments[at + 1 : at + 2]
                break
        for text in texts:
            reason = self._inner(text)
            if reason:
                return reason
        return None

    def _git(self, arguments: list[str]) -> str | None:
        directory, at, configured = self.directory, 0, False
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
        if command == "push":
            return self._push(rest, directory, configured)
        if command in ("switch", "checkout"):
            self._checked_out(command, rest, directory)
        elif command == "tag":
            self._tagged(rest)
        elif _reconfigures(command, rest):
            self.head = UNREAD  # a push that names no branch no longer goes where git says now
        return None

    def _checked_out(self, command: str, rest: list[str], directory: str | None) -> None:
        """Note the branch that ``git switch`` or ``git checkout`` leaves checked out."""
        if command == "checkout" and "--" in rest:
            return  # files, not a branch
        created = [rest[at + 1] for at, word in enumerate(rest[:-1]) if word in BRANCH_CREATED]
        others = [word for word in rest if not word.startswith("-")]
        if created:  # from a starting point, the new branch may push to the branch it follows
            follows = len(others) > 1 and "--no-track" not in rest
            self.head = UNREAD if follows else created[0]
        elif len(others) == 1 and (command == "switch" or self._is_branch(others[0], directory)):
            self.head = others[0]
        else:
            self.head = UNREAD

    def _is_branch(self, name: str, directory: str | None) -> bool:
        if name in PROTECTED:
            return True
        reference = f"refs/heads/{name}"
        return directory is not None and (
            self.git(directory, "show-ref", "--verify", "--quiet", reference) is not None
        )

    def _tagged(self, rest: list[str]) -> None:
        """Note the tag that ``git tag`` creates."""
        if TAG_LISTED.intersection(rest):
            return
        words = iter(rest)
        for word in words:
            if word in TAG_VALUED:
                next(words, None)
            elif not word.startswith("-"):
                self.tags.add(word)
                return

    def _push(self, arguments: list[str], directory: str | None, configured: bool) -> str | None:
        others: list[str] = []
        words = iter(arguments)
        for word in words:
            name = word.partition("=")[0]
            if name in PUSH_EVERYTHING:
                return _maintainer(f"`git push {name}` pushes every branch, `main` among them")
            if name in PUSH_TAGS:
                return _maintainer(f"`git push {name}` pushes tags")
            if not word.startswith("-"):
                others.append(word)
            elif word in PUSH_VALUED or (not word.startswith("--") and word.endswith("o")):
                next(words, None)
        specs = others[1:]
        if not specs:
            return self._plain_push(directory, configured)
        if "tag" in specs:
            return _maintainer("`git push … tag <name>` pushes a tag")
        for spec in specs:
            reason = self._refspec(spec, directory)
            if reason:
                return reason
        return None

    def _plain_push(self, directory: str | None, configured: bool) -> str | None:
        """Check a push that names no branch: it goes where the checked-out branch goes."""
        head = self._head(directory)
        if head is None or directory is None or configured:
            return _unclear(
                "this push does not say where it goes, and the line itself changes what that "
                "depends on (the branch, the folder or the configuration of git)",
                "Write the remote and the branch out, as in `git push origin feat/name`",
            )
        goes_to = f"{head}@{{push}}"
        upstream = head and self.git(
            directory, "rev-parse", "--abbrev-ref", "--symbolic-full-name", goes_to
        )
        if {head, (upstream or "").partition("/")[2]} & PROTECTED:
            return _maintainer("`git push` from this branch pushes to `main`")
        return None

    def _head(self, directory: str | None) -> str | None:
        """The branch checked out where a command runs: "" for none, None when not known."""
        if self.head is not None:
            return None if UNREAD in self.head or self.head.startswith("-") else self.head
        if directory is None:
            return None
        branch = self.git(directory, "symbolic-ref", "--quiet", "--short", "HEAD")
        if branch is None and self.git(directory, "rev-parse", "--git-dir") is None:
            return None  # not a repository, or not yet: the line itself may make it
        return branch or ""

    def _refspec(self, spec: str, directory: str | None) -> str | None:
        """Check one ``source:destination`` of a push."""
        source, colon, destination = spec.lstrip("+").partition(":")
        if not colon:
            destination = source
        if not destination:
            return _maintainer("`git push` of `:` pushes every branch of both sides, `main` too")
        if destination in ("HEAD", "@"):
            destination = self._head(directory) or UNREAD
        if UNREAD in destination or "*" in destination:
            return _unclear(
                "this push does not say in words where it goes",
                "Write the branch out, as in `git push origin feat/name`",
            )
        name = destination[len("refs/heads/") :] if destination.startswith("refs/heads/") else ""
        name = name or destination
        named_tag = not destination.startswith("refs/") and (
            self._is_tag(name, directory) or bool(colon and self._is_tag(source, directory))
        )
        if destination.startswith("refs/tags/") or named_tag:
            return _maintainer(f"`git push` of `{spec}` pushes a tag")
        if name in PROTECTED:
            return _maintainer(f"`git push` of `{spec}` pushes to `{name}`")
        return None

    def _is_tag(self, name: str, directory: str | None) -> bool:
        if name in self.tags or RELEASE_TAG.match(name):
            return True
        reference = f"refs/tags/{name}"
        return (
            bool(name)
            and directory is not None
            and (self.git(directory, "show-ref", "--verify", "--quiet", reference) is not None)
        )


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
