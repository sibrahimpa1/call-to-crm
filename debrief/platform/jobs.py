"""Background jobs. Enqueue with an idempotency key and the same work is never queued twice.
A worker runs due jobs; a failure is retried with exponential backoff until max_attempts, then it
is parked as dead for a person to retry or drop from the admin view. Errors that can't succeed
on retry (bad input, permission) raise Permanent and go straight to dead.

A claimed job carries a lease. If the process dies mid-job, another run picks the job up when the lease
ends; what the first run wrote was in one transaction with its 'done' mark, so it was rolled back."""
import json
import logging
import traceback

log = logging.getLogger("jobs")


class Permanent(Exception):
    """Retrying won't help."""


class LeaseLost(Exception):
    """Another worker took this job over."""


class Jobs:
    def __init__(self, store, audit=None, base_delay=30.0, lease=120.0, unit=None):
        self.s, self.audit, self.base_delay, self.handlers = store, audit, base_delay, {}
        self.lease, self.unit, self.external = lease, unit or store.tx, set()

    def handler(self, kind, external=False):
        """external=True: the handler only calls another system, so it runs outside a database transaction."""
        def wrap(fn):
            self.handlers[kind] = fn
            if external:
                self.external.add(kind)
            return fn
        return wrap

    def enqueue(self, kind, payload, key=None, max_attempts=4, delay=0.0):
        now = self.s.clock()
        with self.s.tx():
            if key:
                row = self.s.x("SELECT id, status FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
                if row:
                    return {"id": row["id"], "status": row["status"], "duplicate": True}
            cur = self.s.x("INSERT INTO jobs (kind, payload, idempotency_key, status, max_attempts, run_after, created_at) VALUES (?,?,?,?,?,?,?)",
                           (kind, json.dumps(payload), key, "queued", max_attempts, now + delay, now))
            return {"id": cur.lastrowid, "status": "queued", "duplicate": False}

    def get(self, job_id):
        r = self.s.x("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return None if r is None else self._row(r)

    def _row(self, r):
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        d["result"] = json.loads(d["result"]) if d["result"] else None
        return d

    def list(self, status=None, limit=200):
        q, a = "SELECT * FROM jobs", []
        if status:
            q, a = q + " WHERE status=?", [status]
        return [self._row(r) for r in self.s.x(q + " ORDER BY id DESC LIMIT ?", a + [limit]).fetchall()]

    def counts(self):
        return {r[0]: r[1] for r in self.s.x("SELECT status, COUNT(*) FROM jobs GROUP BY status")}

    def _claim(self):
        """Take the next due job. A job still 'running' after its lease ran out was held by a process that died."""
        with self.s.tx():
            now = self.s.clock()
            for r in self.s.x("SELECT * FROM jobs WHERE status='running' AND COALESCE(lease_until, 0)<=? AND attempts>=max_attempts", (now,)).fetchall():
                self.s.x("UPDATE jobs SET status='dead', last_error=? WHERE id=?", ("the worker stopped during the last attempt", r["id"]))
                if self.audit:
                    self.audit.record("system", "job.dead", f"job:{r['id']}", {"kind": r["kind"], "error": "worker stopped"})
            r = self.s.x("""SELECT * FROM jobs WHERE (status IN ('queued','retry') AND run_after<=?) OR (status='running' AND COALESCE(lease_until, 0)<=?)
                            ORDER BY run_after, id LIMIT 1""", (now, now)).fetchone()
            if not r:
                return None
            self.s.x("UPDATE jobs SET status='running', attempts=attempts+1, lease_until=? WHERE id=?", (now + self.lease, r["id"]))
            job = self._row(r)
            job["attempts"] += 1
            return job

    def run_due(self, limit=100):
        """Run every job that is due now. Returns what happened, for logs and tests."""
        done = []
        for _ in range(limit):
            job = self._claim()
            if job is None:
                break
            done.append(self._run(job))
        return done

    def _finish(self, job, result):
        """Mark done only while this attempt still holds the job; a slow worker whose lease was taken over writes nothing."""
        if self.s.x("UPDATE jobs SET status='done', result=?, last_error=NULL, finished_at=? WHERE id=? AND status='running' AND attempts=?",
                    (json.dumps(result), self.s.clock(), job["id"], job["attempts"])).rowcount != 1:
            raise LeaseLost(f"job {job['id']} was taken over")

    def _run(self, job):
        fn = self.handlers.get(job["kind"])
        try:
            if fn is None:
                raise Permanent(f"no handler for {job['kind']}")
            if job["kind"] in self.external:         # a slow network call never holds the database
                result = fn(job["payload"], job)
                self._finish(job, result)
            else:                                    # what the job wrote and its 'done' commit together or not at all
                with self.unit():
                    result = fn(job["payload"], job)
                    self._finish(job, result)
            log.info("job done", extra={"ctx": {"job": job["id"], "kind": job["kind"], "attempt": job["attempts"]}})
            return {"id": job["id"], "status": "done"}
        except LeaseLost as e:
            log.warning("job lease lost", extra={"ctx": {"job": job["id"]}})
            return {"id": job["id"], "status": "lost", "error": str(e)}
        except Exception as e:  # noqa: BLE001 - every failure is recorded on the job
            permanent = isinstance(e, Permanent) or job["attempts"] >= job["max_attempts"]
            status = "dead" if permanent else "retry"
            delay = self.base_delay * (2 ** (job["attempts"] - 1))
            with self.s.tx():
                held = self.s.x("UPDATE jobs SET status=?, last_error=?, run_after=? WHERE id=? AND status='running' AND attempts=?",
                                (status, f"{type(e).__name__}: {e}"[:500], self.s.clock() + delay, job["id"], job["attempts"])).rowcount
                if held and status == "dead" and self.audit:
                    self.audit.record("system", "job.dead", f"job:{job['id']}", {"kind": job["kind"], "error": str(e)[:500]})
            log.warning("job failed", extra={"ctx": {"job": job["id"], "kind": job["kind"], "attempt": job["attempts"], "status": status, "error": str(e)}})
            if not isinstance(e, (Permanent, ConnectionError, TimeoutError, RuntimeError, ValueError, KeyError)):
                log.debug(traceback.format_exc())
            return {"id": job["id"], "status": status, "error": str(e)}

    def _operate(self, job_id, actor, action, sql, args):
        with self.s.tx():
            if self.get(job_id) is None:
                raise KeyError(job_id)
            if self.s.x(sql, args).rowcount != 1:
                raise ValueError(f"job {job_id} is {self.get(job_id)['status']}, so it can't be changed")
            if self.audit:
                self.audit.record(actor, action, f"job:{job_id}")

    def retry(self, job_id, actor="system"):
        self._operate(job_id, actor, "job.retry", "UPDATE jobs SET status='queued', run_after=?, attempts=0 WHERE id=? AND status='dead'", (self.s.clock(), job_id))

    def drop(self, job_id, actor="system"):
        self._operate(job_id, actor, "job.drop", "UPDATE jobs SET status='dropped', finished_at=? WHERE id=? AND status IN ('dead','queued','retry')", (self.s.clock(), job_id))
