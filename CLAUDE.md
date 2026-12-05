@AGENTS.md

## Claude Code

- The settings shared by everyone who uses Claude Code here are in `.claude/settings.json`.
  They only restrict: they refuse the plain forms of what only a maintainer does, and they
  start the hook `.claude/hooks/maintainer_only.py` before every shell command. The hook
  needs `python3` on the `PATH` and Claude Code 2.1.295 or later; when it cannot run, no
  shell command runs.
- Your own settings go in `.claude/settings.local.json` and your own notes in
  `CLAUDE.local.md`. Git ignores both.
