# NexusKernel
Local workload scheduler and experimental Linux namespace launcher. Not a kernel, OCI runtime or secure arbitrary-code sandbox.

## Quick start (macOS / Linux)
```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app:app --port 8080
```
Open http://localhost:8080. Or use `docker compose up --build`. Default `process` mode runs only fixed allowlisted Python workloads (compute, service, fail). CPU and memory values are scheduler reservations, not enforced resource caps in this mode.

## Architecture
```mermaid
flowchart LR
 UI --> API --> Queue --> Scheduler
 Scheduler --> Reservations
 Scheduler --> Supervisor --> Process
 Supervisor -->|exit| RetryPolicy --> Queue
 Supervisor --> Logs --> UI
 Supervisor -->|optional Linux| NamespacesAndCgroups
```
`runtime.py`: synchronized job registry, capacity-aware placement, supervisor subprocess groups, bounded job count, retry budget, cancellation and execution logs. `app.py`: validated REST API and lifespan cleanup. `web/`: workload operations console. `test_runtime.py`: completion, failure retry, capacity constraints and cancellation.

## Experimental Linux mode
Use a disposable Linux VM with `unshare`, enabled user namespaces and a properly delegated writable cgroup v2 subtree with CPU, memory and pids controllers. Set `RUNTIME_MODE=linux CGROUP_ROOT=/path/to/delegated/subtree` before launching the server. It sets controller files and moves the wrapper process into the cgroup before entering PID, user, mount, network and UTS namespaces. This mode was not exercised here. Do not grant elevated privileges to a web-facing service. Do not use this as a security boundary: host filesystem is not pivoted, no seccomp/capability policy, no OCI image handling or overlay setup. Default process mode is intentionally safe for only the built-in workloads.

## API and testing
GET `/api/status`; POST `/api/jobs` with `{"task":"compute","cpu":1,"memory":128,"restarts":1}`; POST `/api/jobs/{id}/cancel`. `python -m pytest -q`. Launch service with all CPU slots, queue compute, cancel service, inspect compute progress. Launch fail with two retries and verify three attempts. Jobs are in memory; no distributed worker agents, durable orchestration state, rolling deploys or live resource utilization. These are roadmap items. No arbitrary command API or authentication. Use localhost only.
