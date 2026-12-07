# AGENTS.md

An Indigo plugin that stress tests message delivery through the MQTT Connector plugin. See [README.md](README.md) for setup and use, and [ROADMAP.md](ROADMAP.md) for the plan and what's left to do. Update the roadmap when you finish or change planned work.

- Plugin code is in `MQTTStressTest.indigoPlugin/Contents/Server Plugin/` (note the space; quote it in shell commands). `stress/` holds the logic that doesn't need Indigo, with tests in `stress/tests/`.
- The `indigo` module only exists inside Indigo. Don't install or stub it, and don't use `MagicMock` on it.
- Tools are in the `mqttstresstest-dev` conda environment: `conda run -n mqttstresstest-dev pytest`, `ruff check`, `ruff format`.
- Runtime dependencies go in `requirements.in`; regenerate `requirements.txt` with `scripts/compile-requirements.sh`, never by hand. Keep code Python 3.11 compatible.
- Every test has a one-line docstring saying what it checks and why.
- Write Markdown with each paragraph and list item on a single line.
