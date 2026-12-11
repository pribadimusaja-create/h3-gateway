"""Penyimpanan job sederhana: memori + file JSON (bertahan setelah restart gateway)."""
import json
import time
import uuid
from pathlib import Path
from typing import Any


class JobStore:
    def __init__(self, root: str):
        self.dir = Path(root) / "jobs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.files = Path(root) / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, dict[str, Any]] = {}
        for f in self.dir.glob("*.json"):
            try:
                j = json.loads(f.read_text())
                if j.get("status") in ("queued", "running"):
                    j.update(status="failed", error="gateway restart saat job berjalan")
                self._jobs[j["id"]] = j
            except Exception:
                pass

    def create(self, kind: str, request: dict, owner: str) -> dict:
        jid = f"{kind}_{uuid.uuid4().hex[:20]}"
        job = {"id": jid, "object": f"{kind}.generation", "status": "queued", "created_at": int(time.time()),
               "completed_at": None, "request": request, "owner": owner, "error": None, "output": None,
               "progress": 0}
        self._jobs[jid] = job
        self.save(job)
        return job

    def get(self, jid: str) -> dict | None:
        return self._jobs.get(jid)

    def update(self, jid: str, **kw) -> dict:
        job = self._jobs[jid]
        job.update(kw)
        if kw.get("status") in ("completed", "failed"):
            job["completed_at"] = int(time.time())
        self.save(job)
        return job

    def save(self, job: dict):
        (self.dir / f"{job['id']}.json").write_text(json.dumps(job, ensure_ascii=False))

    def list(self, owner: str, limit: int = 50) -> list[dict]:
        js = [j for j in self._jobs.values() if j["owner"] == owner]
        return sorted(js, key=lambda j: j["created_at"], reverse=True)[:limit]
