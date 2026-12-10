# tarea T10.1
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

logger = logging.getLogger(__name__)


class NotificationChannel(StrEnum):
    """Canales de notificación soportados (sin PII real según alcance del módulo)."""

    SIMULATED = "SIMULATED"
    EMAIL_SIMULATED = "EMAIL_SIMULATED"
    SMS_SIMULATED = "SMS_SIMULATED"
    WEBHOOK = "WEBHOOK"


@dataclass(frozen=True)
class NotificationPayload:
    """Datos inmutables enviados al proveedor para evitar compartir sesión DB entre hilos."""

    notification_id: int
    mission_id: int
    responder_id: int
    badge_number: str
    responder_name: str
    response_token: str
    message: str
    channel: NotificationChannel = NotificationChannel.SIMULATED
    webhook_url: str | None = None


@dataclass(frozen=True)
class DeliveryResult:
    """Resultado individual del despacho de una alerta."""

    notification_id: int
    responder_id: int
    channel: NotificationChannel
    delivered: bool
    latency_ms: float
    detail: str


class NotificationProvider(Protocol):
    """Contrato común para proveedores de mensajería (Simulado, Webhook, etc.)."""

    def send(self, payload: NotificationPayload) -> DeliveryResult:
        ...


class SimulatedNotificationProvider:
    """Proveedor simulado para perfiles ficticios (Email/SMS/Consola sin PII real)."""

    def __init__(self, simulated_delay_seconds: float = 0.0) -> None:
        self.simulated_delay_seconds = simulated_delay_seconds
        self.sent_payloads: list[NotificationPayload] = []

    def send(self, payload: NotificationPayload) -> DeliveryResult:
        start = time.perf_counter()
        if self.simulated_delay_seconds > 0:
            time.sleep(self.simulated_delay_seconds)

        # Registro estructurado sin datos personales reales (solo badge ficticio e IDs)
        logger.info(
            "[T10.1] Alerta enviada | channel=%s mission_id=%s responder_id=%s badge=%s",
            payload.channel.value,
            payload.mission_id,
            payload.responder_id,
            payload.badge_number,
        )
        self.sent_payloads.append(payload)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return DeliveryResult(
            notification_id=payload.notification_id,
            responder_id=payload.responder_id,
            channel=payload.channel,
            delivered=True,
            latency_ms=elapsed_ms,
            detail=f"Alerta simulada enviada por {payload.channel.value}.",
        )


class WebhookNotificationProvider:
    """Proveedor HTTP Webhook usando librería estándar (sin dependencias extra)."""

    def __init__(self, timeout_seconds: float = 3.0) -> None:
        self.timeout_seconds = timeout_seconds

    def send(self, payload: NotificationPayload) -> DeliveryResult:
        start = time.perf_counter()
        if not payload.webhook_url:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return DeliveryResult(
                notification_id=payload.notification_id,
                responder_id=payload.responder_id,
                channel=payload.channel,
                delivered=False,
                latency_ms=elapsed_ms,
                detail="webhook_url es requerido para el canal WEBHOOK.",
            )

        body = json.dumps(
            {
                "notification_id": payload.notification_id,
                "mission_id": payload.mission_id,
                "responder_id": payload.responder_id,
                "badge_number": payload.badge_number,
                "message": payload.message,
                "response_token": payload.response_token,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            payload.webhook_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                status_code = resp.status
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return DeliveryResult(
                notification_id=payload.notification_id,
                responder_id=payload.responder_id,
                channel=payload.channel,
                delivered=200 <= status_code < 300,
                latency_ms=elapsed_ms,
                detail=f"Webhook respondió HTTP {status_code}.",
            )
        except (urllib.error.URLError, TimeoutError) as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return DeliveryResult(
                notification_id=payload.notification_id,
                responder_id=payload.responder_id,
                channel=payload.channel,
                delivered=False,
                latency_ms=elapsed_ms,
                detail=f"Error enviando webhook: {exc}",
            )


class ConcurrentNotificationDispatcher:
    """Despachador simultáneo de alertas de movilización (tarea T10.1)."""

    def __init__(
        self,
        simulated_provider: NotificationProvider | None = None,
        webhook_provider: NotificationProvider | None = None,
        max_workers: int = 10,
    ) -> None:
        self.simulated_provider = simulated_provider or SimulatedNotificationProvider()
        self.webhook_provider = webhook_provider or WebhookNotificationProvider()
        self.max_workers = max_workers

    def _resolve_provider(self, channel: NotificationChannel) -> NotificationProvider:
        if channel == NotificationChannel.WEBHOOK:
            return self.webhook_provider
        return self.simulated_provider

    def _send_one(self, payload: NotificationPayload) -> DeliveryResult:
        provider = self._resolve_provider(payload.channel)
        return provider.send(payload)

    def dispatch_all(
        self, payloads: list[NotificationPayload]
    ) -> tuple[list[DeliveryResult], float]:
        """Envía todas las notificaciones de forma simultánea y mide la latencia total."""
        if not payloads:
            return [], 0.0

        start = time.perf_counter()
        workers = min(self.max_workers, len(payloads))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            results = list(executor.map(self._send_one, payloads))

        total_latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return results, total_latency_ms