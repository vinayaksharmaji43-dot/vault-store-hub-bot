# VAULT STORE – Official Hub Bot

A modern, production-ready Telegram hub bot built with **Python (`aiogram 3.x`)** and **Supabase PostgreSQL (`asyncpg`)**. All user exploration, customer support, announcements, statistics, and admin management operate directly inside Telegram.

---

## Key Features

- **Main Menu (`/start`)**: Clean inline interface with **Explore All**, **Talk to Admin**, **Announcements**, and **About Vault**.
- **Explore All (Project Directory)**: Dynamic categories (`Telegram Bots`, `Websites & Platforms`, `Other Projects`), keyword search, category filtering, project images/logos, feature lists, Open Bot / Visit Website / Custom external links, and full in-bot admin CRUD.
- **Advanced Supergroup Forum Support System**:
  - Automatic unique Ticket ID (`TKT-XXXX`) and dedicated Forum Topic per customer.
  - Prevents duplicate active tickets per customer.
  - Pinned customer info card (`User ID`, `Username`, `First Name`, `Ticket ID`, `Creation Date`, `Status`).
  - Full 2-way synchronization across **all Telegram message types** (text, photos, videos, documents/PDFs, audio, voice notes, video notes, stickers, GIFs, media albums, locations, venues, contacts) with caption & HTML formatting preservation.
  - Persistent `support_messages` mapping for accurate reply-to-message threading across bot restarts and duplicate/loop prevention.
  - Closed-ticket guard (blocks ordinary replies until reopened) and inline controls (`Close Ticket`, `Reopen Ticket`, `Mark Pending/Open`, `View Customer Details`, `View Ticket History`).
- **Role-Based Admin Management (`/admin`)**:
  - Roles: `Owner`, `Main Admin`, `Support Admin`, `Moderator` with granular server-side permission checks.
  - Owner-only Add/Edit/Remove Admin wizard; Owner can never be removed or demoted.
- **Announcements**: Create, edit, attach media, pin, schedule (UTC), broadcast with rate-limit handling, and track delivery statistics.
- **User Management, Real-Time Statistics & Activity Logs**: Search by ID or `@username`, block/unblock, view ticket history, live DB stats, and full audit trail.

---

## Project Structure

```text
├── bot.py                      # Entrypoint (polling & webhook, scheduler, graceful shutdown)
├── config.py                   # Environment-based configuration (pydantic-settings)
├── requirements.txt
├── render.yaml                 # Render Background Worker blueprint
├── database/
│   ├── schema.sql              # Supabase PostgreSQL schema, indexes, constraints & seed data
│   ├── connection.py           # Asyncpg pool with exponential backoff retries
│   └── repositories.py         # Typed async SQL queries
├── middlewares/
│   ├── auth.py                 # User upsert, block enforcement, server-side RBAC resolution
│   └── throttle.py             # Sliding-window rate limiting & anti-spam
├── services/                   # Business logic & permission enforcement
├── handlers/                   # User, Forum Topic, and Admin Telegram handlers
├── keyboards/                  # Inline keyboards
├── utils/                      # Formatting, secret-redacting logging, unified media relay
└── tests/                      # Automated pytest suite
```

---

## Setup Guide

### 1. Supabase PostgreSQL Setup
1. Create a new project in [Supabase](https://supabase.com/).
2. Open **SQL Editor** in the Supabase dashboard.
3. Paste and run the entire contents of `database/schema.sql`.
4. Copy your PostgreSQL connection string from **Project Settings → Database → Connection String** (URI). Append `?sslmode=require` if not already present.

### 2. Telegram Bot & Support Forum Setup
1. Create a bot with `@BotFather` and copy `BOT_TOKEN`.
2. Get your numeric Telegram User ID (e.g., via `@userinfobot`) for `OWNER_ID`.
3. Create a **Telegram Supergroup**, open **Group Settings → Topics**, and **enable Topics**.
4. Add your bot to the Supergroup as an **Administrator** with at least:
   - `Manage Topics`
   - `Pin Messages`
   - `Delete Messages` (optional)
5. Get the Supergroup's negative chat ID (e.g. `-1001234567890`) for `SUPPORT_FORUM_GROUP_ID`.

### 3. Local Development
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Fill in BOT_TOKEN, OWNER_ID, SUPPORT_FORUM_GROUP_ID, DATABASE_URL in .env

python bot.py
```

### 4. Run Automated Tests
```bash
pytest -v
```

---

## Render Deployment

### Option A: Background Worker (Polling — Recommended)
1. Push this repository to GitHub/GitLab.
2. In Render, click **New → Blueprint** (uses `render.yaml`) or **New → Background Worker**.
3. Set Build Command: `pip install -r requirements.txt`
4. Set Start Command: `python bot.py`
5. Add environment variables in Render Dashboard:
   - `BOT_TOKEN`
   - `OWNER_ID`
   - `SUPPORT_FORUM_GROUP_ID`
   - `DATABASE_URL`
   - `USE_WEBHOOK=false`

### Option B: Web Service (Webhook)
If deploying as a Render Web Service:
- `USE_WEBHOOK=true`
- `WEBHOOK_BASE_URL=https://your-service.onrender.com`
- `WEBHOOK_SECRET=your_random_secret_string`
- Health check path: `/health`

---

## Database Backup & Restore Instructions

### Automated Backups (Supabase)
- Supabase Pro plans include daily automated backups and Point-in-Time Recovery (PITR).

### Manual Backup (`pg_dump`)
Run from any machine with PostgreSQL client tools installed:
```bash
pg_dump "postgresql://postgres:<PASSWORD>@db.<PROJECT_REF>.supabase.co:5432/postgres?sslmode=require" \
  --format=custom \
  --no-owner \
  --no-privileges \
  --file="vault_store_backup_$(date +%Y%m%d_%H%M%S).dump"
```

### Restore from Backup (`pg_restore`)
```bash
pg_restore \
  --dbname="postgresql://postgres:<PASSWORD>@db.<PROJECT_REF>.supabase.co:5432/postgres?sslmode=require" \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  vault_store_backup_YYYYMMDD_HHMMSS.dump
```
