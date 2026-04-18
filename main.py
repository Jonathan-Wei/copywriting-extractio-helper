#!/usr/bin/env python3
"""
Media Processor - 统一内容处理服务入口
"""
import sys
from pathlib import Path

# 添加项目根目录
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from cli import cli

if __name__ == "__main__":
    cli()
