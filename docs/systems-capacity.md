---
title: Capacity and runtime limits
group: Hosting
order: 80
summary: Size PostgreSQL connections, memory and worker limits for each SpaceWorks deployment.
---

# SpaceWorks capacity and runtime limits

## PostgreSQL connections

Budget one application connection per DB-using worker thread and one per Celery prefork child. The web term is replicas × workers × DB-using threads plus the corresponding term for the live service. `CONN_MAX_AGE=60` allows each thread to reuse its connection for up to 60 seconds, although a quiet thread can hold it until its next lifecycle check. `CONN_MAX_AGE=0` reduces idle retention and leaves peak concurrency unchanged. Count separately any dedicated connections used by advisory locks, PostgreSQL clients, release jobs, health probes, monitoring, and operators.

| Effective Compose profile | Ordinary sessions per replica set | Resident container limits from Compose |
|---|---:|---:|
| Base `docker-compose.yml` | 1 web + 32 live + 4 Celery + 1 beat = 38 | No aggregate cap. Redis dataset cap 512 MiB |
| Host production `docker-compose.prod.yml` | 3 web + 32 live + 4 Celery + 1 beat = 40 | 768 web + 512 live + 1,536 worker + 512 beat + 768 PostgreSQL + 768 storage + 1,536 Redis + 256 edge = 6,656 MiB |
| Host/no-Redis overlay on production | 3 web + up to 32 live threads + 1 scheduler/worker loop = 36. Demand is lower where clients poll instead of opening streams | 6,656 − 1,536 Redis − 1,536 worker + (1,536 loop − 512 beat) = 4,608 MiB |
| Legacy cloud external-services `docker-compose.cloud.yml` | 3 web + 32 live + 1 cron = 36 | 768 web + 512 live + 512 cron + 256 edge = 2,048 MiB locally |
| Managed Redis `docker-compose.managed.yml` | 1 web + 1 Celery + 1 beat = 3 by launcher defaults | 768 web + 1,536 worker + 512 beat = 2,816 MiB locally |
| Managed brokerless | 1 web + 1 worker loop + 1 scheduler loop = 3 | Same 2,816 MiB locally |
| Managed free | 1 single-threaded web worker, including HTTP ticks | 512 MiB app cap |
| Development overlay | Parallel Django requests + 4 Celery + 1 beat. The live service is parked and Django closes connections at each response | Base caps, with development servers |

External storage and Redis overlays remove the bundled service's resident memory. External database moves PostgreSQL memory and connection accounting to that provider. Build, TLS, API-only, SaaS and tunnel overlays leave app concurrency unchanged. Count the edge service that the effective overlay runs and add up to 256 MiB for a local `cloudflared` process. Add 4,096 MiB for the optional local ClamAV scanner, whose signature reload can briefly keep two engines. A production candidate backend and migration container each have a 768 MiB cap and are additional when running. Confirm the active profiles and environment overrides before sizing.

On a PostgreSQL server with 100 connections, reserve 20 for administration, operational jobs and growth as a starting budget. One production replica set consumes up to 40 ordinary sessions before any separate maintenance connections. Two production sets can consume the full 80-session application budget before those extra sessions. Count live connections conservatively until measured. Inspect `pg_stat_activity` by application name, user, state and instance during simultaneous web, live and worker traffic, a rolling restart and a backup. Size against the provider's actual limit, including reserved slots and physical pool capacity.

## Memory on the 2 GiB floor and larger hosts

