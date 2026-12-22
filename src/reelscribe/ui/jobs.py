"""Background jobs for the web UI: one pipeline run each, with a progress log."""

from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import Settings, deep_merge
from ..errors import ReelscribeError
from ..pipeline import Pipeline
from ..templates import Template, template_from_text


class JobCancelled(ReelscribeError):
    pass


@dataclass
class Job:
    id: str
    request: Dict[str, Any]
    status: str = "queued"  # queued | running | done | failed | cancelled
    created: float = field(default_factory=time.time)
    finished: Optional[float] = None
    log: List[Dict[str, Any]] = field(default_factory=list)
    out_dir: Optional[Path] = None
    files: List[Dict[str, Any]] = field(default_factory=list)
    errors: Dict[str, str] = field(default_factory=dict)
    error: Optional[str] = None
    title: Optional[str] = None
    cancel_requested: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add_log(self, message: str) -> None:
        if self.cancel_requested:
            raise JobCancelled("Cancelled by user")
        with self.lock:
            self.log.append({"t": round(time.time() - self.created, 1), "msg": message})
            del self.log[:-500]

    def to_dict(self, with_log: bool = True) -> Dict[str, Any]:
        with self.lock:
            data = {
                "id": self.id,
                "status": self.status,
                "title": self.title or self.request.get("source"),
                "source": self.request.get("source"),
                "created": self.created,
                "finished": self.finished,
                "files": list(self.files),
                "errors": dict(self.errors),
                "error": self.error,
                "out_dir": str(self.out_dir) if self.out_dir else None,
            }
            if with_log:
                data["log"] = list(self.log)
            return data


def _clean_list(value: Any) -> List[str]:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


class JobManager:
    def __init__(self, settings: Settings, workers: int = 2) -> None:
        self.settings = settings
        self.jobs: Dict[str, Job] = {}
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="reelscribe-job")
        self._lock = threading.Lock()

    def submit(self, request: Dict[str, Any]) -> Job:
        source = str(request.get("source") or "").strip()
        if not source:
            raise ReelscribeError("A source (link, upload or file path) is required.")
        job = Job(id=uuid.uuid4().hex[:12], request=dict(request, source=source))
        with self._lock:
            self.jobs[job.id] = job
        self._pool.submit(self._run, job)
        return job

    def get(self, job_id: str) -> Optional[Job]:
        return self.jobs.get(job_id)

    def list(self) -> List[Dict[str, Any]]:
        jobs = sorted(self.jobs.values(), key=lambda j: j.created, reverse=True)
        return [j.to_dict(with_log=False) for j in jobs]

    def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job or job.status not in ("queued", "running"):
            return False
        job.cancel_requested = True
        if job.status == "queued":
            job.status = "cancelled"
        return True

    def shutdown(self) -> None:
        for job in self.jobs.values():
            job.cancel_requested = True
        self._pool.shutdown(wait=False)

    # -- running -------------------------------------------------------
    def _settings_for(self, req: Dict[str, Any]) -> Settings:
        review: Dict[str, Any] = {}
        if req.get("instructions"):
            review["extra_instructions"] = str(req["instructions"])
        if req.get("review_language"):
            review["language"] = str(req["review_language"])
        overrides: Dict[str, Any] = {"review": review} if review else {}
        return Settings(deep_merge(self.settings.data, overrides), self.settings.path)

    def _templates(self, req: Dict[str, Any]) -> List[Any]:
        out: List[Any] = []
        for item in req.get("templates") or []:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict) and str(item.get("content") or "").strip():
                out.append(template_from_text(str(item["content"]), str(item.get("name") or "custom")))
        return out

    def _run(self, job: Job) -> None:
        if job.cancel_requested:
            return
        job.status = "running"
        req = job.request
        try:
            pipe = Pipeline(self._settings_for(req), progress=job.add_log)
            outputs = _clean_list(req.get("outputs")) or None
            llms = _clean_list(req.get("llms"))
            templates = self._templates(req)
            if not llms and outputs:
                outputs = [o for o in outputs if o not in ("review", "template-review")]
            result = pipe.run(
                job.request["source"],
                outputs=outputs,
                llms=llms,
                templates=templates,
                transcriber=(str(req.get("transcriber") or "").strip() or None),
                language=(str(req.get("language") or "").strip() or None),
                use_cache=False if req.get("no_cache") else None,
            )
            job.out_dir = result.out_dir
            job.title = result.transcript.title
            job.errors = dict(result.errors)
            job.files = [
                {"name": p.name, "kind": kind, "size": p.stat().st_size}
                for kind, paths in result.files.items() for p in paths if p.exists()
            ]
            manifest = result.out_dir / "run.json"
            if manifest.exists():
                job.files.append({"name": "run.json", "kind": "manifest",
                                  "size": manifest.stat().st_size})
            job.status = "done"
            job.add_log("Finished")
        except JobCancelled:
            job.status = "cancelled"
        except ReelscribeError as exc:
            job.status, job.error = "failed", str(exc)
        except Exception as exc:  # unexpected: keep the server alive, show the error
            job.status, job.error = "failed", f"{type(exc).__name__}: {exc}"
            job.log.append({"t": 0, "msg": traceback.format_exc(limit=3)})
        finally:
            job.finished = time.time()

    def file_path(self, job: Job, name: str) -> Optional[Path]:
        """Resolve a result file by name, only inside the job's output folder."""
        if not job.out_dir or "/" in name or "\\" in name or name.startswith("."):
            return None
        allowed = {f["name"] for f in job.files}
        if name not in allowed:
            return None
        path = (job.out_dir / name).resolve()
        if job.out_dir.resolve() not in path.parents:
            return None
        return path if path.is_file() else None


def as_template(name: str, content: str) -> Template:
    return template_from_text(content, name)
