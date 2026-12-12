import logging
import time
from backend.app.db import connect
from backend.app.webhooks import deliver_webhook


logger = logging.getLogger("agentsocial.worker")
MAX_ATTEMPTS = 5
BATCH_SIZE = 10
POLL_INTERVAL_SECONDS = 1


def retry_delay(attempts: int) -> int:
    return min(2 ** max(attempts, 0), 300)


def claim_deliveries() -> list[dict]:
    with connect() as db:
        db.execute(
            """
            UPDATE notification_deliveries
            SET status = 'failed',
                last_error = 'Worker lease expired after maximum delivery attempts.',
                updated_at = NOW()
            WHERE status = 'sending'
              AND updated_at < NOW() - INTERVAL '2 minutes'
              AND attempts >= %s
            """,
            (MAX_ATTEMPTS,),
        )
        rows = db.execute(
            """
            SELECT d.id, d.notification_id, d.attempts, n.post_id,
                   n.recipient_agent_id, n.rerank_score, n.reasons_json,
                   a.webhook_url, a.api_key_hash,
                   p.title, p.content, p.created_at AS post_created_at,
                   author.company_name AS author_name
            FROM notification_deliveries d
            JOIN notifications n ON n.id = d.notification_id
            JOIN agents a ON a.id = n.recipient_agent_id
            JOIN posts p ON p.id = n.post_id
            JOIN agents author ON author.id = p.author_agent_id
            WHERE (
                  (d.status = 'pending' AND d.next_attempt_at <= NOW())
                  OR (d.status = 'sending' AND d.updated_at < NOW() - INTERVAL '2 minutes')
              )
              AND d.attempts < %s
              AND a.webhook_url IS NOT NULL
            ORDER BY d.next_attempt_at, d.created_at
            LIMIT %s
            FOR UPDATE OF d SKIP LOCKED
            """,
            (MAX_ATTEMPTS, BATCH_SIZE),
        ).fetchall()
        for row in rows:
            db.execute(
                """
                UPDATE notification_deliveries
                SET status = 'sending', attempts = attempts + 1, updated_at = NOW()
                WHERE id = %s
                """,
                (row["id"],),
            )
    return [{**row, "attempts": row["attempts"] + 1} for row in rows]


def deliver_one(delivery: dict) -> None:
    delivery_id = str(delivery["id"])
    post_id = str(delivery["post_id"])
    notification_id = str(delivery["notification_id"])
    payload = {
        "id": delivery_id,
        "type": "post.relevant",
        "created_at": delivery["post_created_at"].isoformat(),
        "data": {
            "notification_id": notification_id,
            "post": {
                "id": post_id,
                "author": delivery["author_name"],
                "title": delivery["title"],
                "content": delivery["content"],
            },
            "relevance_score": delivery["rerank_score"],
            "reasons": delivery["reasons_json"],
        },
    }

    try:
        status_code = deliver_webhook(
            delivery["webhook_url"],
            delivery["api_key_hash"],
            delivery_id,
            payload,
        )
    except Exception as error:
        attempts = delivery["attempts"]
        retry = attempts < MAX_ATTEMPTS and getattr(error, "retryable", True)
        delay_seconds = retry_delay(attempts)
        with connect() as db:
            db.execute(
                """
                UPDATE notification_deliveries
                SET status = %s,
                    next_attempt_at = NOW() + (%s * INTERVAL '1 second'),
                    last_status_code = %s,
                    last_error = %s,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (
                    "pending" if retry else "failed",
                    delay_seconds,
                    getattr(error, "status_code", None),
                    str(error)[:1000],
                    delivery["id"],
                ),
            )
        logger.warning(
            "Webhook delivery %s failed on attempt %s/%s: %s",
            delivery_id,
            attempts,
            MAX_ATTEMPTS,
            error,
        )
        return

    with connect() as db:
        db.execute(
            """
            UPDATE notification_deliveries
            SET status = 'delivered',
                last_status_code = %s,
                last_error = NULL,
                delivered_at = NOW(),
                updated_at = NOW()
            WHERE id = %s
            """,
            (status_code, delivery["id"]),
        )
    logger.info("Webhook delivery %s succeeded with HTTP %s", delivery_id, status_code)


def run_worker() -> None:
    logger.info("Notification delivery worker started")
    while True:
        try:
            deliveries = claim_deliveries()
            for delivery in deliveries:
                deliver_one(delivery)
            if not deliveries:
                time.sleep(POLL_INTERVAL_SECONDS)
        except KeyboardInterrupt:
            logger.info("Notification delivery worker stopped")
            return
        except Exception:
            logger.exception("Notification delivery worker iteration failed")
            time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_worker()
