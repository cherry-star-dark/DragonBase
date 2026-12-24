"""Durable, retrying and signed HTTPS webhook delivery worker."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import socket
import ssl
import urllib.parse
from datetime import datetime, timezone
from typing import Any

from app.tenancy import decrypt_webhook_secret

logger = logging.getLogger("dragonbase.webhooks")
MAX_ATTEMPTS = 8
BATCH_SIZE = 10


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validate_public_https_url(url: str) -> tuple[str, int, str, str]:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("webhook_url_not_https")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal", ".localhost", ".test", ".invalid")):
        raise ValueError("webhook_host_not_public")
    port = parsed.port or 443
    if port != 443:
        raise ValueError("webhook_port_not_allowed")
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {ipaddress.ip_address(info[4][0]) for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
        except OSError as exc:
            raise ValueError("webhook_dns_failed") from exc
    if not addresses or any(not ip.is_global for ip in addresses):
        raise ValueError("webhook_address_not_public")
    # Pin the checked public IP to the socket connection to prevent DNS rebinding
    # between validation and connect. TLS SNI/certificate validation still uses host.
    pinned_ip = sorted(addresses, key=lambda ip: (ip.version, int(ip)))[0].compressed
    path = urllib.parse.urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
    return host, port, path, pinned_ip


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, pinned_ip: str, timeout: int = 10):
        super().__init__(host, port=port, timeout=timeout, context=ssl.create_default_context())
        self._pinned_ip = pinned_ip

    def connect(self):
        raw = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def _claim_batch(core: Any) -> list[dict[str, Any]]:
    claimed: list[dict[str, Any]] = []
    with core._connect() as conn:
        rows = conn.execute("""
            SELECT d.id,d.project_id,d.event_name,d.payload,d.attempts,
                   w.url,w.signing_secret_enc
            FROM control.webhook_deliveries d
            JOIN control.webhooks w ON w.id=d.webhook_id
            WHERE w.enabled=TRUE AND d.status='pending' AND d.next_attempt_at<=NOW()
            ORDER BY d.next_attempt_at,d.created_at
            LIMIT %s
            FOR UPDATE OF d SKIP LOCKED
        """, (BATCH_SIZE,)).fetchall()
        for row in rows:
            attempt = int(row["attempts"]) + 1
            conn.execute("UPDATE control.webhook_deliveries SET status='processing',attempts=%s,processing_at=NOW() WHERE id=%s", (attempt, row["id"]))
            item = dict(row)
            item["attempts"] = attempt
            claimed.append(item)
    return claimed


def _mark_delivery(core: Any, delivery_id: Any, *, status: str, status_code: int | None = None, error: str | None = None, attempts: int = 1) -> None:
    if status == "delivered":
        with core._connect() as conn:
            conn.execute("""
                UPDATE control.webhook_deliveries SET status='delivered',delivered_at=NOW(),
                    last_status_code=%s,last_error=NULL,processing_at=NULL
                WHERE id=%s
            """, (status_code, delivery_id))
        return
    dead = status == "dead" or attempts >= MAX_ATTEMPTS
    delay = min(3600, 5 * (2 ** max(0, attempts - 1)))
    with core._connect() as conn:
        conn.execute("""
            UPDATE control.webhook_deliveries
            SET status=%s,last_status_code=%s,last_error=%s,processing_at=NULL,
                next_attempt_at=NOW()+(%s * INTERVAL '1 second')
            WHERE id=%s
        """, ("dead" if dead else "pending", status_code, (error or "delivery_failed")[:120], delay, delivery_id))


def _send_one(core: Any, item: dict[str, Any]) -> None:
    try:
        host, port, path, pinned_ip = _validate_public_https_url(item["url"])
        secret = decrypt_webhook_secret(item["signing_secret_enc"]).encode("utf-8")
        envelope = {
            "delivery_id": str(item["id"]),
            "project_id": str(item["project_id"]),
            "event": item["event_name"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "data": item["payload"],
        }
        body = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
        signature = hmac.new(secret, body, hashlib.sha256).hexdigest()
        connection = _PinnedHTTPSConnection(host, port, pinned_ip, timeout=10)
        try:
            connection.request("POST", path, body=body, headers={
                "Content-Type": "application/json",
                "User-Agent": "DragonBase-Webhook/1.0",
                "X-DragonBase-Event": item["event_name"],
                "X-DragonBase-Delivery": str(item["id"]),
                "X-DragonBase-Signature": f"sha256={signature}",
            })
            response = connection.getresponse()
            code = int(response.status)
            response.read(4096)
        finally:
            connection.close()
        if 200 <= code < 300:
            _mark_delivery(core, item["id"], status="delivered", status_code=code, attempts=item["attempts"])
        elif 400 <= code < 500 and code != 429:
            _mark_delivery(core, item["id"], status="dead", status_code=code, error="webhook_rejected", attempts=MAX_ATTEMPTS)
        else:
            _mark_delivery(core, item["id"], status="pending", status_code=code, error="webhook_http_error", attempts=item["attempts"])
    except Exception as exc:
        safe_code = exc.__class__.__name__
        fatal = isinstance(exc, ValueError)
        _mark_delivery(core, item["id"], status="dead" if fatal else "pending", error=safe_code, attempts=MAX_ATTEMPTS if fatal else item["attempts"])


def process_due_schedules(core: Any) -> int:
    """Fire interval schedules into the durable, signed webhook queue."""
    processed = 0
    with core._connect() as conn:
        jobs = conn.execute("""
            SELECT id,project_id,name,event_name,interval_seconds,payload
            FROM control.scheduled_jobs
            WHERE enabled=TRUE AND next_run_at<=NOW()
            ORDER BY next_run_at,created_at
            LIMIT %s
            FOR UPDATE SKIP LOCKED
        """, (BATCH_SIZE,)).fetchall()
        for job in jobs:
            envelope = {
                "schedule_id": str(job["id"]),
                "schedule_name": job["name"],
                "scheduled_payload": job["payload"],
            }
            result = conn.execute("""
                INSERT INTO control.webhook_deliveries(id,webhook_id,project_id,event_name,payload)
                SELECT gen_random_uuid(),w.id,w.project_id,%s,%s
                FROM control.webhooks w
                WHERE w.project_id=%s AND w.enabled=TRUE AND w.signing_secret_enc IS NOT NULL
                  AND (w.event=%s OR w.event='*')
            """, (job["event_name"], Jsonb(envelope), job["project_id"], job["event_name"]))
            delivery_count = max(0, int(result.rowcount or 0))
            conn.execute("""
                INSERT INTO control.scheduled_job_runs(id,job_id,project_id,event_name,delivery_count)
                VALUES (gen_random_uuid(),%s,%s,%s,%s)
            """, (job["id"],job["project_id"],job["event_name"],delivery_count))
            conn.execute("""
                UPDATE control.scheduled_jobs
                SET last_run_at=NOW(),next_run_at=NOW()+(interval_seconds * INTERVAL '1 second')
                WHERE id=%s
            """, (job["id"],))
            processed += 1
        # Keep the run ledger bounded without disturbing active/recent work.
        if processed:
            conn.execute("DELETE FROM control.scheduled_job_runs WHERE ran_at < NOW()-INTERVAL '180 days'")
    return processed


def process_batch(core: Any) -> int:
    scheduled = process_due_schedules(core)
    items = _claim_batch(core)
    for item in items:
        _send_one(core, item)
    return len(items) + scheduled


async def run_worker(core: Any) -> None:
    """Run until cancelled. DB row locks prevent duplicate delivery across workers."""
    while True:
        try:
            count = await asyncio.to_thread(process_batch, core)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("Webhook worker iteration failed: %s", exc.__class__.__name__)
            count = 0
        await asyncio.sleep(1 if count else 3)
