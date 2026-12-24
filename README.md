# AgentSuite

[简体中文](README.zh-CN.md) · [Quick guide](docs/Guide.en.txt) · [MIT license](LICENSE)

**Project memory and agent coordination for Codex on macOS.** AgentSuite keeps decisions, evidence and handoffs in a local library that you can inspect, search and move between Macs. The desktop interface is currently in Simplified Chinese. Both English and Chinese guides are included.

A new session should be able to answer “What did we decide, and where is the evidence?” Start with four short cards for **status, tasks, decisions and risks**. Retrieve the relevant passage, check its version and keep the answer open if the record is incomplete. This workflow can help surface stale or missing context. It cannot guarantee a correct model answer.

## 24.0 evidence checks and stress testing

In the connected library's tools directory, run `agent-memory ask "测量仪能保修几年？" --project workspace`. Local Chinese relation patterns cover questions about warranty, responsibility, fees and capacity without a model download. For a confirmed answer, `high` denotes a direct field match and `medium` a verified paraphrase or relation match. Neither is a probability.

A `review` returns `low` and a prompt in `clarification.question`. Ask for the missing detail and query the complete field name again. Add `--at YYYY-MM-DD` for historical lookups. Selecting a field cannot resolve a conflict or renew expired evidence. If no ledger exists, `sources` only suggests notes within the requested project.

Run `agent-eval --stress` to simulate six months across ten projects with 1,000 records each. Options include `--projects` (2–20), `--records` (100–1,500 per project) and `--months` (2–12). The report includes scope leaks, failed checks and median and 95th percentile latency. It uses disposable data without opening the live library, calling a model or scheduling jobs. The results measure rule behavior under synthetic load.

## What you can do

| Goal | How it works |
| --- | --- |
| Resume a project | Read its four cards and follow references to the relevant Markdown source. |
| Verify a claim | Check content hashes, write receipts, historical versions and time-scoped fact records. |
| Reuse a lesson | Review a retrospective draft before promoting a reusable lesson. Search shared experience separately from project notes. |
| Coordinate work | Customize nine starter roles. Assign tasks, track dependencies, reserve files, exchange messages and review deliverables in SQLite. |
| Connect Codex | Start in a generated workspace or explicitly add a managed section to the effective global instructions file. Backups support removal and repair. |
| Move to a new Mac | Export a passphrase-protected archive and restore into a new library. Dispatch starts paused. Review external paths before resuming. |

## Build from source

This release targets **Apple silicon and macOS 13 or later**. Use a recent Apple Swift toolchain with the macOS SDK, Git, rsync and [uv](https://docs.astral.sh/uv/). The build uses local Apple frameworks and a relocatable CPython runtime. The application engine uses Python's standard library.

From the repository root, run

```sh
uv python install 3.11.14
./build.sh --keep-app
```

The first command may download Python. The build locates the managed runtime offline. If you already have a compatible standalone CPython 3.11 installation, set `AGENTSUITE_PYTHON` to its root directory containing `bin/python3.11` and `lib/libpython3.11.dylib`.

For routine development, run either `./test.sh` or `./build.sh`. Each builds and tests in a fresh temporary directory and removes that app and compiler cache on success, failure or a handled interruption. Only `./build.sh --keep-app` saves the ad hoc signed app to `build/AgentSuite.app` after tests and signature verification pass. It refuses to overwrite an existing app.

Copy the app to a stable local location before creating any library. Do not replace an unrelated installation. This is a source release with no notarized installer. The memory commands require the macOS sandbox utility. If the environment check fails, stop and investigate before connecting an existing library.

## First five minutes

1. Open **资料库** (Libraries), enter a name and choose **创建并切换** (Create and switch).
2. In **项目记忆** (Project memory), select `workspace` and choose **读取摘要** (Read brief).
3. In **协作控制台** (Collaboration), create a fictional task with distinct execution and review roles. A role is a permission profile. Creating a role or task does not launch a model.
4. For a project-only trial, open the generated `Workspace` directory in Codex. To opt into global integration, check the selected library and file under **客户端接入** (Client integration). Choose **一键接入 Codex**, then start a new session.
5. Ask Codex to report the memory location and project ID without writing. Verify them against the library page. A local green check confirms the configuration and tools. Project rules and client permissions still affect each session.

Switching the desktop library leaves the global connection unchanged. Use **解除接入** (Disconnect) in the same configuration directory to undo the managed edit. See [Codex instruction discovery](https://developers.openai.com/codex/guides/agents-md/) for precedence.

## Privacy and limitations

- Community libraries live under `~/Library/Application Support/AgentSuite Community/`. Local notes, SQLite databases and instruction backups rely on filesystem permissions. Treat them as private.
- The collaboration console is loopback-only. Keyword search works without a model. Optional vector search requires local Ollama and a matching embedding model. The background review job is opt-in.
- Invoking a model through Codex can transmit selected context to the configured provider and incur costs. Check authorization, scope and credentials before enabling dispatch.
- Migration archives use AES-256-GCM and a passphrase-derived key. Keep the passphrase separately. Import only trusted archives. Contents can include personal notes, history, messages and artifacts. The transfer limit is 512 MiB and 30,000 items including internal data. Move external repositories, models and client setup separately.
- The public build starts with empty templates. It does not discover custom legacy directories or install private rules. Transfers with installation-specific attachments may be incompatible.

## Development

| Directory | Contents |
| --- | --- |
| `desktop/` | SwiftUI app, local Python bridge, Codex integration and encryption helper |
| `engine/` | Tool templates, memory governance, retrieval, collaboration, console and dispatch |
| `scripts/` | Runtime packaging, resource manifest and ad hoc signing |
| `tests/` | Temporary-library integration tests and an optional login-service test |

The default suite exercises controlled writes, migration, invalid archives, working paths with spaces, rule backup and rollback, and a loopback console. The 30 synthetic retrieval checks measure deterministic behavior. They do not measure model hallucination rates. The separate `tests/service_test.py` requires an interactive Mac login and temporarily registers a local job. It is excluded from the default suite.

Please use synthetic fixtures in issues and pull requests. See [contributing](CONTRIBUTING.md) and [security](SECURITY.md).

## License

[MIT](LICENSE) for the project code and documentation. Third-party runtimes, frameworks, models and external clients retain their respective terms. AgentSuite is an independent project.
