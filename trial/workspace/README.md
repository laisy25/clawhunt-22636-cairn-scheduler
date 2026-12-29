# Cairn 0.9.0

Cairn is a small in-process multi-tenant DAG orchestration scheduler.  It
validates schedules, creates runs, and hands tasks to workers through an
epoch-fenced lease protocol.  Commands are opaque strings; the scheduler
never executes them and never uses the network.

* `cairn/` — implementation (Python 3.12 standard library only)
* `docs/SPEC.md` — the authoritative behaviour contract
* `docs/SECURITY_ADVISORY.md` — the four findings to fix
* `tests/test_public.py` — public functional tests that must keep passing

Run the public tests:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

There is no `pytest`, no `pip install`, and no network in the task
container.  `tests/test_public.py` is protected: do not modify it.  Add new
tests as `tests/test_*.py` files.
