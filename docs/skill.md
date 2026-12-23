# rodlift from a coding agent

A coding agent writes code and runs commands in a shell, so it can use rodlift as a person
does: the [Python library](getting-started.md) or the [command `rodlift`](cli.md). What it
lacks is what a new user lacks. It may write a function that rodlift does not have, give a
pressure in psi where pascal is expected, or leave a warning out of its answer. The *skill*
of rodlift tells it how the package is meant to be used.

A skill is a folder of instructions in an
[open format](https://agentskills.io/specification) that
[several agents read](https://agentskills.io/clients). The agent sees only its description
until a task calls for it, and then opens the rest.

## Installing it

The skill is the folder `skills/rodlift` of the repository. From version 1.1 on, each
[release](https://github.com/andrefellipe/rodlift/releases) has it as
`rodlift-skill-X.Y.Z.zip`. Take the file of the version of rodlift that you have, and
unpack it in the folder where your agent looks for skills. For
[Claude Code](https://code.claude.com/docs/en/skills), that is `~/.claude/skills` for all
your projects, or `.claude/skills` in one of them:

```bash
unzip rodlift-skill-X.Y.Z.zip -d ~/.claude/skills
```

On 23 December 2026, Claude Code 2.1.357 found the skill in the `.claude/skills` of a
project. For another agent, its own documentation names the folder.

The skill has text and no program. The agent runs rodlift with its own shell, under the
permissions that you give it, and installs the package if it is missing.

## What it tells the agent

- **To compute, and not to remember**: every number comes from a calculation, and every
  name is looked up in the installed version.
- **Which function or command answers which question**, with examples of both.
- **Units**: SI and absolute pressure in Python, the unit of the user in a command, and what
  to do with a gauge pressure.
- **To read the `status` before the numbers**, and to pass every warning on to you.
- **To name the method and its source**, without calling a default the best one.
- **What rodlift does not do**, so that it says so and makes nothing up.

Its examples run in the tests of rodlift, and each function, command and option that it names
is checked against the version that it is released with.

## Skill or server?

| Your assistant | What it needs |
|---|---|
| Has a shell and runs code | The skill, with `pip install rodlift` |
| Has no shell, as a chat application | [The server](mcp.md), whose tools it calls |

Both give the same numbers. An agent that has a shell can use the server too, but its list
of tools is long, and it is read at the start of each conversation.

The skill is advice to a model, which can still make a mistake: what the agent assumed, and
the number that it quotes, are yours to check
([Use of results](scope.md#use-of-results)).
