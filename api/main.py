from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from core.config import get_settings
from core.logging_utils import configure_logging
from core.queueing import enqueue_job, inspect_rq_job_health, should_fail_orphaned_job
from core.schemas import ArtifactsResponse, CreateJobRequest, CreateJobResponse, JobStatusResponse
from core.store import JobStore

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title=settings.app_name, version="0.1.0")
store = JobStore()

UI_HTML = """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>视频文字摘取工具</title>
  <style>
    :root { --bg:#0d1117; --panel:#161b22; --line:#30363d; --text:#e6edf3; --muted:#8b949e; --ok:#238636; --warn:#d29922; --err:#f85149; }
    body { margin:0; font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background:var(--bg); color:var(--text); }
    .wrap { max-width: 920px; margin: 24px auto; padding: 0 16px; }
    .card { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 16px; margin-bottom: 14px; }
    h1 { margin: 0 0 8px; font-size: 22px; }
    .muted { color: var(--muted); font-size: 13px; }
    .grid { display:grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .full { grid-column: 1 / -1; }
    label { display:block; font-size: 13px; margin-bottom: 6px; color: var(--muted); }
    input, select, button, textarea { width:100%; box-sizing: border-box; border:1px solid var(--line); border-radius: 8px; background:#0b0f14; color:var(--text); padding:10px; }
    textarea { min-height: 90px; resize: vertical; }
    button { background:#1f6feb; border-color:#1f6feb; cursor:pointer; font-weight:600; }
    button.secondary { background: transparent; border-color: var(--line); }
    .row { display:flex; gap: 8px; }
    .row > * { flex: 1; }
    .status { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; white-space: pre-wrap; font-size: 13px; }
    .ok { color: var(--ok); } .warn { color: var(--warn); } .err { color: var(--err); }
    .links button { width:auto; margin-right: 10px; }
    @media (max-width: 720px) { .grid { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>视频文字摘取工具</h1>
      <div class="muted">填入 B 站/YouTube 链接，提交后自动轮询任务状态，完成后直接下载 txt/srt/json。</div>
    </div>

    <div class="card">
      <div class="grid">
        <div class="full">
          <label>API Key（填你的 .env 里的 API_KEY）</label>
          <input id="apiKey" type="password" placeholder="例如：change-this-key" />
        </div>
        <div class="full">
          <label>视频链接</label>
          <input id="url" type="url" placeholder="https://www.bilibili.com/video/BV..." />
        </div>
        <div>
          <label>语言偏好（逗号分隔）</label>
          <input id="langs" type="text" value="zh-Hans,zh,en" />
        </div>
        <div>
          <label>优先级</label>
          <select id="priority">
            <option value="normal">normal</option>
            <option value="high">high</option>
          </select>
        </div>
        <div>
          <label>Whisper 语言（空=自动）</label>
          <input id="whisperLang" type="text" placeholder="如 zh / en，留空自动检测" />
        </div>
        <div>
          <label>强制走 Whisper</label>
          <select id="forceWhisper">
            <option value="false">false</option>
            <option value="true">true</option>
          </select>
        </div>
      </div>
      <div style="height: 10px"></div>
      <div class="row">
        <button id="submitBtn">提交任务</button>
        <button id="checkBtn" class="secondary">查询当前任务</button>
      </div>
      <div style="height: 10px"></div>
      <label>当前 Job ID</label>
      <input id="jobId" type="text" placeholder="提交任务后自动填充，也可手动粘贴已有 Job ID" />
    </div>

    <div class="card">
      <div id="status" class="status muted">等待提交任务...</div>
      <div style="height: 8px"></div>
      <div class="links" id="links"></div>
    </div>
  </div>

  <script>
    const $ = (id) => document.getElementById(id);
    const state = { timer: null };

    function apiHeaders() {
      const key = $("apiKey").value.trim();
      return key ? { "Content-Type": "application/json", "X-API-Key": key } : { "Content-Type": "application/json" };
    }

    function setStatus(text, level = "muted") {
      const box = $("status");
      box.className = `status ${level}`;
      box.textContent = text;
    }

    async function downloadWithAuth(jobId, fmt) {
      const res = await fetch(`/v1/jobs/${jobId}/result?format=${fmt}`, {
        headers: { "X-API-Key": $("apiKey").value.trim() }
      });
      if (!res.ok) {
        let detail = "下载失败";
        try {
          const payload = await res.json();
          detail = payload.detail || detail;
        } catch (_) {}
        throw new Error(detail);
      }
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objUrl;
      link.download = `${jobId}.${fmt}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(objUrl);
    }

    function renderLinks(jobId) {
      $("links").innerHTML = `
        <button id="dlTxt" class="secondary" type="button">下载 TXT</button>
        <button id="dlSrt" class="secondary" type="button">下载 SRT</button>
        <button id="dlJson" class="secondary" type="button">下载 JSON</button>
      `;
      $("dlTxt").onclick = async () => {
        try { await downloadWithAuth(jobId, "txt"); } catch (err) { setStatus("下载 TXT 失败: " + err.message, "err"); }
      };
      $("dlSrt").onclick = async () => {
        try { await downloadWithAuth(jobId, "srt"); } catch (err) { setStatus("下载 SRT 失败: " + err.message, "err"); }
      };
      $("dlJson").onclick = async () => {
        try { await downloadWithAuth(jobId, "json"); } catch (err) { setStatus("下载 JSON 失败: " + err.message, "err"); }
      };
    }

    async function fetchStatus(jobId) {
      const res = await fetch(`/v1/jobs/${jobId}`, { headers: { "X-API-Key": $("apiKey").value.trim() } });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || JSON.stringify(data));
      }
      return data;
    }

    function stopPolling() {
      if (state.timer) {
        clearInterval(state.timer);
        state.timer = null;
      }
    }

    function startPolling(jobId) {
      stopPolling();
      state.timer = setInterval(async () => {
        try {
          const data = await fetchStatus(jobId);
          setStatus(JSON.stringify(data, null, 2), data.status === "failed" ? "err" : (data.status === "succeeded" ? "ok" : "warn"));
          if (data.status === "succeeded") {
            renderLinks(jobId);
            stopPolling();
          }
          if (data.status === "failed") {
            const details = [data.error_code || "UNKNOWN_ERROR", data.error_message || "任务失败"].join(" | ");
            setStatus("任务失败，请修正后重新提交。\\n" + details + "\\n\\n" + JSON.stringify(data, null, 2), "err");
            stopPolling();
          }
        } catch (err) {
          setStatus("查询失败: " + err.message, "err");
          stopPolling();
        }
      }, 3000);
    }

    $("submitBtn").addEventListener("click", async () => {
      const url = $("url").value.trim();
      if (!url) {
        setStatus("请先填写视频链接。", "err");
        return;
      }

      const payload = {
        url,
        preferred_langs: $("langs").value.split(",").map((s) => s.trim()).filter(Boolean),
        force_whisper: $("forceWhisper").value === "true",
        output_formats: ["txt", "srt", "json"],
        whisper_language: $("whisperLang").value.trim() || null,
        priority: $("priority").value
      };

      setStatus("正在提交任务...", "warn");
      $("links").innerHTML = "";
      try {
        const res = await fetch("/v1/jobs", { method: "POST", headers: apiHeaders(), body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok) {
          throw new Error(data.detail || JSON.stringify(data));
        }
        $("jobId").value = data.job_id;
        setStatus("任务已提交:\\n" + JSON.stringify(data, null, 2), "ok");
        startPolling(data.job_id);
      } catch (err) {
        setStatus("提交失败: " + err.message, "err");
      }
    });

    $("checkBtn").addEventListener("click", async () => {
      const jobId = $("jobId").value.trim();
      if (!jobId) {
        setStatus("请先填写 Job ID。", "err");
        return;
      }
      try {
        const data = await fetchStatus(jobId);
        setStatus(JSON.stringify(data, null, 2), data.status === "failed" ? "err" : (data.status === "succeeded" ? "ok" : "warn"));
        if (data.status === "succeeded") {
          renderLinks(jobId);
        }
      } catch (err) {
        setStatus("查询失败: " + err.message, "err");
      }
    });
  </script>
</body>
</html>
"""


