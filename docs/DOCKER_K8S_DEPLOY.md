# Media Processor - Docker & Kubernetes 部署指南

## 目录

- [Docker 单机部署](#docker-单机部署)
- [Kubernetes 集群部署](#kubernetes-集群部署)
- [配置参考](#配置参考)
- [常见问题](#常见问题)

---

## Docker 单机部署

### 快速开始

```bash
# 1. 构建镜像
docker compose build

# 2. 启动服务
docker compose up -d api

# 3. 查看日志
docker compose logs -f api

# 4. 测试服务
curl http://localhost:8000/health
```

### 部署模式

```bash
# CPU 模式 (默认)
docker compose up -d api

# GPU 模式 (需要 NVIDIA GPU)
docker compose up -d api-gpu

# 完整服务 (API + Nginx 反向代理)
docker compose up -d api nginx
```

### 使用脚本部署

```bash
# 启动服务
./scripts/docker-deploy.sh up cpu
./scripts/docker-deploy.sh up all

# 查看日志
./scripts/docker-deploy.sh logs api

# 停止服务
./scripts/docker-deploy.sh down

# 清理
./scripts/docker-deploy.sh clean
```

### 环境变量配置

复制 `.env.docker` 为 `.env` 并修改：

```bash
cp .env.docker .env
```

主要配置项：
- `ASR_MODE`: `local` 或 `remote`
- `LOCAL_ASR_MODEL`: 本地模型名称
- `LOCAL_ASR_DEVICE`: `cpu` 或 `cuda:0`
- `ASR_SERVICE_URL`: 远程 API 地址

### 端口说明

| 服务 | 端口 | 说明 |
|------|------|------|
| api | 8000 | CPU 模式 API |
| api-gpu | 8001 | GPU 模式 API |
| nginx | 80/443 | HTTP/HTTPS 入口 |

---

## Kubernetes 集群部署

### 前置要求

- Kubernetes 1.24+
- kubectl 已配置
- 存储类 (StorageClass): NFS 或 Local Path
- 可选: Metrics Server (用于 HPA)

### 快速部署

```bash
# 1. 进入 K8s 配置目录
cd k8s

# 2. 修改镜像地址 (编辑 kustomization.yaml)
images:
  - name: media-processor
    newName: your-registry.com/media-processor
    newTag: latest

# 3. 部署
kubectl apply -k .

# 4. 检查状态
kubectl get pods -n media-processor
kubectl get svc -n media-processor
```

### 使用部署脚本

```bash
./scripts/deploy.sh build           # 构建镜像
./scripts/deploy.sh push            # 推送镜像
./scripts/deploy.sh deploy          # 部署到 K8s
./scripts/deploy.sh cleanup         # 清理部署
```

### 部署组件

```
┌─────────────────────────────────────────────────────────┐
│                      Ingress                            │
│                   (api.example.com)                      │
└─────────────────────┬───────────────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────────────┐
│                       Service                           │
│                   ClusterIP :80                          │
└─────────────────────┬───────────────────────────────────┘
                      │
        ┌─────────────┴─────────────┐
        ▼                           ▼
┌───────────────┐           ┌───────────────┐
│   API Pod 1   │           │   API Pod 2   │
│  (Deployment) │           │  (Deployment) │
└───────────────┘           └───────────────┘
        │                           │
        └─────────────┬─────────────┘
                      ▼
         ┌─────────────────────────┐
         │   PersistentVolume      │
         │   (Models + Downloads)   │
         └─────────────────────────┘
```

### 组件说明

| 文件 | 说明 |
|------|------|
| `namespace.yaml` | 命名空间 |
| `rbac.yaml` | ServiceAccount 和权限 |
| `storage.yaml` | PVC 持久化存储 |
| `configmap.yaml` | 应用配置 |
| `secrets.yaml` | 密钥配置 |
| `deployment.yaml` | Pod 部署 |
| `service.yaml` | Service 服务 |
| `ingress.yaml` | Ingress 入口 |
| `hpa.yaml` | 自动扩缩容 |

### GPU 部署 (可选)

编辑 `deployment.yaml` 添加 GPU 资源：

```yaml
resources:
  limits:
    nvidia.com/gpu: 1
```

并添加容忍：

```yaml
tolerations:
  - key: "nvidia.com/gpu"
    operator: "Exists"
    effect: "NoSchedule"
```

---

## 配置参考

### ConfigMap 配置

```yaml
# k8s/configmap.yaml
data:
  ASR_MODE: "local"
  LOCAL_ASR_MODEL: "iic/SenseVoiceSmall"
  LOCAL_ASR_DEVICE: "cpu"
  LOG_LEVEL: "INFO"
```

### 资源限制建议

| 场景 | CPU | 内存 | 说明 |
|------|-----|------|------|
| 开发测试 | 500m-1 | 2-4Gi | 单副本 |
| 生产 (CPU) | 2 | 8Gi | 2-5 副本 |
| 生产 (GPU) | 2 | 4Gi | 1-2 副本 |

### 存储建议

- **模型缓存**: 50Gi+ (FunASR 模型约 2-3Gi)
- **下载文件**: 100Gi+ (根据实际使用调整)
- **临时文件**: 使用 emptyDir memory

---

## 常见问题

### Q: 模型下载很慢?

A: 可以预先下载模型并挂载到容器：

```bash
# 方式1: 使用持久化卷
kubectl exec -it <pod> -- python -c "from modelscope.hub.api import HubApi; HubApi().get_model('iic/SenseVoiceSmall')"

# 方式2: 本地下载后挂载
docker run --rm -v $(pwd)/models:/models media-processor:latest python -c "from modelscope.hub.api import HubApi; HubApi().get_model('iic/SenseVoiceSmall')"
```

### Q: Pod 无法启动?

A: 检查以下问题：

```bash
# 查看 Pod 状态
kubectl get pods -n media-processor

# 查看事件
kubectl describe pod <pod-name> -n media-processor

# 查看日志
kubectl logs <pod-name> -n media-processor
```

常见问题：
1. 镜像拉取失败 - 检查镜像地址
2. 存储挂载失败 - 检查 PVC 状态
3. 资源配置不足 - 增加内存/CPU 限制

### Q: 如何查看 API 文档?

A: 部署后访问：

```
http://localhost:8000/docs      # Swagger UI
http://localhost:8000/redoc     # ReDoc
```

### Q: 如何升级版本?

```bash
# 1. 构建新镜像
docker build -t media-processor:new-version .

# 2. 更新 K8s
kubectl set image deployment/media-processor api=media-processor:new-version -n media-processor

# 3. 滚动更新
kubectl rollout status deployment/media-processor -n media-processor
```

### Q: 如何回滚?

```bash
# 查看历史
kubectl rollout history deployment/media-processor -n media-processor

# 回滚到上一个版本
kubectl rollout undo deployment/media-processor -n media-processor
```
