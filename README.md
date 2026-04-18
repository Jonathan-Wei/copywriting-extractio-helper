# Media Processor

**音视频下载 + ASR 转写一体化服务**

支持抖音、B站、小红书、YouTube 等平台视频下载，提取音频后通过 FunASR 进行语音识别，返回纯文本或带时间戳的字幕。

---

## 目录

- [功能特性](#功能特性)
- [技术栈](#技术栈)
- [快速开始](#快速开始)
- [本地开发](#本地开发)
- [Docker 部署](#docker-部署)
- [Kubernetes 部署](#kubernetes-部署)
- [配置参考](#配置参考)
- [CLI 使用](#cli-使用)
- [API 接口](#api-接口)
- [使用示例](#使用示例)

---

## 功能特性

| 功能 | 说明 |
|------|------|
| 视频下载 | yt-dlp 驱动，支持抖音、B站、小红书、YouTube 等平台 |
| 音频提取 | ffmpeg 标准化（16kHz / 单声道 / WAV） |
| ASR 转写 | 本地 FunASR 模型 或 远程 FunASR API |
| 多格式输出 | 纯文本、JSON 带时间戳、SRT 字幕、VTT 字幕 |
| API 服务 | FastAPI 异步接口，支持文件上传和 URL 直传 |
| 容器化 | Docker / Docker Compose / Kubernetes |
| 双模式切换 | 运行时热切换 local / remote ASR |

---

## 技术栈

| 层级 | 技术 |
|------|------|
| 下载引擎 | yt-dlp |
| 音视频处理 | ffmpeg |
| ASR 本地模型 | FunASR (SenseVoiceSmall) |
| ASR 远程服务 | FunASR HTTP API |
| Web 框架 | FastAPI + uvicorn |
| CLI 框架 | Click |
| 日志 | loguru |
| 容器化 | Docker, Docker Compose, Kubernetes |

---

## 快速开始

### 前置依赖

- Python 3.10+
- ffmpeg（系统安装）

```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt install ffmpeg

# Windows: 下载 ffmpeg 二进制并加入 PATH
```

### 安装与运行

```bash
# 1. 克隆项目
cd /path/to/media-processor

# 2. 安装依赖
pip install -r requirements.txt
pip install FunASR

# 3. 配置（复制并修改）
cp .env.docker .env

# 4. 启动 API 服务
python -m uvicorn api_server:app --host 0.0.0.0 --port 8000

# 5. 或使用 CLI
python main.py process "https://www.bilibili.com/video/BVxxxxxx"
```

服务启动后访问 `http://localhost:8000/docs` 查看交互式 API 文档。

---

## 本地开发

### 项目结构

```
media-processor/
├── main.py                 # CLI 入口
├── api_server.py           # FastAPI 服务
├── src/
│   ├── config.py           # 配置管理
│   ├── media_processor.py  # 核心下载/音频提取
│   ├── unified_asr.py      # ASR 统一客户端（local/remote）
│   ├── processor.py         # 流水线调度器
│   └── models.py            # 数据模型
├── cli/
│   └── __init__.py          # CLI 命令定义
├── docker/
│   ├── nginx.conf
│   └── nginx.d/
├── k8s/                    # Kubernetes 部署配置
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── .env                    # 环境变量（需创建）
```

### 环境变量

```bash
# .env 文件示例
# ASR 模式: local（本地模型）或 remote（远程API）
ASR_MODE=remote

# 远程 ASR 地址
ASR_SERVICE_URL=http://127.0.0.1:7861
ASR_API_KEY=

# 本地 ASR 配置
LOCAL_ASR_MODEL=iic/SenseVoiceSmall
LOCAL_ASR_DEVICE=cpu

# 默认识言（auto/zh/en/ja/ko/yue）
ASR_LANGUAGE=auto

# 默认画质（best/1080p/720p/480p）
DEFAULT_VIDEO_QUALITY=480p

# 路径配置
DOWNLOAD_PATH=./downloads
TEMP_PATH=./temp
```

### 运行模式

| 模式 | 说明 | 使用场景 |
|------|------|---------|
| `remote` | 调用远程 FunASR HTTP API | 生产推荐，低资源占用 |
| `local` | 本地加载 FunASR 模型 | 无外网访问时，CPU/GPU 均可 |

运行时切换模式：

```bash
# CLI
python main.py transcribe "视频URL" --local   # 本地模型
python main.py transcribe "视频URL" --remote  # 远程 API

# API（热切换）
curl -X POST http://localhost:8000/switch-mode -F "mode=local"
```

---

## Docker 部署

### 构建镜像

```bash
# CPU 版本
docker build --target runtime \
  -t media-processor:latest .

# GPU 版本（需要 NVIDIA GPU + nvidia-container-toolkit）
docker build --target gpu-runtime \
  -t media-processor:gpu .
```

### 启动服务

```bash
# 1. 复制并修改配置
cp .env.docker .env

# 2. 启动（CPU）
docker compose up -d api

# 3. 带 Nginx 反代（生产）
docker compose up -d api nginx

# 4. 查看日志
docker compose logs -f api
```

### 访问地址

| 服务 | 地址 |
|------|------|
| API 文档 | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| 健康检查 | http://localhost:8000/health |
| Nginx 反代 | http://localhost:80 |

### 上传到远程服务器

```bash
# 方式 A: tar 包 + scp
docker save media-processor:latest | gzip > media-processor.tar.gz
scp media-processor.tar.gz user@your-server:/opt/
ssh user@your-server "docker load < media-processor.tar.gz"

# 方式 B: 推送到镜像仓库
docker login registry.cn-hangzhou.aliyuncs.com
docker tag media-processor:latest registry.cn-hangzhou.aliyuncs.com/你的命名空间/media-processor:latest
docker push registry.cn-hangzhou.aliyuncs.com/你的命名空间/media-processor:latest
# 服务器上: docker pull registry.cn-hangzhou.aliyuncs.com/你的命名空间/media-processor:latest
```

服务器上还需要同步复制：`docker-compose.yml`、`.env`、`docker/` 目录。

---

## Kubernetes 部署

```bash
# 部署全部资源
kubectl apply -k k8s/

# 查看 Pod 状态
kubectl get pods -n media-processor

# 查看服务
kubectl get svc -n media-processor

# 查看日志
kubectl logs -n media-processor -l app=media-processor --follow
```

K8s 部署包包含：

- Namespace
- Deployment（HPA 自动扩缩容）
- Service（ClusterIP）
- Ingress
- ConfigMap
- PVC（持久化存储）
- RBAC

---

## 配置参考

### 全部配置项

| 环境变量 | 默认值 | 说明 |
|---------|--------|------|
| `ASR_MODE` | `remote` | ASR 模式：`local` 或 `remote` |
| `ASR_SERVICE_URL` | `http://127.0.0.1:7861` | 远程 ASR 服务地址 |
| `ASR_API_KEY` | `None` | API 密钥（可选） |
| `ASR_TIMEOUT` | `300` | ASR 请求超时（秒） |
| `ASR_LANGUAGE` | `auto` | 默认识别语言 |
| `LOCAL_ASR_MODEL` | `iic/SenseVoiceSmall` | 本地模型名称 |
| `LOCAL_ASR_DEVICE` | `cpu` | 本地推理设备（`cpu` / `cuda:0`） |
| `DEFAULT_VIDEO_QUALITY` | `480p` | 默认下载画质 |
| `DOWNLOAD_PATH` | `./downloads` | 下载文件存储路径 |
| `TEMP_PATH` | `./temp` | 临时文件路径 |
| `LOG_LEVEL` | `INFO` | 日志级别 |

### 支持的视频质量

| 值 | yt-dlp format string | 说明 |
|----|----------------------|------|
| `best` | `bestvideo*+bestaudio/best` | 最高画质 |
| `1080p` | `bestvideo[height<=1080]+...` | 不超过 1080p |
| `720p` | `bestvideo[height<=720]+...` | 不超过 720p |
| `480p` | `bestvideo[height<=480]+...` | 不超过 480p |

### ASR 语言

| 值 | 说明 |
|----|------|
| `auto` | 自动检测（推荐） |
| `zh` | 中文 |
| `en` | 英文 |
| `ja` | 日文 |
| `ko` | 韩文 |
| `yue` | 粤语 |

### B 站下载认证

将浏览器登录 B 站后的 Cookie 导出为 `cookies_bilibili.txt`（Netscape 格式），放到项目根目录，服务启动时会自动注入用于下载高清内容。

---

## CLI 使用

### 下载视频

```bash
python main.py download "https://www.bilibili.com/video/BVxxxxxx"
python main.py download "https://www.bilibili.com/video/BVxxxxxx" -q 720p
python main.py download "https://www.bilibili.com/video/BVxxxxxx" -o ./downloads/
```

### 转写音频（本地文件）

```bash
# 纯文本输出（默认）
python main.py transcribe ./audio.wav -f text

# JSON 带时间戳
python main.py transcribe ./audio.wav -f json

# SRT 字幕
python main.py transcribe ./audio.wav -f srt -o result.srt

# 指定语言
python main.py transcribe ./audio.wav -l zh
```

### 一体化处理（下载 + 转写）

```bash
# 下载视频 + 转写，输出 JSON
python main.py process "https://www.bilibili.com/video/BVxxxxxx"

# 指定画质和输出格式
python main.py process "https://www.bilibili.com/video/BVxxxxxx" \
  -q 720p -f srt -o result.srt

# 保存视频文件（默认下载后清理）
python main.py process "https://www.bilibili.com/video/BVxxxxxx" -s

# 使用本地模型
python main.py process "https://www.bilibili.com/video/BVxxxxxx" --local

# 详细日志
python main.py process "https://www.bilibili.com/video/BVxxxxxx" -v
```

### 查看媒体信息

```bash
python main.py info "https://www.bilibili.com/video/BVxxxxxx"
python main.py info ./video.mp4
```

---

## API 接口

基础 URL：`http://localhost:8000`

| 接口 | 方法 | 功能 |
|------|------|------|
| `/health` | GET | 健康检查 |
| `/process` | POST | 下载视频 + 转写（URL 直传） |
| `/asr` | POST | 上传音频文件转写 |
| `/transcribe/audio` | POST | 上传音频文件转写（别名） |
| `/transcribe/video` | POST | 上传视频文件转写 |
| `/switch-mode` | POST | 运行时切换 ASR 模式 |

交互式文档：`http://localhost:8000/docs`

### 请求示例

#### 下载视频 + 转写（最常用）

```bash
curl -X POST http://localhost:8000/process \
  -F "url=https://www.bilibili.com/video/BVxxxxxx"
```

返回完整 JSON：

```json
{
  "success": true,
  "media_info": {
    "duration": 120.5,
    "width": 1280,
    "height": 720
  },
  "asr": {
    "language": "zh",
    "duration": 120.5,
    "text": "欢迎来到本期视频...",
    "segments": [
      {"start": 0.0, "end": 3.5, "text": "欢迎来到本期视频"},
      {"start": 3.5, "end": 8.2, "text": "我们今天要聊的话题是..."}
    ]
  }
}
```

#### 只返回纯文本

```bash
curl -X POST http://localhost:8000/process \
  -F "url=https://www.bilibili.com/video/BVxxxxxx" \
  -F "response_format=text"
```

#### 上传音频转写

```bash
curl -X POST http://localhost:8000/asr \
  -F "file=@/path/to/audio.wav" \
  -F "language=auto"
```

#### 上传视频转写

```bash
curl -X POST http://localhost:8000/transcribe/video \
  -F "file=@/path/to/video.mp4" \
  -F "language=zh"
```

#### 切换 ASR 模式

```bash
# 切换为本地模型
curl -X POST http://localhost:8000/switch-mode -F "mode=local"

# 切换为远程 API
curl -X POST http://localhost:8000/switch-mode -F "mode=remote"
```

### 参数说明

| 参数 | 适用接口 | 可选值 | 默认值 | 说明 |
|------|---------|--------|--------|------|
| `url` | `/process` | - | **必填** | 视频链接 |
| `file` | `/asr`, `/transcribe/*` | - | **必填** | 上传文件 |
| `language` | 全部 | `auto`/`zh`/`en`/`ja`/`ko`/`yue` | `auto` | 识别语言 |
| `quality` | `/process` | `best`/`1080p`/`720p`/`480p` | `480p` | 下载画质 |
| `mode` | 全部 | `local`/`remote` | 环境变量配置 | ASR 模式 |
| `response_format` | 全部 | `full`/`text` | `full` | `full`=JSON, `text`=纯文本 |
| `save_media` | `/process` | `true`/`false` | `false` | 是否保留下载视频 |

---

## 使用示例

### 场景 1：抓取 B 站课程视频字幕

```bash
# 下载多个视频并转写为 SRT
for url in "https://www.bilibili.com/video/BV1xx411c7mD" \
           "https://www.bilibili.com/video/BV1xx411c7mE" \
           "https://www.bilibili.com/video/BV1xx411c7mF"; do
  python main.py process "$url" -q 480p -f srt -o "./字幕/$(basename $url).srt"
done
```

### 场景 2：批量处理本地视频

```bash
# 将目录下所有 mp4 转写为 JSON
for f in ./videos/*.mp4; do
  python main.py transcribe "$f" -f json -o "${f%.mp4}.json"
done
```

### 场景 3：作为 HTTP 服务嵌入其他系统

```python
import requests

# 调用 API
resp = requests.post(
    "http://localhost:8000/process",
    data={"url": "https://www.bilibili.com/video/BVxxxxxx"},
    timeout=600,
)
result = resp.json()
print(result["asr"]["text"])
```

### 场景 4：无外网服务器使用本地模型

```bash
# 修改 .env
ASR_MODE=local
LOCAL_ASR_DEVICE=cpu   # 或 cuda:0（有 GPU 时）

# 启动
docker compose up -d api

# 首次启动会自动下载模型（约 1-2 GB）
# 查看模型下载进度
docker compose logs -f api
```

### 场景 5：生产环境高可用部署

```bash
# 1. 推送到私有镜像仓库
docker tag media-processor:latest registry.example.com/media-processor:v1.0
docker push registry.example.com/media-processor:v1.0

# 2. 修改 k8s/ 下的镜像地址后部署
sed -i 's|image: media-processor:latest|image: registry.example.com/media-processor:v1.0|' k8s/deployment.yaml
kubectl apply -k k8s/

# 3. 配置 HPA 自动扩缩容
kubectl autoscale deployment media-processor -n media-processor \
  --min=2 --max=10 --cpu-percent=70
```

---

## FAQ

**Q: B 站视频下载失败？**
A: 尝试导出 Cookie（浏览器开发者工具 → Application → Cookies → 导出 Netscape 格式），保存为 `cookies_bilibili.txt` 放到项目根目录。

**Q: 本地模型启动慢？**
A: 首次启动需下载模型（1~2 GB），后续启动会复用缓存。Mac mini 无 GPU 时使用 CPU 模式，推理较慢但功能正常。

**Q: 如何修改默认画质或语言？**
A: 编辑 `.env` 文件中的 `DEFAULT_VIDEO_QUALITY` 和 `ASR_LANGUAGE`，重启服务生效。

**Q: API 返回 500 错误？**
A: 检查 `docker compose logs api` 查看具体错误；确认 `ASR_MODE` 配置正确且服务可达。

**Q: GPU 模式下模型推理出错？**
A: 确认 NVIDIA 驱动和 nvidia-container-toolkit 已安装，`nvidia-smi` 可用。使用 `docker compose up -d api-gpu` 启动 GPU 版本。
