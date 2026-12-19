# rodlift-mcp

**The server of [rodlift](https://github.com/andrefellipe/rodlift) for AI assistants.**

rodlift is a Python library of published methods of production engineering: sucker-rod
pumping, multiphase flow in wells, black-oil fluid properties, inflow and nodal analysis.
`rodlift-mcp` is its server of the [Model Context Protocol](https://modelcontextprotocol.io)
(MCP): an AI assistant starts it, reads the list of its tools, and its model calls one
when a question needs a calculation. The model fills in the arguments, rodlift computes,
and the answer comes back with the method that was used, its status and its warnings.

This distribution has no code of its own. It installs rodlift of the same version, the
SDK of the protocol, and the command `rodlift-mcp`, which serves on its standard input
and output:

```bash
uvx rodlift-mcp --version    # with uv, without installing anything first
pip install rodlift-mcp      # the same as pip install "rodlift[mcp]"
```

It is the assistant that starts the command. The guide
[rodlift from an AI assistant](https://rodlift.andrefellipelabs.com/latest/mcp/) says how
to give it to an assistant, lists the tools and the rules that every tool follows, and
shows an answer.

rodlift and rodlift-mcp are distributed under the Apache License 2.0.

<!-- mcp-name: io.github.andrefellipe/rodlift -->
