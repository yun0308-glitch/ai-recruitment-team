class AgentError(Exception):
    """Agent 執行失敗。retryable=False 代表重試無意義，Coordinator 會直接轉交 HR。"""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class QuotaError(AgentError):
    """每日額度用完，當天重試都不會成功。"""

    def __init__(self, message: str):
        super().__init__(message, retryable=False)


class ToolPermissionError(AgentError):
    def __init__(self, message: str):
        super().__init__(message, retryable=False)