def _parse_datetime(raw: str | None) -> datetime:
    if not raw:
        return datetime.utcnow()
    return datetime.fromisoformat(raw)


def _seconds_since(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds()


def _heal_orphaned_job_if_needed(job_id: str, record: dict, store_obj: JobStore, grace_seconds: int) -> tuple[dict, str]:
    if record.get("status") != "queued":
        return record, "ok"

    age_seconds = _seconds_since(record.get("created_at"))
    if age_seconds is None or age_seconds < grace_seconds:
        return record, "unknown"

    try:
        queue_health, reason = inspect_rq_job_health(
            record.get("rq_job_id"),
            queue_names=[settings.queue_high, settings.queue_default],
        )
    except Exception:
        return record, "unknown"
    if not should_fail_orphaned_job(
        status=record.get("status", ""),
        age_seconds=age_seconds,
        grace_seconds=grace_seconds,
        queue_health=queue_health,
    ):
        return record, queue_health

    error_message = "Job missing in RQ queue/registry after enqueue"
    if reason:
        error_message = f"{error_message}: {reason}"

    store_obj.update_job(
        job_id,
        status="failed",
        progress=100,
        message="Failed",
        queue_health="orphaned",
        error_code="JOB_ORPHANED",
        error_message=error_message,
    )
    healed = store_obj.get_job(job_id) or record
    return healed, "orphaned"


@app.middleware("http")
async def api_key_middleware(request: Request, call_next):
    open_paths = {"/", "/ui", "/healthz", "/readyz", "/docs", "/openapi.json", "/docs/oauth2-redirect"}

    if request.url.path in open_paths or request.url.path.startswith("/redoc"):
        return await call_next(request)

    provided_key = request.headers.get("X-API-Key")
    if not provided_key:
        return JSONResponse(status_code=401, content={"detail": "Missing X-API-Key header"})

    if provided_key != settings.api_key:
        return JSONResponse(status_code=403, content={"detail": "Invalid API key"})

    return await call_next(request)


@app.get("/", include_in_schema=False)
def index() -> RedirectResponse:
    return RedirectResponse(url="/ui")


@app.get("/ui", response_class=HTMLResponse, include_in_schema=False)
def ui_page() -> HTMLResponse:
    return HTMLResponse(content=UI_HTML)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> dict[str, str]:
    try:
        store.redis.ping()
        return {"status": "ready"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}") from exc


@app.post("/v1/jobs", response_model=CreateJobResponse)
def create_job(payload: CreateJobRequest, x_api_key: str | None = Header(default=None)) -> CreateJobResponse:
    job_id = str(uuid4())
    payload_dict = payload.model_dump()

    store.create_job(job_id, payload_dict)

    try:
        enqueue_result = enqueue_job(job_id, payload.priority)
        store.update_job(
            job_id,
            rq_job_id=enqueue_result.rq_job_id,
            queue_name=enqueue_result.queue_name,
            queue_health="ok",
        )
    except Exception as exc:
        store.update_job(
            job_id,
            status="failed",
            progress=0,
            message="Failed to enqueue job",
            error_code="ENQUEUE_FAILED",
            error_message=str(exc),
        )
        raise HTTPException(status_code=500, detail=f"Failed to enqueue job: {exc}") from exc

    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=500, detail="Job was created but status record is missing")

    return CreateJobResponse(
        job_id=job_id,
        status=record["status"],
        created_at=_parse_datetime(record["created_at"]),
    )


