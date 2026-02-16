# 视频文字摘取工具（MVP）中文说明

这是一个跨平台视频转文字服务，支持：

- 输入任意 `yt-dlp` 可解析视频链接
- 优先抓取平台字幕（CC/自动字幕）
- 无字幕时自动切换 `faster-whisper` 转录
- Whisper 支持 `fast / balanced / accurate` 质量档位与热词提示
- 输出 `txt`、`srt`、`json`
- `REST API + Swagger` 调用方式
- `Redis + RQ` 异步队列（支持重试）

## 1. 工作流程

1. API 接收任务（视频 URL、语言偏好等）。
2. Worker 先尝试字幕直取（快、便宜）。
3. 字幕不可用时，下载原始音频 -> `ffmpeg` 预处理到 16k 单声道 -> Whisper 转录。
4. 统一导出 `txt/srt/json` 结果。
5. 通过任务接口查询状态并下载文件。

## 2. 目录结构

- `api/`：FastAPI 接口与鉴权
- `worker/`：RQ worker 与任务执行
- `core/`：核心逻辑（yt-dlp、字幕解析、转录、输出、存储）
- `tests/`：测试用例
- `data/jobs/`：任务输出目录（每个任务一个子目录）

## 3. 环境准备

### 3.1 必备

- Docker + Docker Compose（推荐）
- 可联网访问目标视频站点
- 局域网调用场景下，确保 8000 端口可访问

### 3.2 Windows + RTX 3060（GPU 模式）

- 安装最新 NVIDIA 驱动
- Docker Desktop 开启 GPU 支持（WSL2 后端）
- 验证 `docker` 能识别 GPU（可选）

### 3.3 Mac mini（CPU 模式）

- 直接使用 CPU profile，无需 CUDA

### 3.4 隐私与安全（重要）

- 本项目默认不提交本地密钥与运行产物：`.env`、`data/jobs/*`
- 仓库中仅保留 `data/jobs/.gitkeep` 用于目录占位
- 请不要在文档、代码、配置中写入本机绝对路径（例如包含个人用户名或本机盘符的路径）
- 发布前建议执行敏感路径检查脚本（见下文“安全检查”）

## 4. 一键启动（Docker）

先准备 `.env`：

```bash
cd <project-root>
cp .env.example .env
```

建议至少修改：

- `API_KEY`
- `REDIS_URL`（默认 `redis://redis:6379/0`）
- `WHISPER_MODEL`（默认 `small`）

### 4.1 Mac mini（CPU）

```bash
cd <project-root>
docker compose --profile cpu up --build
```

### 4.2 Windows + 3060（GPU）

```bash
cd <project-root>
docker compose --profile gpu -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

启动后可访问：

- Swagger 文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/healthz`
- 网页操作台：`http://localhost:8000/ui`

## 5. 网页使用（推荐）

1. 打开 `http://localhost:8000/ui`
2. 在 `API Key` 输入框填写你 `.env` 中的 `API_KEY` 值
3. 填写 B 站视频链接（例如 `https://www.bilibili.com/video/BV...`）
4. 点击“提交任务”
5. 等待状态变为 `succeeded`
6. 任务成功后直接在网页查看“全文 + 分段”，支持搜索与复制
7. 按需下载 `TXT / SRT / JSON`

说明：

- 这个 `API Key` 是你自己服务的访问口令，不是 OpenAI Key。
- 网页只是把你填的 key 放到请求头 `X-API-Key` 调本服务，不会自动写入 Git。

## 6. API 使用说明

除 `/healthz` 和 `/readyz` 外，其余接口都需要请求头：

`X-API-Key: 你的API_KEY`

### 5.1 创建任务

`POST /v1/jobs`

示例：

```bash
curl -X POST "http://localhost:8000/v1/jobs" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-this-key" \
  -d '{
    "url": "https://www.youtube.com/watch?v=xxxx",
    "preferred_langs": ["zh-Hans", "zh", "en"],
    "force_whisper": false,
    "output_formats": ["txt", "srt", "json"],
    "whisper_language": null,
    "quality_preset": "balanced",
    "vocab_hints": ["LoRA", "蒸馏", "推理加速"],
    "priority": "normal"
  }'
```

返回示例：

```json
{
  "job_id": "3f8f1c3e-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "status": "queued",
  "created_at": "2026-02-16T12:00:00+00:00"
}
```

### 5.2 查询任务状态

`GET /v1/jobs/{job_id}`

```bash
curl -H "X-API-Key: change-this-key" \
  "http://localhost:8000/v1/jobs/<job_id>"
```

状态值：

- `queued`
- `running`
- `succeeded`
- `failed`

额外字段：

- `queue_health`：队列健康状态
- `ok`：任务在队列/注册表中可追踪
- `unknown`：任务刚入队（宽限期内）或暂时无法判定
- `orphaned`：检测到孤儿任务，系统会自动标记为 `failed`
- `transcriber_model`：实际使用的 Whisper 模型（例如 `medium`）
- `transcriber_device`：实际使用设备（`cpu/cuda`）

