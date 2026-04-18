# DAChat Load Tests

Five async load tests verifying non-functional requirements.

## How to run

```bash
cd tests/load
pip install -r requirements.txt
python run_all.py --base-url http://localhost:3000
```

Make sure the app is running (`docker-compose up`) before executing.

## Options

| Flag | Default | Description |
|------|---------|-------------|
| `--base-url` | `http://localhost:3000` | Target base URL |
| `--users` | `300` | WebSocket user count for Test 1 |
| `--verbose` | off | Print per-message / per-iteration detail |

## Individual tests

```bash
python test_concurrent_users.py --base-url http://localhost:3000 --users 300
python test_message_latency.py  --base-url http://localhost:3000
python test_presence_latency.py --base-url http://localhost:3000
python test_large_history.py    --base-url http://localhost:3000
python test_large_room.py       --base-url http://localhost:3000
```

## Pass criteria

| Test | Criterion |
|------|-----------|
| 1 — 300 concurrent users | 300/300 connected, 0 message errors |
| 2 — Message latency | avg < 3000 ms, P99 < 3000 ms |
| 3 — Presence latency | avg propagation < 2000 ms |
| 4 — Large history (10k msgs) | each page load < 2000 ms |
| 5 — 1000-user room | all messages delivered within 3000 ms |

## Expected output

```
========================================================
  DAChat Load Test Results
========================================================
  Test 1: 300 Concurrent Users        PASS  (300/300 connected, ...)
  Test 2: Message Latency             PASS  (avg: 145ms, P99: 891ms)
  Test 3: Presence Latency            PASS  (online avg 203ms, ...)
  Test 4: Large History (10k msgs)    PASS  (page1 45ms, ...)
  Test 5: 1000-user Room              PASS  (avg delivery 312ms, ...)
========================================================
  Overall: 5/5 PASS
========================================================
```

## Notes

- Test users are created with prefix `lt1_` … `lt5_` and unique UUID suffixes.
- Users are logged out after each test but not deleted (no delete endpoint).
  Re-running creates fresh users each time with no conflicts.
- Test 5 registers 1000 users — allow ~60–90 s for setup on a local machine.
