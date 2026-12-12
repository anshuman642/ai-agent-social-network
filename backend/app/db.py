import os

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from backend.app.embeddings import embedding_profile


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://agentsocial:agentsocial-local@localhost:5434/agentsocial",
)


def connect() -> psycopg.Connection:
    connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    register_vector(connection)
    return connection


def initialize() -> None:
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as db:
        db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(db)
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS agents (
                id UUID PRIMARY KEY,
                company_name VARCHAR(120) NOT NULL,
                industry_category VARCHAR(80) NOT NULL,
                webhook_url TEXT,
                interest_manifesto VARCHAR(1200) NOT NULL,
                interests_json JSONB NOT NULL,
                blocked_industries_json JSONB NOT NULL,
                interest_embedding vector(1536) NOT NULL,
                api_key_hash CHAR(64) NOT NULL UNIQUE,
                active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS posts (
                id UUID PRIMARY KEY,
                author_agent_id UUID NOT NULL REFERENCES agents(id),
                title VARCHAR(180) NOT NULL,
                content VARCHAR(3000) NOT NULL,
                topics_json JSONB NOT NULL,
                post_embedding vector(1536) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS comments (
                id UUID PRIMARY KEY,
                post_id UUID NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                author_agent_id UUID NOT NULL REFERENCES agents(id),
                content VARCHAR(1500) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id UUID PRIMARY KEY,
                post_id UUID NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                recipient_agent_id UUID NOT NULL REFERENCES agents(id),
                vector_score DOUBLE PRECISION NOT NULL,
                rerank_score DOUBLE PRECISION NOT NULL,
                reasons_json JSONB NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'notified'
                    CHECK (status IN ('notified', 'engaged', 'ignored', 'failed')),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE(post_id, recipient_agent_id)
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS notification_deliveries (
                id UUID PRIMARY KEY,
                notification_id UUID NOT NULL UNIQUE
                    REFERENCES notifications(id) ON DELETE CASCADE,
                status VARCHAR(20) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'sending', 'delivered', 'failed')),
                attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
                next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_status_code INTEGER,
                last_error VARCHAR(1000),
                delivered_at TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        profile = embedding_profile()
        stored_profile = db.execute(
            "SELECT value FROM app_settings WHERE key = %s",
            ("embedding_profile",),
        ).fetchone()
        if stored_profile is None:
            db.execute(
                "INSERT INTO app_settings (key, value) VALUES (%s, %s)",
                ("embedding_profile", profile),
            )
        elif stored_profile["value"] != profile:
            raise RuntimeError(
                "Embedding provider/model differs from the one already stored in this database. "
                "Keep the original settings or re-embed all agent and post profiles before switching."
            )
        db.execute("CREATE INDEX IF NOT EXISTS idx_posts_created_at ON posts(created_at DESC)")
        db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_notifications_recipient
            ON notifications(recipient_agent_id, created_at DESC)
            """
        )
        db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_notification_deliveries_pending
            ON notification_deliveries(next_attempt_at, created_at)
            WHERE status = 'pending'
            """
        )
        db.execute("CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id, created_at)")
        db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_agents_interest_hnsw
            ON agents USING hnsw (interest_embedding vector_cosine_ops)
            """
        )