Container caps are ceilings for individual services. Each has [its own setting](environment-operations.md#memory-limits-for-containers). The production defaults allow 6.5 GiB of resident containers before the OS, scanner and maintenance. The 2 GiB installer floor assumes 2 GiB of swap and a small, explicitly tuned workload. Setting up the database on a first install needs up to about 1.6 GiB by itself (limit 2,048 MiB of memory, plus as much swap), next to PostgreSQL, Redis and storage. On an install or update the API, live, worker and scheduler containers start only after it has finished. The larger workloads below are planning budgets. Check peak cgroup memory during representative actions and provider failures.

| Host | Example allocation | Operating envelope |
|---|---|---|
| 2 GiB | 384 MiB OS/Docker + 320 PostgreSQL + 192 Redis + 224 web + 160 live + 320 one-child worker + 96 beat + 48 edge = 1,744 MiB, leaving 304 MiB | External object storage. With `GUNICORN_WORKERS=1`, `LIVE_THREADS=4` and `CELERY_CONCURRENCY=1`, reserve 1 + 4 + 1 + 1 = 7 ordinary DB sessions. Start `REDIS_MAXMEMORY` at `64mb` to leave room for clients and AOF rewrite. Verify limits under load before running backup or render workloads |
| 4 GiB | 512 MiB OS/Docker + 640 PostgreSQL + 384 Redis + 384 object storage + 512 web + 256 live + 640 two-child worker + 128 beat + 64 edge = 3,520 MiB, leaving 576 MiB | With 2 web workers, 8 live threads and 2 Celery children, reserve 2 + 8 + 2 + 1 = 13 ordinary DB sessions. Schedule maintenance or run it on a different host if its peak exceeds headroom |
| 8 GiB | 6,656 MiB default resident caps + 768 MiB OS/Docker = 7,424 MiB, leaving 768 MiB | One additional 768 MiB service would consume the remainder. Size above 8 GiB or lower measured service budgets for concurrent maintenance |
| 12–16 GiB with local scanner | 6,656 MiB resident caps + 4,096 scanner + 768 OS/Docker = 11,520 MiB | 12 GiB leaves 768 MiB. 16 GiB leaves 4,864 MiB for maintenance, larger data and bursts |

For PostgreSQL account for `shared_buffers`, backend private memory, and `work_mem` per simultaneous sort/hash node and parallel worker. Check `SHOW` values and temp-file use. Redis `maxmemory` applies to dataset accounting. Reserve additional memory for client buffers and AOF rewrite copy-on-write. A worker threshold of 256 MiB for each of four children gives a nominal post-task total of 1,024 MiB before the parent, concurrent in-task peaks and helper subprocesses. Track service cgroup peaks as well as worker RSS. Track disk for PostgreSQL temp files, report spools, upload staging, recovery scratch databases and archives. A memory budget alone says nothing about the space required for a restore.

## Timeout and worker settings

Set these variables on the target process. In Compose, use the service's environment or env file. A value in the project `.env` reaches the container only when the Compose configuration imports it. The shipped files keep their existing database timeout policy until a profile is selected for the target process.

| Setting or job | Default | Reason and scope |
|---|---|---|
| `DB_TIMEOUT_PROFILE=existing` | Host settings from PostgreSQL or the operator. Managed transport already starts with a 30 s statement limit | Compatibility for services sharing runtime credentials, pooled endpoints and inline long jobs |
| `DB_TIMEOUT_PROFILE=web` | `DB_STATEMENT_TIMEOUT_MS=20000`, `DB_LOCK_TIMEOUT_MS=5000`, `DB_IDLE_TRANSACTION_TIMEOUT_MS=30000` | Direct PostgreSQL only. A statement deadline below the 60 s production Gunicorn timeout leaves error/rollback time. Limit lock waits sooner so a contended row does not consume a web slot for the entire statement budget. The idle-transaction cap releases abandoned transactions. A request may execute several statements and exceed a single-statement budget |
| `DB_TIMEOUT_PROFILE=maintenance` | 3,600,000 ms statement, 60,000 ms lock, 0 ms idle transaction | Direct PostgreSQL only. An operator may select this for dedicated migrations or maintenance after checking the work's own deadline. Long-lived snapshot and import-lock connections can be idle during object transfer |
| `CELERY_WORKER_MAX_TASKS_PER_CHILD` | `100` | Recycle a prefork child after it finishes 100 tasks |
| `CELERY_WORKER_MAX_MEMORY_PER_CHILD` | `262144` KiB | Replace a prefork child after a task if the child exceeds the memory threshold. The task can exceed that threshold while running |
| `CELERY_WORKER_PREFETCH_MULTIPLIER` | `1` | Reserve one task per execution slot for the shipped late-acknowledgement worker. This reduces the time a long job spends waiting locally after Redis starts its visibility timer |
| `DATA_EXPORT_DEADLINE_SECONDS` and `CELERY_DATA_EXPORT_GRACE_SECONDS` | 900 s snapshot, 300 s grace, then 60 s between soft and hard interruption | Individual Space Manager and personal export tasks only. Default soft/hard 1,200/1,260 s. The grace covers job admission, archive packaging, object upload and cleanup. Existing sweeps handle an overdue running row after an interruption |
| `CELERY_REDIS_VISIBILITY_TIMEOUT_SECONDS` | The larger of 21,600 s and the individual export hard limit plus 60 s | Deployment-wide broker redelivery window. A lower override is rejected at startup. Increase it consistently across all processes sharing the broker if a measured recovery job needs longer |

The Redis visibility timer starts at reservation. Longer visibility delays redelivery of work lost with a crashed worker. Celery worker limits apply to the Redis-backed prefork worker. The free tick and brokerless loops keep their own execution policy. Base Compose allows 2 minutes for worker shutdown. Host production and managed Redis allow 16 minutes. All three are shorter than the default 21-minute export hard limit. For planned restarts, drain in-flight jobs or budget the stop grace for the longest job that should be allowed to finish. [Celery Redis transport](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html#visibility-timeout)

Leave the web profile off for services that execute backup or restore work inline. Managed mode validates direct/session transports and refuses known transaction-only endpoints for maintenance and lock correctness. For a pooler that rejects startup options, use the provider's supported per-role database settings and a dedicated web principal where supported. Test the settings after reconnect. Reserve direct credentials for administrative maintenance. `CONN_MAX_AGE=0` and `DISABLE_SERVER_SIDE_CURSORS=True` address connection and cursor reuse. Snapshot and locking workflows require a compatible database transport. [PostgreSQL client connection defaults](https://www.postgresql.org/docs/16/runtime-config-client.html)

| Long operation | Current allowance and work that must fit before any whole-job cap |
|---|---|
| Schema migration and managed release | Managed release uses a dedicated DB spec with a one-hour statement allowance. One migration can rewrite a table or build an index. Record the longest step and lock acquisition separately |
| Full backup, space backup, offsite copy | A PostgreSQL client invocation can run up to one hour. Database capture, object/version capture, encryption, upload, and verification have separate stages. The nightly space task can process multiple spaces serially |
| Deployment restore, restore drill, space restore apply | Drills and restore paths can run several PostgreSQL client steps plus scratch migration and archive checks. Verify rollback and recovery after interruption in a production-sized rehearsal with synthetic data before setting a whole-job cap |
| Tenant move capture, stage, import, self-host restore | Writer drain and presign drain precede capture. Capture, verification, object staging, materialization and publication use separate phases and lock lifetimes. Import holds a dedicated execution lock with an explicit idle-transaction exemption. The default gate lease is two hours, distinct from a task deadline |
| Scheduled report export | Existing 900 s soft / 930 s hard report-schedule limit. Benchmark async report estimates, rendering and publication separately from the data export deadline |

There is no new global Celery deadline. The current visibility window is a redelivery boundary, so record total duration for each long recovery operation and alert before it approaches that boundary. Evaluate a dedicated recovery worker and explicit lease reconciliation before enforcing a shorter cap on these jobs.