@app.get("/v1/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(job_id: str, x_api_key: str | None = Header(default=None)) -> JobStatusResponse:
    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")

    healed_record, queue_health = _heal_orphaned_job_if_needed(
        job_id,
        record,
        store,
        grace_seconds=settings.queue_orphan_grace_seconds,
    )
    record = healed_record

    return JobStatusResponse(
        job_id=record["job_id"],
        status=record["status"],
        progress=record["progress"],
        message=record["message"],
        source=record["source"],
        language=record["language"],
        queue_health=queue_health if record["status"] == "queued" else (record.get("queue_health") or "ok"),
        error_code=record["error_code"],
        error_message=record["error_message"],
        created_at=_parse_datetime(record["created_at"]),
        updated_at=_parse_datetime(record["updated_at"]),
        artifacts=record["artifacts"],
    )


@app.get("/v1/jobs/{job_id}/artifacts", response_model=ArtifactsResponse)
def get_job_artifacts(job_id: str, x_api_key: str | None = Header(default=None)) -> ArtifactsResponse:
    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")

    return ArtifactsResponse(job_id=job_id, status=record["status"], artifacts=record["artifacts"])


@app.get("/v1/jobs/{job_id}/result")
def download_result(
    job_id: str,
    format: str = Query(alias="format", pattern="^(txt|srt|json)$"),
    x_api_key: str | None = Header(default=None),
):
    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")

    if record["status"] != "succeeded":
        raise HTTPException(status_code=409, detail=f"Job status is {record['status']}, result unavailable")

    file_path = store.get_artifact_path(job_id, format)
    if not file_path:
        raise HTTPException(status_code=404, detail=f"Result format '{format}' not found")

    media_types = {"txt": "text/plain", "srt": "application/x-subrip", "json": "application/json"}
    filename = f"{job_id}.{format}"
    return FileResponse(path=file_path, media_type=media_types[format], filename=filename)
