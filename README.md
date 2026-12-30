# AgentSuite

[Chinese edition](README.zh-CN.md) · [Quick guide](docs/Guide.en.txt) · [MIT license](LICENSE)

**Local project memory for Codex on Apple silicon Macs.** AgentSuite helps you resume work, check a decision against its source and hand tasks between agents. Each library stores Markdown notes, a fact ledger when configured, and a SQLite database for collaboration. The desktop interface is in Simplified Chinese.

**AgentSuite Community 24.2.0** is available as source. Build from the `v24.2.0` tag. Back up existing libraries before upgrading and rebuild their tools in Client Integration.

Chinese fact queries now check the requested property, including role details, scope and conflicting decisions. A verified name alone cannot establish who covers a shift or who reports to whom. Support for paraphrases remains limited.

## Evaluation results

### Version 24.0 · offline checks

| Check | Result | What was measured |
| --- | ---: | --- |
| Built-in regression | **30/30** | 20 correct answers and 10 correct abstentions using automatic retrieval |
| Replay of two development sets | **196/200** | 172 correct answers, 24 correct abstentions and 4 missed answers |
| Simulated six-month history | **140/140** | 10 projects, 10,000 records and no cross-project results observed |

The two sets scored **96/100** and **100/100**. The previous rules scored 96 and 93 on the same sets. The four remaining questions lacked a clear subject or evidence for the requested day. These questions informed development, so the scores describe regression performance on familiar examples.

The stress test reopened a synthetic library for each query and checked history, conflicts, expired records, proposals, project boundaries and follow-up questions. One local run took 32.52 seconds, with median query latency of 229 ms and a 95th percentile of 254 ms. Hardware and load affect timing. Six months refers to simulated records.

To repeat the two built-in checks from the repository root with Python 3.11, run

```sh
python3 -B engine/src/benchmark.py
python3 -B engine/src/benchmark.py --stress
```

Both commands create temporary libraries and make no model calls. The separate 200-question development sets are not bundled.

### Earlier model experiments

Two paired trials used the same Codex model within each trial. Each trial compared two retrieval configurations on 100 synthetic Chinese questions, with 88 answerable questions and 12 requiring abstention. A pass required all requested values and matching citations, or a justified abstention.

| Trial | Compared configurations | Model responses passing | Passing after local verification |
| --- | --- | --- | --- |
| A | Version 18 keyword search → stage 21 retrieval | 40 → 96 | Stage 21 only · 89 |
| B | Stage 21 → refined spoken-query rules | 100 → 100 | 81 → 93 |

All counts are out of 100. Trial B used new questions. Verification let 12 more correct responses through on that set. The model experiments predate 24.0. They used structured short answers and do not establish a general hallucination rate.

## How it works

- **Resume work.** Read short summaries of status, tasks, decisions and risks, then open the relevant source passages.
- **Verify facts.** Search ranks notes using BM25. The fact checker validates registered values against source text, file versions and effective dates. It supports exact field names and a limited set of Chinese paraphrases. Ambiguous requests return a clarification prompt.
- **Coordinate work.** Start with nine configurable roles. Assign tasks, reserve files, exchange messages and review deliverables. Creating a task does not start a model.
- **Reuse experience.** Review retrospective drafts before sharing lessons. Search shared experience separately from project notes.
- **Move libraries.** Import an encrypted archive into a new library. Dispatch starts paused. Review external paths and recreate client grants before resuming.

## Workspace handoffs

Run `agent-memory check --summary` for the full integrity check with compact output. A saved handoff lets `brief` compare Git or ordinary project folders without updating the baseline. Changed projects show bounded commit and file summaries. See [the guide](docs/Guide.en.txt) for the write protocol and coverage limits.

## Build from source

Use an **Apple silicon Mac running macOS 13 or later**, a Swift toolchain with the macOS SDK, rsync and [uv](https://docs.astral.sh/uv/). Download the current branch or clone it with Git. From the repository root, run

```sh
uv python install 3.11.14
./build.sh --keep-app
```

The first command may download Python. The build locates the managed runtime offline. If you already have a relocatable CPython 3.11 runtime, set `AGENTSUITE_PYTHON` to its root directory containing `bin/python3.11` and `lib/libpython3.11.dylib`.

The build runs tests and verifies the signature before saving the ad hoc signed app to `build/AgentSuite.app`. It refuses to overwrite an existing app. There is no notarized installer. Copy the app to a stable location before creating a library. The memory commands require the macOS sandbox utility.

For development, `./test.sh` and `./build.sh` both build and test in a temporary directory, then remove the test app and compiler cache. The optional `tests/service_test.py` requires an interactive Mac login and temporarily registers a local job.

## First session

The following names describe the Chinese interface in English. The [Chinese guide](docs/Guide.txt) lists the original labels.

1. Create a test library in the first sidebar tab. Select the starter project `workspace` in the project memory tab and read the summary.
2. Reveal the library's `Workspace` directory in Finder and open it in Codex. This lets you try one workspace without editing global instructions.
3. For global integration, check the library and effective instructions file in the client integration tab. Connect Codex, then start a new session.
4. Ask Codex to report its library location and project ID without writing anything. Compare them with the app. Switching libraries in the app leaves the global connection unchanged.

## Privacy and migration

- Community libraries live under `~/Library/Application Support/AgentSuite Community/`. Local notes, databases and instruction backups rely on filesystem permissions.
- The collaboration console listens on the loopback interface. Background reviews are optional. Local keyword search needs no model. Vector search requires Ollama and a compatible embedding model.
- Model calls can send selected context to a provider and incur charges. Confirm the scope before enabling dispatch.
- Export uses AES-256-GCM with a passphrase-derived key. Keep the passphrase separately. The export limits include internal files and metadata. Allow headroom below 512 MiB and 30,000 entries. Move repositories, accounts, models and external dependencies separately.

Use fictional data in reports. See [contributing](CONTRIBUTING.md) and [security](SECURITY.md). The [MIT license](LICENSE) covers this project's code and documentation. Third-party components retain their own terms.
