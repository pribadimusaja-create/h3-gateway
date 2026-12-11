"""Penyimpanan job sederhana: memori + file JSON (bertahan setelah restart gateway)."""
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any


class JobStore:
    def __init__(self, root: str, max_jobs: int = 2000):
        self.dir = Path(root) / "jobs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.files = Path(root) / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.max_jobs = max_jobs
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        for f in sorted(self.dir.glob("*.json")):
            try:
                j = json.loads(f.read_text())
                if j.get("status") in ("pending", "queued", "running"):
                    j.update(status="failed", error="gateway restart saat job berjalan")
                self._jobs[j["id"]] = j
            except Exception:
                pass

    def create(self, kind: str, params: dict, owner: str) -> dict:
        jid = f"{kind}_{uuid.uuid4().hex[:20]}"
        job = {"id": jid, "type": kind, "status": "pending", "created_at": int(time.time()), "started_at": None,
               "completed_at": None, "duration_s": None, "queue_position": None,
               "progress": 0, "stage": "Menunggu", "eta_s": None, "params": params,
               "owner": owner, "error": None, "outputs": []}
        with self._lock:
            self._jobs[jid] = job
        self._save(job)
        return job

    def get(self, jid: str) -> dict | None:
        return self._jobs.get(jid)

    def update(self, jid: str, **kw) -> dict:
        job = self._jobs[jid]
        if job.get("status") == "cancelled" and kw.get("status") not in (None, "cancelled"):
            kw.pop("status")
        job.update(kw)
        if kw.get("status") in ("completed", "failed", "cancelled"):
            job["completed_at"] = int(time.time())
            job["queue_position"] = None
        self._save(job)
        return job

    def _save(self, job: dict):
        (self.dir / f"{job['id']}.json").write_text(json.dumps(job, ensure_ascii=False))

    def list(self, owner: str, limit: int = 50) -> list[dict]:
        js = [j for j in self._jobs.values() if j["owner"] == owner]
        return sorted(js, key=lambda j: j["created_at"], reverse=True)[:limit]
