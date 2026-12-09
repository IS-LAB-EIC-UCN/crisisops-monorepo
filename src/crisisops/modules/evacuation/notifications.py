from typing import Protocol

from crisisops.modules.evacuation.models import (
    NotificationAttempt,
    NotificationChannel,
    NotificationStatus,
)


class CanalNotificacion(Protocol):
    def entregar(self, intento: NotificationAttempt) -> None: ...


class BandejaInterna:
    def entregar(self, intento: NotificationAttempt) -> None:
        intento.channel = NotificationChannel.BANDEJA_INTERNA.value
        intento.status = NotificationStatus.ENTREGADA.value
