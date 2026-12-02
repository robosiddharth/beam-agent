# Beam AI Agent

Beam AI is an autonomous, sovereign AI agent with full tool-calling, persistence, and continuous skill execution capabilities.

## Features

- **Autonomous Tool-Calling**: Native terminal execution, file system operations, web search, MCP server integrations, and browser automation.
- **Sovereign Extensibility**: Built-in 570+ plugin catalog, dynamic skills system, and modular MCP runtime.
- **Cross-Platform Storage**: Pure isolated environment under `BEAM_HOME` (`%LOCALAPPDATA%\beam` on Windows, `~/.beam` on Linux and macOS).
- **Multiple Interfaces**: Modern interactive TUI, headless batch mode, and CLI chat REPL.
- **Multi-Tenant Profile Isolation**: Run concurrent isolated agent environments with per-profile memory and configuration.

## Quickstart

### Installation

Clone the repository and install dependencies:

```bash
git clone <repo-url>
cd beam-agent
pip install -e .
```

### Setup

Run the interactive setup wizard to configure your preferred inference provider:

```bash
beam setup
```

### Usage

Start an interactive chat session:

```bash
beam
```

Single-query execution:

```bash
beam chat -q "Analyze the current workspace and summarize its structure"
```

Launch the modern Terminal UI:

```bash
beam --tui
```

Manage models and providers:

```bash
beam model
```

View active status and components:

```bash
beam status
```

## Configuration

Configuration is stored under `BEAM_HOME/config.yaml`:
- Windows: `%LOCALAPPDATA%\beam\config.yaml`
- Linux / macOS: `~/.beam/config.yaml`

Set models, providers, and environment variables directly via the CLI:

```bash
beam config set model gpt-4
```

## License

Apache-2.0
