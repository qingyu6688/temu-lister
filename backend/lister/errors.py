"""可以直接展示给用户的错误。"""


class UserError(Exception):
    """消息会原样显示在界面上，不要带堆栈或密钥。"""


class SubmissionError(UserError):
    """提交发布时的错误。已经建好采集箱商品时带上 ID，重试时沿用，不再新建。"""

    def __init__(self, message: str, collect_box_id: str = "") -> None:
        super().__init__(message)
        self.collect_box_id = collect_box_id


class RejectedError(SubmissionError):
    """这次明确没有产生发布任务，队列可以继续处理下一款。"""


class UnsentError(SubmissionError):
    """请求没有发出去，可以放心重试；后面的商品多半也发不出去，队列会停下。"""


class UnknownOutcomeError(SubmissionError):
    """请求可能已经到达妙手，但没拿到明确结果。必须先回查，不能直接重发。"""
