"""启动脚本 - 一键运行全能运营大师"""
import uvicorn
import os
import sys

# 确保项目根目录在Python路径中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    print("=" * 60)
    print("  Ozon全能运营大师 v1.0.0")
    print("  启动中...")
    print("=" * 60)
    print()
    print("  本地访问: http://localhost:8000")
    print("  API文档:  http://localhost:8000/docs")
    print()
    print("  提示: 前端开发模式请运行: cd ../frontend && npm run dev")
    print("=" * 60)

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
