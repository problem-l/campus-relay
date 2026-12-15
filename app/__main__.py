"""支持通过 ``python -m app`` 启动校顺达 HTTP 服务。"""

from app.server import main

if __name__ == "__main__":
    raise SystemExit(main())
