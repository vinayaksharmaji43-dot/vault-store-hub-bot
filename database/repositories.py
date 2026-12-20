"""Async PostgreSQL repository methods for all VAULT STORE tables."""

from datetime import datetime
import json
from typing import Any, Dict, List, Optional

import asyncpg


class Repository:
    """Data access layer wrapping asyncpg pool queries."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool

    @staticmethod
    def _row_to_dict(row: Optional[asyncpg.Record]) -> Optional[Dict[str, Any]]:
        if row is None:
            return None
        data = dict(row)
        for json_key in ("features", "custom_links", "details"):
            if json_key in data and isinstance(data[json_key], str):
                try:
                    data[json_key] = json.loads(data[json_key])
                except json.JSONDecodeError:
                    pass
        return data

    def _rows_to_dicts(self, rows: List[asyncpg.Record]) -> List[Dict[str, Any]]:
        return [self._row_to_dict(r) for r in rows if r is not None]

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    async def upsert_user(
        self,
        user_id: int,
        username: Optional[str],
        first_name: str,
        last_name: Optional[str],
        language_code: Optional[str],
    ) -> Dict[str, Any]:
        query = """
            INSERT INTO users (user_id, username, first_name, last_name, language_code, last_active_at)
            VALUES ($1, $2, $3, $4, $5, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                username = EXCLUDED.username,
                first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name,
                language_code = EXCLUDED.language_code,
                last_active_at = NOW()
            RETURNING *;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                query, user_id, username, first_name or "User", last_name, language_code
            )
            return self._row_to_dict(row)  # type: ignore[return-value]

    async def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM users WHERE user_id = $1;", user_id)
            return self._row_to_dict(row)

    async def get_user_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        clean = username.lstrip("@").strip()
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM users WHERE LOWER(username) = LOWER($1) LIMIT 1;",
                clean,
            )
            return self._row_to_dict(row)

    async def search_users(self, query_text: str, limit: int = 20) -> List[Dict[str, Any]]:
        clean = query_text.strip().lstrip("@")
        async with self.pool.acquire() as conn:
            if clean.isdigit():
                rows = await conn.fetch(
                    "SELECT * FROM users WHERE user_id = $1 LIMIT $2;",
                    int(clean),
                    limit,
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT * FROM users
                    WHERE LOWER(username) LIKE LOWER($1)
                       OR LOWER(first_name) LIKE LOWER($1)
                    ORDER BY last_active_at DESC
                    LIMIT $2;
                    """,
                    f"%{clean}%",
                    limit,
                )
            return self._rows_to_dicts(rows)

    async def list_users(self, offset: int = 0, limit: int = 10) -> List[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM users ORDER BY last_active_at DESC LIMIT $1 OFFSET $2;",
                limit,
                offset,
            )
            return self._rows_to_dicts(rows)

    async def count_users(self) -> int:
        async with self.pool.acquire() as conn:
            return int(await conn.fetchval("SELECT COUNT(*) FROM users;") or 0)

    async def set_user_blocked(
        self, user_id: int, is_blocked: bool, reason: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE users
                SET is_blocked = $2,
                    block_reason = $3
                WHERE user_id = $1
                RETURNING *;
                """,
                user_id,
                is_blocked,
                reason if is_blocked else None,
            )
            return self._row_to_dict(row)

    async def list_active_user_ids(self) -> List[int]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT user_id FROM users WHERE is_blocked = FALSE ORDER BY user_id ASC;"
            )
            return [int(r["user_id"]) for r in rows]

    # ------------------------------------------------------------------
    # Categories
    # ------------------------------------------------------------------
    async def list_categories(self, active_only: bool = True) -> List[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            if active_only:
                rows = await conn.fetch(
                    "SELECT * FROM categories WHERE is_active = TRUE ORDER BY sort_order ASC, id ASC;"
                )
            else:
                rows = await conn.fetch("SELECT * FROM categories ORDER BY sort_order ASC, id ASC;")
            return self._rows_to_dicts(rows)

    async def get_category(self, category_id: int) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM categories WHERE id = $1;", category_id)
            return self._row_to_dict(row)

    async def get_category_by_slug(self, slug: str) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM categories WHERE slug = $1;", slug)
            return self._row_to_dict(row)

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------
    @staticmethod
    def _project_filter_sql(
        category_id: Optional[int] = None,
        enabled_only: bool = True,
        project_type: Optional[str] = None,
        prefix: str = "",
    ) -> tuple[str, List[Any]]:
        conditions: List[str] = []
        params: List[Any] = []
        idx = 1

        if category_id is not None:
            conditions.append(f"{prefix}category_id = ${idx}")
            params.append(category_id)
            idx += 1
        if enabled_only:
            conditions.append(f"{prefix}is_enabled = TRUE")
        if project_type == "bot":
            conditions.append(f"{prefix}bot_url IS NOT NULL AND BTRIM({prefix}bot_url) <> ''")
        elif project_type == "website":
            conditions.append(f"{prefix}website_url IS NOT NULL AND BTRIM({prefix}website_url) <> ''")

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        return where_clause, params

    async def list_projects(
        self,
        category_id: Optional[int] = None,
        enabled_only: bool = True,
        project_type: Optional[str] = None,
        offset: int = 0,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        where_clause, params = self._project_filter_sql(
            category_id=category_id,
            enabled_only=enabled_only,
            project_type=project_type,
            prefix="p.",
        )
        idx = len(params) + 1
        query = f"""
            SELECT p.*, c.name AS category_name, c.icon AS category_icon, c.slug AS category_slug
            FROM projects p
            JOIN categories c ON c.id = p.category_id
            {where_clause}
            ORDER BY p.sort_order ASC, p.id DESC
            LIMIT ${idx} OFFSET ${idx + 1};
        """
        params.extend([limit, offset])
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query, *params)
            return self._rows_to_dicts(rows)

    async def count_projects(
        self,
        category_id: Optional[int] = None,
        enabled_only: bool = True,
        project_type: Optional[str] = None,
    ) -> int:
        where_clause, params = self._project_filter_sql(
            category_id=category_id,
            enabled_only=enabled_only,
            project_type=project_type,
        )
        async with self.pool.acquire() as conn:
            val = await conn.fetchval(f"SELECT COUNT(*) FROM projects {where_clause};", *params)
            return int(val or 0)

    async def search_projects(
        self, keyword: str, enabled_only: bool = True, limit: int = 20
    ) -> List[Dict[str, Any]]:
        pattern = f"%{keyword.strip()}%"
        enabled_sql = "AND p.is_enabled = TRUE" if enabled_only else ""
        query = f"""
            SELECT p.*, c.name AS category_name, c.icon AS category_icon, c.slug AS category_slug
            FROM projects p
            JOIN categories c ON c.id = p.category_id
            WHERE (
                LOWER(p.name) LIKE LOWER($1)
                OR LOWER(p.short_desc) LIKE LOWER($1)
                OR LOWER(p.detailed_info) LIKE LOWER($1)
                OR LOWER(p.features::text) LIKE LOWER($1)
            )
            {enabled_sql}
            ORDER BY p.sort_order ASC, p.id DESC
            LIMIT $2;
        """
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query, pattern, limit)
            return self._rows_to_dicts(rows)

    async def get_project(self, project_id: int) -> Optional[Dict[str, Any]]:
        query = """
            SELECT p.*, c.name AS category_name, c.icon AS category_icon, c.slug AS category_slug
            FROM projects p
            JOIN categories c ON c.id = p.category_id
            WHERE p.id = $1;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(query, project_id)
            return self._row_to_dict(row)

    async def create_project(
        self,
        category_id: int,
        name: str,
        short_desc: str,
        detailed_info: str,
        features: List[str],
        image_file_id: Optional[str] = None,
        image_url: Optional[str] = None,
        bot_url: Optional[str] = None,
        website_url: Optional[str] = None,
        custom_links: Optional[List[Dict[str, str]]] = None,
        created_by: Optional[int] = None,
    ) -> Dict[str, Any]:
        query = """
            INSERT INTO projects (
                category_id, name, short_desc, detailed_info, features,
                image_file_id, image_url, bot_url, website_url, custom_links, created_by
            )
            VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7, $8, $9, $10::jsonb, $11)
            RETURNING *;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                query,
                category_id,
                name,
                short_desc,
                detailed_info,
                json.dumps(features),
                image_file_id,
                image_url,
                bot_url,
                website_url,
                json.dumps(custom_links or []),
                created_by,
            )
            return self._row_to_dict(row)  # type: ignore[return-value]

    async def update_project_field(
        self, project_id: int, field: str, value: Any
    ) -> Optional[Dict[str, Any]]:
        allowed_fields = {
            "category_id",
            "name",
            "short_desc",
            "detailed_info",
            "features",
            "image_file_id",
            "image_url",
            "bot_url",
            "website_url",
            "custom_links",
            "is_enabled",
            "sort_order",
        }
        if field not in allowed_fields:
            raise ValueError(f"Unsupported project field: {field}")

        if field in ("features", "custom_links"):
            query = f"""
                UPDATE projects
                SET {field} = $2::jsonb, updated_at = NOW()
                WHERE id = $1
                RETURNING *;
            """
            param = json.dumps(value)
        else:
            query = f"""
                UPDATE projects
                SET {field} = $2, updated_at = NOW()
                WHERE id = $1
                RETURNING *;
            """
            param = value

        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(query, project_id, param)
            return self._row_to_dict(row)

    async def delete_project(self, project_id: int) -> bool:
        async with self.pool.acquire() as conn:
            res = await conn.execute("DELETE FROM projects WHERE id = $1;", project_id)
            return res.endswith("1")

    # ------------------------------------------------------------------
    # Admins & Permissions
    # ------------------------------------------------------------------
    async def ensure_owner(self, owner_id: int) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO admins (user_id, role, is_active, added_by)
                VALUES ($1, 'owner', TRUE, $1)
                ON CONFLICT (user_id) DO UPDATE SET
                    role = 'owner',
                    is_active = TRUE,
                    updated_at = NOW();
                """,
                owner_id,
            )

    async def get_admin(self, user_id: int) -> Optional[Dict[str, Any]]:
        query = """
            SELECT a.*, u.username, u.first_name
            FROM admins a
            LEFT JOIN users u ON u.user_id = a.user_id
            WHERE a.user_id = $1 AND a.is_active = TRUE;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(query, user_id)
            return self._row_to_dict(row)

    async def list_admins(self) -> List[Dict[str, Any]]:
        query = """
            SELECT a.*, u.username, u.first_name
            FROM admins a
            LEFT JOIN users u ON u.user_id = a.user_id
            WHERE a.is_active = TRUE
            ORDER BY
                CASE a.role
                    WHEN 'owner' THEN 1
                    WHEN 'main_admin' THEN 2
                    WHEN 'support_admin' THEN 3
                    ELSE 4
                END,
                a.created_at ASC;
        """
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query)
            return self._rows_to_dicts(rows)

    async def upsert_admin(
        self, user_id: int, role: str, added_by: int
    ) -> Dict[str, Any]:
        query = """
            INSERT INTO admins (user_id, role, is_active, added_by, updated_at)
            VALUES ($1, $2, TRUE, $3, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                role = EXCLUDED.role,
                is_active = TRUE,
                added_by = EXCLUDED.added_by,
                updated_at = NOW()
            RETURNING *;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(query, user_id, role, added_by)
            return self._row_to_dict(row)  # type: ignore[return-value]

    async def remove_admin(self, user_id: int) -> bool:
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM admin_permissions WHERE user_id = $1;", user_id)
            res = await conn.execute("DELETE FROM admins WHERE user_id = $1;", user_id)
            return res.endswith("1")

    async def get_admin_permissions(self, user_id: int) -> Dict[str, bool]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT permission, granted FROM admin_permissions WHERE user_id = $1;",
                user_id,
            )
            return {r["permission"]: bool(r["granted"]) for r in rows}

    async def set_admin_permissions_bulk(
        self, user_id: int, permissions: Dict[str, bool]
    ) -> None:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                for perm, granted in permissions.items():
                    await conn.execute(
                        """
                        INSERT INTO admin_permissions (user_id, permission, granted, updated_at)
                        VALUES ($1, $2, $3, NOW())
                        ON CONFLICT (user_id, permission) DO UPDATE SET
                            granted = EXCLUDED.granted,
                            updated_at = NOW();
                        """,
                        user_id,
                        perm,
                        granted,
                    )

    # ------------------------------------------------------------------
    # Support Tickets & Messages
    # ------------------------------------------------------------------
    async def get_active_ticket_for_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        query = """
            SELECT * FROM support_tickets
            WHERE user_id = $1 AND status IN ('open', 'pending')
            ORDER BY created_at DESC
            LIMIT 1;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(query, user_id)
            return self._row_to_dict(row)

    async def get_ticket_by_id(self, ticket_id: int) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM support_tickets WHERE id = $1;", ticket_id)
            return self._row_to_dict(row)

    async def get_ticket_by_thread(
        self, forum_chat_id: int, forum_thread_id: int
    ) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT * FROM support_tickets
                WHERE forum_chat_id = $1 AND forum_thread_id = $2
                LIMIT 1;
                """,
                forum_chat_id,
                forum_thread_id,
            )
            return self._row_to_dict(row)

    async def list_user_tickets(self, user_id: int, limit: int = 10) -> List[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM support_tickets
                WHERE user_id = $1
                ORDER BY created_at DESC
                LIMIT $2;
                """,
                user_id,
                limit,
            )
            return self._rows_to_dicts(rows)

    async def next_ticket_code(self) -> str:
        async with self.pool.acquire() as conn:
            seq_val = await conn.fetchval("SELECT nextval('ticket_code_seq');")
            return f"TKT-{int(seq_val):04d}"

    async def create_ticket(
        self,
        ticket_code: str,
        user_id: int,
        forum_chat_id: int,
        forum_thread_id: int,
        info_message_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        query = """
            INSERT INTO support_tickets (
                ticket_code, user_id, forum_chat_id, forum_thread_id, info_message_id, status
            )
            VALUES ($1, $2, $3, $4, $5, 'open')
            RETURNING *;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                query, ticket_code, user_id, forum_chat_id, forum_thread_id, info_message_id
            )
            return self._row_to_dict(row)  # type: ignore[return-value]

    async def update_ticket_info_message(self, ticket_id: int, info_message_id: int) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE support_tickets SET info_message_id = $2, updated_at = NOW() WHERE id = $1;",
                ticket_id,
                info_message_id,
            )

    async def update_ticket_status(
        self, ticket_id: int, status: str, actor_id: Optional[int] = None
    ) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            if status == "closed":
                row = await conn.fetchrow(
                    """
                    UPDATE support_tickets
                    SET status = 'closed', closed_by = $2, closed_at = NOW(), updated_at = NOW()
                    WHERE id = $1
                    RETURNING *;
                    """,
                    ticket_id,
                    actor_id,
                )
            else:
                row = await conn.fetchrow(
                    """
                    UPDATE support_tickets
                    SET status = $2, closed_by = NULL, closed_at = NULL, updated_at = NOW()
                    WHERE id = $1
                    RETURNING *;
                    """,
                    ticket_id,
                    status,
                )
            return self._row_to_dict(row)

    async def save_support_message(
        self,
        ticket_id: int,
        direction: str,
        sender_user_id: int,
        user_chat_id: int,
        user_message_id: int,
        forum_chat_id: int,
        forum_thread_id: int,
        forum_message_id: int,
        media_group_id: Optional[str] = None,
        message_type: str = "text",
        text_preview: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        query = """
            INSERT INTO support_messages (
                ticket_id, direction, sender_user_id,
                user_chat_id, user_message_id,
                forum_chat_id, forum_thread_id, forum_message_id,
                media_group_id, message_type, text_preview
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            ON CONFLICT DO NOTHING
            RETURNING *;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                query,
                ticket_id,
                direction,
                sender_user_id,
                user_chat_id,
                user_message_id,
                forum_chat_id,
                forum_thread_id,
                forum_message_id,
                media_group_id,
                message_type,
                text_preview,
            )
            return self._row_to_dict(row)

    async def get_mapping_by_user_msg(
        self, user_chat_id: int, user_message_id: int
    ) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT * FROM support_messages
                WHERE user_chat_id = $1 AND user_message_id = $2
                LIMIT 1;
                """,
                user_chat_id,
                user_message_id,
            )
            return self._row_to_dict(row)

    async def get_mapping_by_forum_msg(
        self, forum_chat_id: int, forum_message_id: int
    ) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT * FROM support_messages
                WHERE forum_chat_id = $1 AND forum_message_id = $2
                LIMIT 1;
                """,
                forum_chat_id,
                forum_message_id,
            )
            return self._row_to_dict(row)

    # ------------------------------------------------------------------
    # Announcements
    # ------------------------------------------------------------------
    async def create_announcement(
        self,
        title: str,
        body: str,
        media_type: Optional[str] = None,
        media_file_id: Optional[str] = None,
        media_url: Optional[str] = None,
        is_pinned: bool = False,
        status: str = "draft",
        scheduled_at: Optional[datetime] = None,
        created_by: Optional[int] = None,
    ) -> Dict[str, Any]:
        query = """
            INSERT INTO announcements (
                title, body, media_type, media_file_id, media_url, is_pinned, status, scheduled_at, created_by
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            RETURNING *;
        """
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                query,
                title,
                body,
                media_type,
                media_file_id,
                media_url,
                is_pinned,
                status,
                scheduled_at,
                created_by,
            )
            return self._row_to_dict(row)  # type: ignore[return-value]

    async def update_announcement_field(
        self, announcement_id: int, field: str, value: Any
    ) -> Optional[Dict[str, Any]]:
        allowed = {
            "title",
            "body",
            "media_type",
            "media_file_id",
            "media_url",
            "is_pinned",
            "status",
            "scheduled_at",
        }
        if field not in allowed:
            raise ValueError(f"Unsupported announcement field: {field}")
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                f"UPDATE announcements SET {field} = $2, updated_at = NOW() WHERE id = $1 RETURNING *;",
                announcement_id,
                value,
            )
            return self._row_to_dict(row)

    async def delete_announcement(self, announcement_id: int) -> bool:
        async with self.pool.acquire() as conn:
            res = await conn.execute("DELETE FROM announcements WHERE id = $1;", announcement_id)
            return res.endswith("1")

    async def get_announcement(self, announcement_id: int) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM announcements WHERE id = $1;", announcement_id)
            return self._row_to_dict(row)

    async def list_announcements(
        self,
        published_only: bool = True,
        offset: int = 0,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        where = "WHERE status = 'published'" if published_only else ""
        query = f"""
            SELECT * FROM announcements
            {where}
            ORDER BY is_pinned DESC, COALESCE(published_at, created_at) DESC, id DESC
            LIMIT $1 OFFSET $2;
        """
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query, limit, offset)
            return self._rows_to_dicts(rows)

    async def count_announcements(self, published_only: bool = True) -> int:
        where = "WHERE status = 'published'" if published_only else ""
        async with self.pool.acquire() as conn:
            val = await conn.fetchval(f"SELECT COUNT(*) FROM announcements {where};")
            return int(val or 0)

    async def list_due_scheduled_announcements(self) -> List[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM announcements
                WHERE status = 'scheduled' AND scheduled_at <= NOW()
                ORDER BY scheduled_at ASC;
                """
            )
            return self._rows_to_dicts(rows)

    async def mark_announcement_published(
        self,
        announcement_id: int,
        total_targets: int,
        sent_count: int,
        failed_count: int,
        blocked_count: int,
    ) -> Optional[Dict[str, Any]]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE announcements
                SET status = 'published',
                    published_at = NOW(),
                    total_targets = $2,
                    sent_count = $3,
                    failed_count = $4,
                    blocked_count = $5,
                    updated_at = NOW()
                WHERE id = $1
                RETURNING *;
                """,
                announcement_id,
                total_targets,
                sent_count,
                failed_count,
                blocked_count,
            )
            return self._row_to_dict(row)

    # ------------------------------------------------------------------
    # Activity Logs
    # ------------------------------------------------------------------
    async def log_activity(
        self,
        admin_id: int,
        action: str,
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO activity_logs (admin_id, action, target_type, target_id, details)
                VALUES ($1, $2, $3, $4, $5::jsonb);
                """,
                admin_id,
                action,
                target_type,
                target_id,
                json.dumps(details or {}),
            )

    async def list_activity_logs(
        self, admin_id: Optional[int] = None, offset: int = 0, limit: int = 15
    ) -> List[Dict[str, Any]]:
        if admin_id is not None:
            query = """
                SELECT l.*, u.username, u.first_name
                FROM activity_logs l
                LEFT JOIN users u ON u.user_id = l.admin_id
                WHERE l.admin_id = $1
                ORDER BY l.created_at DESC
                LIMIT $2 OFFSET $3;
            """
            params: List[Any] = [admin_id, limit, offset]
        else:
            query = """
                SELECT l.*, u.username, u.first_name
                FROM activity_logs l
                LEFT JOIN users u ON u.user_id = l.admin_id
                ORDER BY l.created_at DESC
                LIMIT $1 OFFSET $2;
            """
            params = [limit, offset]

        async with self.pool.acquire() as conn:
            rows = await conn.fetch(query, *params)
            return self._rows_to_dicts(rows)

    # ------------------------------------------------------------------
    # Bot Settings
    # ------------------------------------------------------------------
    async def get_setting(self, key: str, default: str = "") -> str:
        async with self.pool.acquire() as conn:
            val = await conn.fetchval("SELECT value FROM bot_settings WHERE key = $1;", key)
            return str(val) if val is not None else default

    async def get_all_settings(self) -> Dict[str, str]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch("SELECT key, value FROM bot_settings ORDER BY key ASC;")
            return {r["key"]: r["value"] for r in rows}

    async def set_setting(self, key: str, value: str, updated_by: Optional[int] = None) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO bot_settings (key, value, updated_by, updated_at)
                VALUES ($1, $2, $3, NOW())
                ON CONFLICT (key) DO UPDATE SET
                    value = EXCLUDED.value,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = NOW();
                """,
                key,
                value,
                updated_by,
            )

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------
    async def get_dashboard_stats(self) -> Dict[str, Any]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                    (SELECT COUNT(*) FROM users) AS total_users,
                    (SELECT COUNT(*) FROM users WHERE is_blocked = FALSE AND last_active_at >= NOW() - INTERVAL '30 days') AS active_users,
                    (SELECT COUNT(*) FROM users WHERE is_blocked = TRUE) AS blocked_users,
                    (SELECT COUNT(*) FROM projects) AS total_projects,
                    (SELECT COUNT(*) FROM projects WHERE is_enabled = TRUE) AS enabled_projects,
                    (SELECT COUNT(*) FROM support_tickets) AS total_tickets,
                    (SELECT COUNT(*) FROM support_tickets WHERE status = 'open') AS open_tickets,
                    (SELECT COUNT(*) FROM support_tickets WHERE status = 'pending') AS pending_tickets,
                    (SELECT COUNT(*) FROM support_tickets WHERE status = 'closed') AS closed_tickets,
                    (SELECT COUNT(*) FROM admins WHERE is_active = TRUE) AS total_admins,
                    (SELECT COUNT(*) FROM announcements WHERE status = 'published') AS published_announcements;
                """
            )
            recent_logs = await conn.fetch(
                """
                SELECT l.action, l.admin_id, l.created_at, u.first_name
                FROM activity_logs l
                LEFT JOIN users u ON u.user_id = l.admin_id
                ORDER BY l.created_at DESC
                LIMIT 5;
                """
            )
            stats = dict(row) if row else {}
            stats["recent_activity"] = self._rows_to_dicts(recent_logs)
            return stats
