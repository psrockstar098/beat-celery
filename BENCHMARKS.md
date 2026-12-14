# Benchmarks — beat-celery vs Redis broker/backend

Measured 2026-12-14 on a quiet GitHub Actions runner (4 vCPU, ~15.3 GB RAM,
Intel Xeon 6975P-C), Python 3.12.3, Celery 5.7.0, Kombu 5.7.0,
redis-py 8.2.0, Redis server 7.0.15. Same Celery app and load on both
brokers; headline cell (4 workers, 100 B) is the median of 3 interleaved
A/B reps. Ratios are within-run only. Reproduce with `bench/bench.py`
(see README).

**Plain summary: BEAT lost throughput and low-load latency, won broker
memory and ack durability.** This is an alternative broker, not a faster
Redis.

## Correctness (both brokers, all passed)

Unit 15/15. Live integration 7/7 on both: basic task, group of 10, chord
of 10, 2 s countdown, inspect fanout control, worker kill-9 redelivery
(starts=2, dones=1 — at-least-once on both), broker kill-9 queued survival.

Kill durability (BEAT): L2 enqueues and result survived immediate broker
SIGKILL, all unacked tasks redelivered, 10 acked tasks redelivered
(at-least-once, same class as Redis/RabbitMQ acks-late).

## Throughput

Durable = BEAT WAL (L2 enqueue/result ack = WAL-written, survives SIGKILL;
L1 lease/claim/ack) vs Redis AOF `everysec` (can lose ~1 s of acked
writes) — BEAT is held to the stronger ack guarantee here.
Ephemeral = BEAT `--no-wal` vs Redis no persistence (apples-to-apples).

| mode | workers | payload | BEAT tasks/s | Redis tasks/s | ratio | broker RSS MB BEAT/Redis | errors |
|---|---|---|---|---|---|---|---|
| ephemeral | 4 | 100 B | 898 | 996 | 0.90× | 12.6 / 17.7 | 0/0 |
| durable | 4 | 100 B | 862 | 985 | 0.88× | 12.8 / 17.9 | 0/0 |
| ephemeral | 1 | 100 B | 962 | 1114 | 0.86× | 10.2 / 16.0 | 0/0 |
| durable | 1 | 100 B | 902 | 1133 | 0.80× | 10.7 / 16.2 | 0/0 |
| ephemeral | 16 | 100 B | 894 | 995 | 0.90× | 12.8 / 18.1 | 0/0 |
| durable | 16 | 100 B | 854 | 980 | 0.87× | 13.3 / 18.1 | 0/0 |
| ephemeral | 4 | 10 KB | 885 | 899 | 0.98× | 17.9 / 26.1 | 0/0 |
| durable | 4 | 10 KB | 822 | 884 | 0.93× | 18.4 / 26.2 | 0/0 |
| ephemeral | 4 | 1 MiB | 92 | 92 | 1.00× | 147.8 / 66.5 | 0/0 |
| durable | 4 | 1 MiB | 73 | 83 | 0.88× | 154.3 / 134.1 | 0/0 |

Enqueue-to-start under load (4 workers, 100 B): p50 won (472 vs 574 ms
ephemeral), p99 lost (1681 vs 1111 ms). Worker RSS also lower on BEAT
(~48.5 vs ~54.6 MB at 4 workers/100 B). Broker RSS at 1 MiB payload lost
(chunked values + WAL copies).

## Low-load latency (submit-wait-repeat, n=100, 100 B)

| mode | broker | submit p50/p99 ms | enqueue→start p50/p99 ms | total p50/p99 ms |
|---|---|---|---|---|
| ephemeral | BEAT | 0.51/0.66 | 1.69/2.07 | 2.14/2.54 |
| ephemeral | Redis | 0.40/0.56 | 0.86/1.07 | 1.33/1.61 |
| durable | BEAT | 0.51/0.69 | 1.60/2.00 | 2.07/2.48 |
| durable | Redis | 0.41/0.56 | 0.88/1.09 | 1.38/1.66 |

## Where BEAT won / lost

Won: correctness incl. kill durability, broker memory at small/medium
payloads (~12.6–12.8 vs ~17.7–17.9 MB), worker memory, enqueue-to-start
p50 under load, stronger durable ack (L2 WAL-written vs AOF everysec).

Lost: throughput in almost every cell (0.80–0.98×, parity only at
1 MiB ephemeral), low-load latency, enqueue-to-start p99 under load,
broker memory at 1 MiB payload.
