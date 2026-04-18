#!/bin/bash
# =============================================================================
# Media Processor - Docker Compose 部署脚本
# =============================================================================

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo_info() { echo -e "${GREEN}[INFO]${NC} $1"; }
echo_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
echo_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# 配置
COMPOSE_FILE="docker-compose.yml"
ASR_MODE="${ASR_MODE:-remote}"

show_help() {
    echo "Media Processor Docker 部署脚本

用法: $0 [命令] [选项]

命令:
    up              启动服务 (支持: cpu, gpu, nginx, all)
    down            停止服务
    restart         重启服务
    logs            查看日志
    build           构建镜像
    clean           清理容器和数据

选项:
    --mode MODE     ASR 模式 (local/remote, 默认: ${ASR_MODE})

示例:
    $0 up cpu           # 启动 CPU 版本
    $0 up all           # 启动完整服务 (API + Nginx)
    $0 logs -f api      # 跟踪 API 日志
"
}

# 启动服务
start_services() {
    local profile="${1:-api}"

    echo_info "启动服务: $profile"

    case "$profile" in
        cpu)
            docker compose up -d api
            ;;
        gpu)
            docker compose up -d api-gpu
            ;;
        nginx)
            docker compose up -d nginx
            ;;
        all)
            docker compose up -d api nginx
            ;;
        *)
            echo_error "未知配置: $profile"
            exit 1
            ;;
    esac

    echo_info "服务启动完成"
    docker compose ps
}

# 停止服务
stop_services() {
    echo_info "停止服务..."
    docker compose down
    echo_info "服务已停止"
}

# 查看日志
show_logs() {
    docker compose logs -f "${1:-api}"
}

# 构建镜像
build_images() {
    echo_info "构建镜像..."
    docker compose build
    echo_info "构建完成"
}

# 清理
clean_all() {
    echo_warn "清理容器和数据卷..."
    docker compose down -v --rmi local
    echo_info "清理完成"
}

# 主逻辑
case "${1:-help}" in
    up)
        start_services "${2:-cpu}"
        ;;
    down)
        stop_services
        ;;
    restart)
        stop_services
        start_services "${2:-cpu}"
        ;;
    logs)
        show_logs "${2:-api}"
        ;;
    build)
        build_images
        ;;
    clean)
        clean_all
        ;;
    help|--help|-h)
        show_help
        ;;
    *)
        echo_error "未知命令: $1"
        show_help
        exit 1
        ;;
esac
