from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from core.config import get_settings
from core.logging_utils import configure_logging
from core.queueing import enqueue_job, inspect_rq_job_health, should_fail_orphaned_job
from core.schemas import (
    ArtifactsResponse,
    CreateJobRequest,
    CreateJobResponse,
    JobPreviewResponse,
    JobStatusResponse,
    PreviewSegment,
)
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
    :root {
      --bg:#0d1117;
      --panel:#161b22;
      --line:#30363d;
      --text:#e6edf3;
      --muted:#8b949e;
      --ok:#238636;
      --warn:#d29922;
      --err:#f85149;
      --accent:#1f6feb;
      --chip:#0b0f14;
    }
    body { margin:0; font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background:var(--bg); color:var(--text); }
    .wrap { max-width: 1120px; margin: 24px auto; padding: 0 16px; }
    .card { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 16px; margin-bottom: 14px; }
    h1 { margin: 0 0 8px; font-size: 22px; }
    .muted { color: var(--muted); font-size: 13px; }
    .grid { display:grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .preview-grid { display:grid; grid-template-columns: 1fr 1fr; gap: 12px; align-items: start; }
    .full { grid-column: 1 / -1; }
    label { display:block; font-size: 13px; margin-bottom: 6px; color: var(--muted); }
    input, select, button, textarea {
      width:100%;
      box-sizing: border-box;
      border:1px solid var(--line);
      border-radius: 8px;
      background:var(--chip);
      color:var(--text);
      padding:10px;
    }
    textarea { min-height: 260px; resize: vertical; line-height: 1.6; }
    button { background:var(--accent); border-color:var(--accent); cursor:pointer; font-weight:600; }
    button.secondary { background: transparent; border-color: var(--line); }
    button.ghost { background: var(--chip); border-color: var(--line); }
    .row { display:flex; gap: 8px; }
    .row > * { flex: 1; }
    .status { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; white-space: pre-wrap; font-size: 13px; }
    .status-box { max-height: 220px; overflow: auto; }
    .ok { color: var(--ok); } .warn { color: var(--warn); } .err { color: var(--err); }
    .links button { width:auto; margin-right: 10px; }
    .meta { display:flex; gap:8px; flex-wrap:wrap; margin-bottom: 8px; }
    .tag { border:1px solid var(--line); border-radius: 999px; padding:2px 10px; font-size: 12px; color: var(--muted); }
    .seg-list { max-height: 420px; overflow:auto; border:1px solid var(--line); border-radius:8px; }
    .seg-item { padding:10px; border-bottom:1px solid var(--line); }
    .seg-item:last-child { border-bottom:none; }
    .seg-time { color: var(--muted); font-size: 12px; margin-bottom: 4px; }
    .seg-text { white-space: pre-wrap; }
    .seg-actions { margin-top: 8px; display:flex; gap:8px; }
    mark { background: rgba(210, 153, 34, 0.35); color: var(--text); border-radius: 3px; padding: 0 2px; }
    @media (max-width: 900px) {
      .grid { grid-template-columns: 1fr; }
      .preview-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>视频文字摘取工具</h1>
      <div class="muted">提交链接后自动轮询任务。完成后可在网页直接阅读全文/分段，支持搜索、复制和时间戳跳转。</div>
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
          <label>质量档位</label>
          <select id="qualityPreset">
            <option value="fast">fast（快）</option>
            <option value="balanced" selected>balanced（平衡）</option>
            <option value="accurate">accurate（高精度）</option>
          </select>
        </div>
        <div>
          <label>强制走 Whisper</label>
          <select id="forceWhisper">
            <option value="false">false</option>
            <option value="true">true</option>
          </select>
        </div>
        <div class="full">
          <label>热词提示（逗号分隔，可选）</label>
          <input id="vocabHints" type="text" placeholder="例如：大模型, 蒸馏, LoRA, 推理加速" />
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
      <div id="status" class="status status-box muted">等待提交任务...</div>
      <div style="height: 8px"></div>
      <div class="links" id="links"></div>
    </div>

    <div class="card">
      <div class="row">
        <div>
          <h2 style="margin:0 0 8px;font-size:18px;">结果预览</h2>
          <div class="muted">任务成功后可直接查看文本，不需要去文件管理器找结果文件。</div>
        </div>
      </div>
      <div style="height:10px"></div>
      <div class="row">
        <input id="searchInput" type="text" placeholder="搜索关键词（只过滤分段列表）" />
        <button id="applySearchBtn" class="ghost" type="button">搜索</button>
        <button id="clearSearchBtn" class="ghost" type="button">清空</button>
      </div>
      <div style="height:10px"></div>
      <div class="row">
        <button id="loadPreviewBtn" class="secondary" type="button">加载预览</button>
        <button id="copyAllBtn" class="secondary" type="button">复制全文</button>
      </div>
      <div style="height:10px"></div>
      <div class="meta" id="previewMeta"></div>
      <div class="preview-grid">
        <div>
          <label>全文</label>
          <textarea id="plainText" readonly placeholder="任务完成后会自动显示全文"></textarea>
        </div>
        <div>
          <label>分段</label>
          <div id="segmentList" class="seg-list muted">暂无分段数据</div>
        </div>
      </div>
    </div>
  </div>

  <script>
    const $ = (id) => document.getElementById(id);
    const state = { timer: null, preview: null };

    function apiHeaders() {
      const key = $("apiKey").value.trim();
      return key ? { "Content-Type": "application/json", "X-API-Key": key } : { "Content-Type": "application/json" };
    }

    function setStatus(text, level = "muted") {
      const box = $("status");
      box.className = `status status-box ${level}`;
      box.textContent = text;
    }

    function escapeHtml(value) {
      return value
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
    }

    function formatSecondsToClock(sec) {
      const total = Math.max(0, Math.floor(sec));
      const h = String(Math.floor(total / 3600)).padStart(2, "0");
      const m = String(Math.floor((total % 3600) / 60)).padStart(2, "0");
      const s = String(total % 60).padStart(2, "0");
      return `${h}:${m}:${s}`;
    }

    function highlightText(text, keyword) {
      const safe = escapeHtml(text);
      if (!keyword) return safe;
      const escapedKeyword = keyword
        .split("")
        .map((ch) => "\\\\^$.*+?()[]{}|".includes(ch) ? `\\\\${ch}` : ch)
        .join("");
      const re = new RegExp(escapedKeyword, "ig");
      return safe.replace(re, (m) => `<mark>${m}</mark>`);
    }

    async function copyText(value) {
      if (!value) return;
      try {
        await navigator.clipboard.writeText(value);
      } catch (_) {
        const area = document.createElement("textarea");
        area.value = value;
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        area.remove();
      }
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

    async function fetchPreview(jobId) {
      const res = await fetch(`/v1/jobs/${jobId}/preview`, { headers: { "X-API-Key": $("apiKey").value.trim() } });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || JSON.stringify(data));
      }
      return data;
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

    function renderPreviewMeta(preview) {
      const tags = [];
      if (preview.source) tags.push(`来源: ${preview.source}`);
      if (preview.language) tags.push(`语言: ${preview.language}`);
      tags.push(`分段: ${preview.segments.length}`);
      $("previewMeta").innerHTML = tags.map((item) => `<span class="tag">${escapeHtml(item)}</span>`).join("");
    }

    function renderSegments() {
      const holder = $("segmentList");
      const preview = state.preview;
      if (!preview || !preview.segments || !preview.segments.length) {
        holder.className = "seg-list muted";
        holder.textContent = "暂无分段数据";
        return;
      }

      const keyword = $("searchInput").value.trim();
      const filtered = keyword
        ? preview.segments.filter((seg) => seg.text.toLowerCase().includes(keyword.toLowerCase()))
        : preview.segments;

      if (!filtered.length) {
        holder.className = "seg-list muted";
        holder.textContent = "没有匹配该关键词的分段";
        return;
      }

      holder.className = "seg-list";
      holder.innerHTML = filtered.map((seg) => {
        const startClock = formatSecondsToClock(seg.start);
        const endClock = formatSecondsToClock(seg.end);
        const jumpUrl = preview.video_url
          ? `${preview.video_url}${preview.video_url.includes("?") ? "&" : "?"}t=${Math.floor(seg.start)}`
          : "";
        return `
          <div class="seg-item">
            <div class="seg-time">#${seg.index} | ${startClock} - ${endClock}</div>
            <div class="seg-text">${highlightText(seg.text, keyword)}</div>
            <div class="seg-actions">
              <button class="ghost" type="button" data-copy-ts="${startClock}">复制时间戳</button>
              ${jumpUrl ? `<button class="ghost" type="button" data-jump-url="${escapeHtml(jumpUrl)}">定位链接</button>` : ""}
            </div>
          </div>
        `;
      }).join("");

      holder.querySelectorAll("[data-copy-ts]").forEach((node) => {
        node.addEventListener("click", async () => {
          await copyText(node.getAttribute("data-copy-ts"));
          setStatus("已复制时间戳。", "ok");
        });
      });
      holder.querySelectorAll("[data-jump-url]").forEach((node) => {
        node.addEventListener("click", () => {
          const url = node.getAttribute("data-jump-url");
          if (url) {
            window.open(url, "_blank");
          }
        });
      });
    }

    async function loadPreview(jobId) {
      const data = await fetchPreview(jobId);
      state.preview = data;
      $("plainText").value = data.plain_text || "";
      renderPreviewMeta(data);
      renderSegments();
    }

    function startPolling(jobId) {
      stopPolling();
      state.timer = setInterval(async () => {
        try {
          const data = await fetchStatus(jobId);
          setStatus(JSON.stringify(data, null, 2), data.status === "failed" ? "err" : (data.status === "succeeded" ? "ok" : "warn"));
          if (data.status === "succeeded") {
            renderLinks(jobId);
            await loadPreview(jobId);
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
        quality_preset: $("qualityPreset").value,
        vocab_hints: $("vocabHints").value.split(",").map((s) => s.trim()).filter(Boolean),
        priority: $("priority").value
      };

      setStatus("正在提交任务...", "warn");
      $("links").innerHTML = "";
      $("previewMeta").innerHTML = "";
      $("plainText").value = "";
      $("segmentList").className = "seg-list muted";
      $("segmentList").textContent = "暂无分段数据";
      state.preview = null;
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
          await loadPreview(jobId);
        }
      } catch (err) {
        setStatus("查询失败: " + err.message, "err");
      }
    });

    $("applySearchBtn").addEventListener("click", () => renderSegments());
    $("clearSearchBtn").addEventListener("click", () => {
      $("searchInput").value = "";
      renderSegments();
    });
    $("searchInput").addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        renderSegments();
      }
    });
    $("copyAllBtn").addEventListener("click", async () => {
      await copyText($("plainText").value);
      setStatus("已复制全文。", "ok");
    });
    $("loadPreviewBtn").addEventListener("click", async () => {
      const jobId = $("jobId").value.trim();
      if (!jobId) {
        setStatus("请先填写 Job ID。", "err");
        return;
      }
      try {
        await loadPreview(jobId);
        setStatus("预览加载完成。", "ok");
      } catch (err) {
        setStatus("加载预览失败: " + err.message, "err");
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


def _read_json_file(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fp:
        return json.load(fp)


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
        transcriber_model=record.get("transcriber_model"),
        transcriber_device=record.get("transcriber_device"),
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


@app.get("/v1/jobs/{job_id}/preview", response_model=JobPreviewResponse)
def get_job_preview(job_id: str, x_api_key: str | None = Header(default=None)) -> JobPreviewResponse:
    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")
    if record["status"] != "succeeded":
        raise HTTPException(status_code=409, detail=f"Job status is {record['status']}, preview unavailable")

    txt_path = store.get_artifact_path(job_id, "txt")
    json_path = store.get_artifact_path(job_id, "json")
    if not txt_path or not json_path:
        raise HTTPException(status_code=404, detail="Preview requires txt and json artifacts")

    payload = _read_json_file(json_path)
    plain_text = txt_path.read_text(encoding="utf-8")

    raw_segments = payload.get("segments") or []
    segments = [
        PreviewSegment(
            index=int(item.get("index") or idx + 1),
            start=float(item.get("start") or 0.0),
            end=float(item.get("end") or 0.0),
            text=str(item.get("text") or "").strip(),
        )
        for idx, item in enumerate(raw_segments)
        if str(item.get("text") or "").strip()
    ]
    video = payload.get("video") or {}

    return JobPreviewResponse(
        job_id=job_id,
        source=payload.get("source"),
        language=payload.get("language"),
        video_url=video.get("webpage_url"),
        plain_text=plain_text,
        segments=segments,
    )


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
