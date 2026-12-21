CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    referral_code VARCHAR(20) NOT NULL UNIQUE,
    referred_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (email = lower(email))
);

CREATE INDEX IF NOT EXISTS users_referred_by_idx ON users(referred_by);

-- One row per customer payment request; payment and supplier delivery states are separate.
CREATE TABLE IF NOT EXISTS payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    payment_method VARCHAR(32) NOT NULL DEFAULT 'CUBACEL_BALANCE',
    transfer_reference VARCHAR(160) NOT NULL,
    payer_phone VARCHAR(32),
    product_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    product_type VARCHAR(24) NOT NULL DEFAULT 'TOPUP',
    game_id TEXT,
    game_name TEXT,
    player_id TEXT,
    zone_id TEXT,
    provider_price NUMERIC(12,4),
    sale_price NUMERIC(12,2) NOT NULL,
    currency VARCHAR(8) NOT NULL DEFAULT 'USD',
    payment_status VARCHAR(32) NOT NULL DEFAULT 'PENDING_REVIEW',
    provider_status VARCHAR(32) NOT NULL DEFAULT 'NOT_CREATED',
    client_reference VARCHAR(64) NOT NULL UNIQUE,
    provider_order_id TEXT UNIQUE,
    gift_card_codes JSONB,
    failure_message TEXT,
    review_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS payments_transfer_reference_unique
    ON payments(transfer_reference) WHERE transfer_reference <> '';
CREATE INDEX IF NOT EXISTS payments_user_created_idx ON payments(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS payments_review_idx ON payments(payment_status, created_at ASC);
CREATE INDEX IF NOT EXISTS payments_provider_status_idx ON payments(provider_status);

CREATE TABLE IF NOT EXISTS webhook_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
