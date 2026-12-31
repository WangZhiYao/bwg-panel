"""通知通道抽象与注册表。

新增一种通知方式只需：
1. 实现 Notifier 协议（name / configured / send）；
2. 将实例加入 NOTIFIERS。

alerter 不感知具体通道，只遍历所有 configured() 为真的实现并发送。
"""

from typing import Protocol

from app import bark, mailer


class Notifier(Protocol):
    name: str

    def configured(self, db) -> bool: ...

    async def send(self, db, subject: str, body: str) -> bool | None: ...


NOTIFIERS: tuple[Notifier, ...] = (
    mailer.SMTPNotifier(),
    bark.BarkNotifier(),
)
