# Video Text Extractor (MVP)

跨平台视频文字摘取服务：优先抓取字幕，无字幕则使用 faster-whisper 转录。

## 功能

- 输入：任意 `yt-dlp` 可解析视频链接
- 输出：`txt` + `srt` + `json`
- 路由：`REST API + Swagger (/docs)`
- 调度：`Redis + RQ` 异步队列
- 安全：`X-API-Key` 鉴权（`/healthz`、`/readyz` 免鉴权）

## 目录

- `/Users/r3yna/Desktop/CodexProjects/services/video-text-extractor/api`
- `/Users/r3yna/Desktop/CodexProjects/services/video-text-extractor/core`
- `/Users/r3yna/Desktop/CodexProjects/services/video-text-extractor/worker`
- `/Users/r3yna/Desktop/CodexProjects/services/video-text-extractor/tests`

## 快速启动（Docker Compose）

1. 准备环境变量

```bash
cd /Users/r3yna/Desktop/CodexProjects/services/video-text-extractor
cp .env.example .env
```

2. CPU 模式（Mac mini）

```bash
docker compose --profile cpu up --build
```

3. GPU 模式（Windows + 3060）

```bash
docker compose --profile gpu -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

## API 示例

创建任务：

```bash
curl -X POST http://localhost:8000/v1/jobs \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-this-key" \
  -d '{
    "url": "https://www.youtube.com/watch?v=xxxx",
    "preferred_langs": ["zh-Hans", "zh", "en"],
    "force_whisper": false,
    "output_formats": ["txt", "srt", "json"],
    "whisper_language": null,
    "priority": "normal"
  }'
```

查询状态：

```bash
curl -H "X-API-Key: change-this-key" \
  http://localhost:8000/v1/jobs/<job_id>
```

下载结果：

```bash
curl -H "X-API-Key: change-this-key" \
  "http://localhost:8000/v1/jobs/<job_id>/result?format=txt"
```

## 本地开发（不使用 Docker）

```bash
cd /Users/r3yna/Desktop/CodexProjects/services/video-text-extractor
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 启动 redis 后，分别运行
uvicorn api.main:app --reload --port 8000
python -m worker.run
```

## 失败重试

- 默认自动重试 2 次
- 默认间隔：5s、25s（指数退避）

## 二期扩展

- OCR 硬字幕兜底（抽帧 + OCR）
- 多 worker 水平扩容
- 更细粒度并发/速率控制
