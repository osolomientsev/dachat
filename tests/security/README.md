# DAChat Security Test Suite

Async security tests using `aiohttp`. Tests cover authentication, injection attacks, access control, input validation, rate limiting, and data exposure.

## Usage

```bash
cd tests/security
pip install -r requirements.txt
python run_all.py --base-url http://localhost:8000
```

## Options

| Flag | Description |
|------|-------------|
| `--base-url` | Target URL (default: `http://localhost:8000`) |
| `--verbose` | Print detail line for each individual check |
| `--stop-on-fail` | Stop at first FAIL (not WARN) |

## Test Categories

| Module | Tests |
|--------|-------|
| `test_auth.py` | 1.1 Unauthenticated access · 1.2 Invalid token · 1.3 Expired session · 1.4 Cross-user data access |
| `test_injection.py` | 2.1 SQL injection · 2.2 XSS stored payloads · 2.3 Path traversal |
| `test_access_control.py` | 3.1 Non-member access · 3.2 Banned user · 3.3 Admin actions · 3.4 Privilege escalation · 3.5 DM access · 3.6 Attachment access |
| `test_input_validation.py` | 4.1 Message size · 4.2 File size · 4.3 Registration · 4.4 Room names |
| `test_rate_limiting.py` | 5.1 Login brute force · 5.2 Registration spam · 5.3 Message spam |
| `test_data_exposure.py` | 6.1 Password exposure · 6.2 Private data · 6.3 Deleted user · 6.4 Dev endpoint |

## Status Levels

- **PASS** — requirement satisfied
- **FAIL** — requirement violated or vulnerability found
- **WARN** — security best practice not met (not a stated requirement)
- **ERROR** — test could not run (connection error, setup failure)

## Notes

- Every test creates its own users with a random `sec_<uid>_` prefix
- All created test data is cleaned up via account deletion after each test
- Rate limiting tests (section 5) are WARN-only; absence of rate limiting is not a FAIL
- The `/api/dev/mailbox` endpoint is intentionally unauthenticated in dev; test 6.4 is WARN-only
- Message limit is 3000 characters (the actual backend limit); file limits are 3MB for images, 20MB for other files
