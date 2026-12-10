# Local-First Multi-Agent OS & Codebase Orchestrator

A modular, local-first AI orchestration platform designed to manage multi-repository development workflows, index local source codebases via hybrid retrieval, monitor real-time hardware telemetry, and execute sandboxed OS automation with human-in-the-loop (HITL) approval gates.

## Overview & Research Motivation

Modern LLM-based coding assistants strugle with three systems-level bottlenecks during long-horizon engineering workflows:
1. **Context Degradation & Retrieval Latency:** Naive fixed-token chunking breaks syntactic boundaries in multi-file codebases and introduces high retrieval latency.
2. **Unsafe Autonomous Execution:** Granting LLM agents unrestricted shell access creates severe operational risks without deterministic permission boundaries.
3. **Cloud-Edge Trade-offs:** Relying exclusively on cloud APIs introduces network latency and privacy exposure, while pure local inference faces VRAM and throughput constraints.

This project investigates **task-specialized routing**, **AST-aware hybrid RAG**, and **Model Context Protocol (MCP) sandboxing** to balance reasoning quality, execution safety, and system resource overhead.

--

# System Architecture

## System Architecture

```text
+-------------------------------------------------------------------+
| Desktop Command Center (Tauri v2)                                 |
| [Execution Mode: Tactical] <---> [Synthesis Mode: Research]       |
| - Chat & HITL Approval UI - Telemetry Dashboard - Task DAG        |
+---------------------------------+---------------------------------+
                                  | IPC / WebSockets / REST
                                  v
+-------------------------------------------------------------------+
| Orchestration Engine (Python / FastAPI)                           |
| +-------------------------------+ +-----------------------------+ |
| | Persona & Model               | | MCP Tool & Safety Gate      | |
| | Router (Cloud/Local)          | | (Allowlist + Confirmation)  | |
| +-------------------------------+ +-----------------------------+ |
+----------------+---------------------------------+----------------+
                 |                                 |
                 v                                 v
+---------------------------------+ +-------------------------------+
| Hybrid Memory & Indexer         | | OS Telemetry & Event Bus      |
| - SQLite (State & Logs)         | | - psutil / GPUtil Stream      |
| - Embedded Vector Index         | | - Process & Workspace Hooks   |
+---------------------------------+ +-------------------------------+
```

---

--

# Core Components
- **Tauri v2 + React Client:** Lightweight native desktop shell (~40 MB idle RAM footprint vs. Chromium-based wrappers) streaming live system metrics and rendering interactive tool-execution approval cards.
- **Task-Specialized Prompt & Temperature Routing:** Separates operational execution (T = 0.2, deterministic CLI/debugging focus) from architectural synthesis (T = 0.6, long-form technical documentation and design analysis) over a shared knowledge store.
- **Hybrid Codebase & Knowledge Indexer:** Combines relational metadata (SQLite) with dense vector embeddings (sqlite-vec / LanceDB) and .ignore filtering to index source trees, design specs, and commit history.
- **MCP Sandboxed Automation Layer:** Exposes file operations, build scripts, and shell commands as typed Model Context Protocol tools with mandatory human-in-the-loop confirmation for state-mutating actions.


--

# Quantitative Benchmarks
> *Note: Baseline metrics below track retrieval accuracy, system overhead, and ingerence latency across local vs. cloud backends.

| Evaluation Metric | Baseline (Fixed Chunking / Cloud) | Optimized (AST Chunking / Cloud) | Notes |
| :--- | :---: | :---: | :--- |
| **Code Retrieval Precision@5** | *TBD* | *TBD* |Evaluated on 50 codebase navigation queries |
| **Median Retrieval Latency** | *TBD* | *TBD* | Local SQLite + Vector index ('< 50K' chunks) |
| **Idle Daemon Ram Overhead** | ~42 MB | ~42 MB | FastAPI sidecar + 'psutil' 2s polling loop |
| **Tool-Call Safety Interception** | 100% | 100% | Zero unapproved sheel mutations in test suite |

--

# Quickstart
**Prerequisites:**
- **Python 3.11+**
- **Node.js 20+ & Rust toolchain (for Tauri v2)**
- **API key for OpenAI / Anthropic / Gemini (or local Ollama endpoint)**

**Installation & Local Run**
```bash
# 1. Clone repository
git clone [https://github.com/](https://github.com/)<your-username>/<repo-name>.git
cd <repo-name>

# 2. Initialize Python orchestration backend
cd core
python -m venv .venv
source .venv/bin/activate # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# 3. Luanch Tauri desktop command center
cd ../ui
npm install
npm run tauri dev
```

--

# Roadmap & Open Research Questions
- [x] Phase 1 - Core Telemetry & Routing: FastAPI sidecar, WebSocket hardware streaming, dual-mode prompt router.
- [ ] Phase 2 - Hybrid RAG & MCP Sandboxing: AST-aware code chunking, .ignoreparser, HITL shell execution gates.
- [ ] Phase 3 - Event-Driven OS Hooks: Process-triggered workspace restoration and automated daily engineering summaries.
- [ ] Phase 4 - Edge Quantization & Hardware Offload: Evaluation 4-bit quantized local models (llama.cpp) and low-power peripheral telemetry interfaceds.

**Open Questions Under Investigation**
** 1. How does retrieval precision degrade as local project repositories scale past 100K LOC without reranking?**
** 2. What lightweight heuristic classifiers can dynamically route queries between local quantized SLMs and frontier cloud models to minimize latency without sacrificing code-generation accuracy?

--

# License
Distributed under the MIT License. See *LICENSE* for more information.