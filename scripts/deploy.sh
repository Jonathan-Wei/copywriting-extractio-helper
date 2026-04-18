#!/bin/bash
# =============================================================================
# Media Processor - 部署脚本
# =============================================================================

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 配置
NAMESPACE="media-processor"
REGISTRY="${REGISTRY:-docker.io}"
IMAGE_NAME="${IMAGE_NAME:-media-processor}"
IMAGE_TAG="${IMAGE_TAG:-latest}"

echo_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

echo_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

echo_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 检查必要工具
check_tools() {
    echo_info "检查必要工具..."

    local missing=()

    for tool in kubectl docker kustomize; do
        if ! command -v $tool &> /dev/null; then
            missing+=($tool)
        fi
    done

    if [ ${#missing[@]} -ne 0 ]; then
        echo_error "缺少必要工具: ${missing[*]}"
        echo "请安装: brew install kubectl docker kustomize"
        exit 1
    fi

    echo_info "工具检查完成"
}

# 构建 Docker 镜像
build_image() {
    echo_info "构建 Docker 镜像..."

    local target="${1:-runtime}"
    local dockerfile="Dockerfile"

    docker build \
        --target $target \
        -t ${IMAGE_NAME}:${IMAGE_TAG} \
        -f ${dockerfile} \
        .

    echo_info "镜像构建完成: ${IMAGE_NAME}:${IMAGE_TAG}"
}

# 推送镜像
push_image() {
    echo_info "推送镜像到仓库..."

    local full_image="${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}"

    docker tag ${IMAGE_NAME}:${IMAGE_TAG} ${full_image}
    docker push ${full_image}

    echo_info "镜像推送完成: ${full_image}"
}

# 部署到 K8s
deploy_k8s() {
    echo_info "部署到 Kubernetes..."

    # 创建命名空间
    kubectl create namespace ${NAMESPACE} --dry-run=client -o yaml | kubectl apply -f -

    # 应用配置
    kubectl apply -k . -n ${NAMESPACE}

    # 等待部署就绪
    echo_info "等待 Pod 就绪..."
    kubectl rollout status deployment/media-processor -n ${NAMESPACE} --timeout=300s

    # 显示状态
    kubectl get pods -n ${NAMESPACE}

    echo_info "部署完成!"
}

# 清理 K8s 部署
cleanup_k8s() {
    echo_warn "清理 Kubernetes 部署..."

    kubectl delete -k . -n ${NAMESPACE} --ignore-not-found=true

    echo_info "清理完成"
}

# 显示使用帮助
show_help() {
    echo "Media Processor 部署脚本

用法: $0 [命令] [选项]

命令:
    build [目标]     构建 Docker 镜像 (目标: runtime, gpu-runtime)
    push             推送镜像到仓库
    deploy           部署到 Kubernetes
    cleanup          清理 Kubernetes 部署
    all              构建、推送、部署
    help             显示帮助

环境变量:
    REGISTRY         镜像仓库 (默认: docker.io)
    IMAGE_NAME       镜像名称 (默认: media-processor)
    IMAGE_TAG        镜像标签 (默认: latest)

示例:
    $0 build                    # 构建 CPU 版本
    $0 build gpu-runtime        # 构建 GPU 版本
    $0 deploy                    # 部署到 K8s
    REGISTRY=my-registry.com $0 push
"
}

# 主逻辑
case "${1:-help}" in
    build)
        build_image "${2:-runtime}"
        ;;
    push)
        push_image
        ;;
    deploy)
        check_tools
        deploy_k8s
        ;;
    cleanup)
        check_tools
        cleanup_k8s
        ;;
    all)
        check_tools
        build_image
        push_image
        deploy_k8s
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
