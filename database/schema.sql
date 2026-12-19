-- ============================================================================
-- VAULT STORE – Official Hub Bot: Supabase PostgreSQL Schema
-- ============================================================================
-- Run this script in your Supabase SQL Editor (or via psql) to initialize
-- all required tables, relationships, constraints, indexes, and defaults.
-- ============================================================================

-- 1. Users Table
CREATE TABLE IF NOT EXISTS users (
    user_id         BIGINT PRIMARY KEY,
    username        TEXT,
    first_name      TEXT NOT NULL DEFAULT 'User',
    last_name       TEXT,
    language_code   TEXT,
    is_blocked      BOOLEAN NOT NULL DEFAULT FALSE,
    block_reason    TEXT,
    registered_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_active_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_username_lower ON users (LOWER(username));
CREATE INDEX IF NOT EXISTS idx_users_last_active ON users (last_active_at DESC);
CREATE INDEX IF NOT EXISTS idx_users_is_blocked ON users (is_blocked);

-- 2. Categories Table
CREATE TABLE IF NOT EXISTS categories (
    id              SERIAL PRIMARY KEY,
    slug            TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    icon            TEXT NOT NULL DEFAULT '📁',
    description     TEXT,
    sort_order      INT NOT NULL DEFAULT 0,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Projects Table
CREATE TABLE IF NOT EXISTS projects (
    id              SERIAL PRIMARY KEY,
    category_id     INT NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    name            TEXT NOT NULL,
    short_desc      TEXT NOT NULL,
    detailed_info   TEXT NOT NULL DEFAULT '',
    features        JSONB NOT NULL DEFAULT '[]'::jsonb,
    image_file_id   TEXT,
    image_url       TEXT,
    bot_url         TEXT,
    website_url     TEXT,
    custom_links    JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_enabled      BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order      INT NOT NULL DEFAULT 0,
    created_by      BIGINT REFERENCES users(user_id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_projects_category ON projects (category_id);
CREATE INDEX IF NOT EXISTS idx_projects_enabled ON projects (is_enabled);
CREATE INDEX IF NOT EXISTS idx_projects_name_lower ON projects (LOWER(name));

-- 4. Admins Table
CREATE TABLE IF NOT EXISTS admins (
    user_id         BIGINT PRIMARY KEY,
    role            TEXT NOT NULL CHECK (role IN ('owner', 'main_admin', 'support_admin', 'moderator')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    added_by        BIGINT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Admin Permissions Table
CREATE TABLE IF NOT EXISTS admin_permissions (
    user_id         BIGINT NOT NULL REFERENCES admins(user_id) ON DELETE CASCADE,
    permission      TEXT NOT NULL CHECK (permission IN (
                        'manage_projects',
                        'manage_announcements',
                        'manage_tickets',
                        'view_customer_details',
                        'manage_users',
                        'view_stats',
                        'view_logs',
                        'manage_settings',
                        'manage_admins'
                    )),
    granted         BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, permission)
);

-- 6. Support Tickets Table
CREATE SEQUENCE IF NOT EXISTS ticket_code_seq START 1001;

CREATE TABLE IF NOT EXISTS support_tickets (
    id                  SERIAL PRIMARY KEY,
    ticket_code         TEXT NOT NULL UNIQUE,
    user_id             BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    forum_chat_id       BIGINT NOT NULL,
    forum_thread_id     BIGINT NOT NULL,
    info_message_id     BIGINT,
    status              TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'pending', 'closed')),
    assigned_admin_id   BIGINT REFERENCES admins(user_id) ON DELETE SET NULL,
    closed_by           BIGINT,
    closed_at           TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (forum_chat_id, forum_thread_id)
);

CREATE INDEX IF NOT EXISTS idx_tickets_user_status ON support_tickets (user_id, status);
CREATE INDEX IF NOT EXISTS idx_tickets_thread ON support_tickets (forum_chat_id, forum_thread_id);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON support_tickets (status);

-- 7. Support Messages Mapping Table (prevents duplicates & enables reply-to mapping across restarts)
CREATE TABLE IF NOT EXISTS support_messages (
    id                  BIGSERIAL PRIMARY KEY,
    ticket_id           INT NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
    direction           TEXT NOT NULL CHECK (direction IN ('user_to_admin', 'admin_to_user', 'system')),
    sender_user_id      BIGINT NOT NULL,
    user_chat_id        BIGINT NOT NULL,
    user_message_id     BIGINT NOT NULL,
    forum_chat_id       BIGINT NOT NULL,
    forum_thread_id     BIGINT NOT NULL,
    forum_message_id    BIGINT NOT NULL,
    media_group_id      TEXT,
    message_type        TEXT NOT NULL DEFAULT 'text',
    text_preview        TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_chat_id, user_message_id),
    UNIQUE (forum_chat_id, forum_message_id)
);

CREATE INDEX IF NOT EXISTS idx_support_messages_ticket ON support_messages (ticket_id, created_at DESC);

-- 8. Announcements Table
CREATE TABLE IF NOT EXISTS announcements (
    id                  SERIAL PRIMARY KEY,
    title               TEXT NOT NULL,
    body                TEXT NOT NULL,
    media_type          TEXT CHECK (media_type IN ('photo', 'video', 'document', NULL)),
    media_file_id       TEXT,
    media_url           TEXT,
    is_pinned           BOOLEAN NOT NULL DEFAULT FALSE,
    status              TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'scheduled', 'published', 'cancelled')),
    scheduled_at        TIMESTAMPTZ,
    published_at        TIMESTAMPTZ,
    total_targets       INT NOT NULL DEFAULT 0,
    sent_count          INT NOT NULL DEFAULT 0,
    failed_count        INT NOT NULL DEFAULT 0,
    blocked_count       INT NOT NULL DEFAULT 0,
    created_by          BIGINT REFERENCES users(user_id) ON DELETE SET NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE announcements ADD COLUMN IF NOT EXISTS media_url TEXT;

CREATE INDEX IF NOT EXISTS idx_announcements_status ON announcements (status, is_pinned DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_announcements_scheduled ON announcements (status, scheduled_at) WHERE status = 'scheduled';

-- 11. Bot FSM States Table (Persistent Supabase storage for aiogram FSM)
CREATE TABLE IF NOT EXISTS bot_fsm_states (
    key             TEXT PRIMARY KEY,
    state           TEXT,
    data            JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. Activity Logs Table
CREATE TABLE IF NOT EXISTS activity_logs (
    id              BIGSERIAL PRIMARY KEY,
    admin_id        BIGINT NOT NULL,
    action          TEXT NOT NULL,
    target_type     TEXT,
    target_id       TEXT,
    details         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_activity_logs_created ON activity_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_activity_logs_admin ON activity_logs (admin_id, created_at DESC);

-- 10. Bot Settings Table (Key-Value store for About Vault & bot configuration)
CREATE TABLE IF NOT EXISTS bot_settings (
    key             TEXT PRIMARY KEY,
    value           TEXT NOT NULL,
    updated_by      BIGINT,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- Seed Default Categories & Bot Settings
-- ============================================================================
INSERT INTO categories (slug, name, icon, description, sort_order)
VALUES
    ('telegram_bots', 'Telegram Bots', '🤖', 'Official Telegram bots built and maintained by Vault Store.', 1),
    ('websites_platforms', 'Websites & Platforms', '🌐', 'Web applications, SaaS platforms, and digital portals.', 2),
    ('other_projects', 'Other Projects', '📦', 'Tools, utilities, scripts, and other digital products.', 3)
ON CONFLICT (slug) DO NOTHING;

INSERT INTO bot_settings (key, value)
VALUES
    ('welcome_title', 'VAULT STORE – Official Hub'),
    ('welcome_subtitle', 'Your central gateway to all Vault Store Telegram bots, platforms, digital projects, and priority support.'),
    ('about_vault', 'VAULT STORE is a curated digital ecosystem bringing together high-utility Telegram bots, web platforms, and software tools under one roof.'),
    ('owner_info', 'Founder & Lead Developer @ Vault Store'),
    ('official_channel', 'https://t.me/VaultStoreOfficial'),
    ('official_support_info', 'Use the "Talk to Admin" button in the main menu for direct, tracked ticket support.'),
    ('social_links', 'Telegram Channel: https://t.me/VaultStoreOfficial'),
    ('contact_links', 'Support Hub: Use /start -> Talk to Admin'),
    ('maintenance_mode', 'false')
ON CONFLICT (key) DO NOTHING;