### 5.3 获取产物列表

`GET /v1/jobs/{job_id}/artifacts`

```bash
curl -H "X-API-Key: change-this-key" \
  "http://localhost:8000/v1/jobs/<job_id>/artifacts"
```

### 5.4 下载结果文件

`GET /v1/jobs/{job_id}/result?format=txt|srt|json`

```bash
curl -H "X-API-Key: change-this-key" \
  "http://localhost:8000/v1/jobs/<job_id>/result?format=txt" -o result.txt
```

### 5.5 在线预览结果（不下载文件）

`GET /v1/jobs/{job_id}/preview`

返回：

- `plain_text`：全文文本
- `segments`：分段列表（`index/start/end/text`）
- `video_url`：原视频链接（用于网页“按时间跳转”）

```bash
curl -H "X-API-Key: change-this-key" \
  "http://localhost:8000/v1/jobs/<job_id>/preview"
```

## 7. 输出文件说明

每个任务会在 `data/jobs/<job_id>/` 生成结果：

- `result.txt`：纯文本
- `result.srt`：时间轴字幕
- `result.json`：结构化段落 + 视频元信息

## 8. 常用配置（.env）

- `API_KEY`：接口鉴权密钥
- `REDIS_URL`：Redis 地址
- `MAX_RETRIES`：失败重试次数（默认 2）
- `RETRY_BASE_SECONDS`：重试初始间隔（默认 5）
- `QUEUE_ORPHAN_GRACE_SECONDS`：孤儿任务判定宽限秒数（默认 20）
- `WHISPER_MODEL`：模型名（如 `small`、`medium`）
- `WHISPER_DEVICE`：`auto/cpu/cuda`
- `WHISPER_CPU_BALANCED_MODEL`：CPU 下 balanced 档模型（默认 `medium`）
- `WHISPER_GPU_BALANCED_MODEL`：GPU 下 balanced 档模型（默认 `medium`）
- `WHISPER_ACCURATE_MODEL`：accurate 档模型（默认 `large-v3`）
- `AUDIO_TARGET_SAMPLE_RATE`：预处理采样率（默认 `16000`）
- `AUDIO_FILTER_CHAIN`：ffmpeg 预处理滤镜链
- `RUN_PROFILE`：`cpu` 或 `gpu`

## 9. 本地开发运行（不走 Docker）

```bash
cd <project-root>
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 终端1：启动 API
uvicorn api.main:app --reload --port 8000

# 终端2：启动 worker（需先准备 redis）
python -m worker.run
```

## 10. 常见问题

1. 任务一直 `queued`
`worker` 未启动或 Redis 连接失败。先检查 `docker compose logs worker redis`。

2. GPU 没有被使用
确认是 `gpu` profile 启动，并且 Docker Desktop 的 GPU 支持已开启。

3. 返回 401/403
确认请求头 `X-API-Key` 存在且与 `.env` 的 `API_KEY` 一致。

4. 某些视频失败
可能是链接失效、地区限制、登录限制或 DRM，不在当前 MVP 支持范围。

5. 构建报错 `No matching distribution found for anyio`
先确认使用的是本项目目录下的 `Dockerfile`（基底应为 Python 3.12）。然后清缓存重建：

```bash
cd <project-root>
docker compose down
docker compose build --no-cache
docker compose --profile cpu up
```

6. 启动报错 `extra_forbidden`（`run_profile` / `compose_profiles`）
这是旧 `.env` 中包含了框架不识别的字段。最新版本已兼容忽略额外字段；如果你仍在使用旧镜像，请重建。并建议删除 `.env` 里的 `COMPOSE_PROFILES`。

7. API Key 会不会被上传到 Git
默认不会。本项目的 `.gitignore` 已忽略 `.env`。你可以用下面命令自检：

```bash
cd <project-root>
git check-ignore -v services/video-text-extractor/.env
git ls-files | rg "video-text-extractor/.env$"
```

如果第二条命令没有输出，就说明 `.env` 没被 Git 跟踪。

8. 任务长期 `queued`，但看起来没有在执行
系统会在默认 20 秒后进行“孤儿任务”检查：

- 如果 `queued` 且 `rq_job_id` 不在队列/注册表，会自动标记为 `failed`
- 错误码为 `JOB_ORPHANED`

可用下面命令做管理员排查：

```bash
cd <project-root>

# 1) 看业务任务状态（含 rq_job_id）
docker compose exec -T redis redis-cli HGETALL vte:job:<job_id>

# 2) 看队列长度
docker compose exec -T redis redis-cli LLEN rq:queue:jobs
docker compose exec -T redis redis-cli LLEN rq:queue:jobs_high

# 3) 看 worker 运行异常
docker compose logs -f worker
```

## 11. 安全检查（发布前必跑）

项目内置敏感路径扫描脚本，可在提交前或发布前执行：

```bash
cd <project-root>
bash scripts/check-sensitive-paths.sh
```

如果需要本地提交自动拦截（推荐）：

```bash
cd <project-root>
git config core.hooksPath .githooks
chmod +x .githooks/pre-commit
```
