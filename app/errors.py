"""统一业务异常与 HTTP 状态码定义。"""


class AppError(Exception):
    """封装符合 REST API 规范的可序列化业务异常。"""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
