# beat-celery — Celery broker + result backend on BEAT

An alternative Celery broker (Kombu transport) and result backend backed by
[BEAT](https://github.com/psrockstar098/BEAT), a Zig server. External package,
no Celery or Kombu fork. Not a Redis replacement claim: in our CI bench it was
slower than Redis on throughput and low-load latency, and won on broker memory
and ack durability. Full numbers in [BENCHMARKS.md](BENCHMARKS.md).

Experimental, single-node, pre-1.0. Use idempotent tasks.

## Quick start

You need a running BEAT server (build it from the
[BEAT repo](https://github.com/psrockstar098/BEAT)), then:

```sh
pip install git+https://github.com/psrockstar098/beat-celery
```

```python
import beat_celery  # registers the 'beat' broker transport alias

app.conf.broker_url = 'beat://127.0.0.1:5555/0'
app.conf.result_backend = 'beat://127.0.0.1:5555/0'
app.conf.broker_transport_options = {'visibility_timeout': 3600}
```

Workers need the package imported for the transport alias:
`celery -A myapp worker --include=beat_celery`, or import `beat_celery` in
your app module. (Kombu has no transport entry point, so the import is the
registration. The result backend also resolves via the
`celery.result_backends` entry point once installed.)

## How it works

BEAT has no lists, sorted sets, blocking pop, CAS or SET NX. Queue semantics
are emulated on its atomic primitives, the same way Kombu's Redis transport
emulates AMQP on Redis structures:

- **Atomic claim** — `ADDSET claimed <pri>:<seq>` returns 1 only for the
  winner. No double delivery from concurrent consumers (verified
  8 consumers × 200 messages, zero duplicates/loss).
- **Ack / reject** — pipelined claimed/ready/lease/payload cleanup;
  reject(requeue) restores ready before releasing the claim.
- **Visibility timeout** — lease key per claimed message; a throttled reaper
  requeues expired leases, gated atomically on `DELSET claimed` so exactly
  one reaper wins. Set `visibility_timeout` above your longest task +
  ETA/countdown, same rule as the Redis broker.
- **Priority** — steps [0, 3, 6, 9], highest first (Kombu Redis steps).
- **Exchanges** — direct, topic, fanout. Bindings persist in BEAT, so routing
  works across processes. Fanout writes one queue copy per bound queue with
  a TTL (`fanout_ttl`, default 30 s) instead of Redis pub/sub
  drop-if-offline, so control messages survive a briefly-offline worker.
- **ETA/countdown** — worker-side in Celery, same as Redis.
- **Chords/groups** — atomic INCR chord counter (`implements_incr` backend
  path), group save/restore in the backend.
- **Results** — SETEX + PUBLISH, native join via one pattern subscription
  (no per-task SUBSCRIBE on the producer path), auto-expire.
- **Large payloads** — BEAT values cap at 1 MiB; payloads/results over
  700 KB are chunked transparently.

## Durability

Per-op WAL levels. Enqueue, bindings, result set and chord INCR are L2:
acknowledged only after the WAL record is written to the kernel, so they
survive SIGKILL — a stronger per-ack guarantee than Redis AOF `everysec`,
which can lose ~1 s of acked writes. Lease/claim/ack/requeue and result
delete/expire are L1 (ack without the kernel write, ~2 ms sync tick
flushes; losing one in an immediate crash only redelivers). `--no-wal` on
the server is the ephemeral mode, comparable to Redis with no persistence.

Kill-9 verified in CI: queued L2 work and results survive broker SIGKILL,
all unacked tasks redeliver, acked tasks may redeliver (at-least-once).

## Honest limits

- **Exactly-once is impossible** (same as Redis/RabbitMQ acks-late): kill a
  worker after execution but before ack and the task runs again.
- Slower than Redis in our bench: 0.88–0.90× throughput at 4 workers/100 B,
  low-load total p50 2.14 vs 1.33 ms. See [BENCHMARKS.md](BENCHMARKS.md).
- FIFO is approximate within an 8-candidate claim window.
- No batch publish, no async/event-loop transport (`asynchronous=False`).
- Headers exchange, `exchange_bind`, queue TTL/expires, per-message TTL
  (except fanout copies) and dead-letter routing are not implemented. No DLQ.
- Auth/TLS not wired; the URL has no credential handling.
- Single BEAT node only; no cluster/failover semantics tested.
- 1 MiB payloads cost more broker memory than Redis (chunked values).

## Develop / verify

```sh
python3 -m venv .venv && .venv/bin/pip install 'celery[redis]' psutil
BEAT_BIN=/path/to/beat-zig   # from the BEAT repo build

# unit tests (15) against a live BEAT on 127.0.0.1:15555
"$BEAT_BIN" --port 15555 --data-dir /tmp/beat-data &
BEAT_TEST_ADDR=127.0.0.1:15555 .venv/bin/python -m unittest discover tests -v

# live integration (7 checks) and kill durability, each starts its own broker
BEAT_BIN="$BEAT_BIN" .venv/bin/python bench/integration.py --broker beat --backend beat
BEAT_BIN="$BEAT_BIN" .venv/bin/python bench/kill_durability.py

# bench vs Redis (needs redis-server on PATH for the Redis side)
BEAT_BIN="$BEAT_BIN" .venv/bin/python bench/bench.py --broker beat --backend beat --workers 4 --tasks 2000 --payload 100
.venv/bin/python bench/bench.py --broker redis --backend redis --workers 4 --tasks 2000 --payload 100
```

## License

MIT. See [LICENSE](LICENSE).
