# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""
UsersRepository module for Coyote4
===============================

This module defines the `UsersRepository` class used for accessing and managing
user data in MongoDB.

It is part of the MongoDB infrastructure layer.
"""

# -------------------------------------------------------------------------
# Imports
# -------------------------------------------------------------------------
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from coyote.application.accounts.recovery import RecoveryRepository
from coyote.config.constants import AUTH_PROVIDER_LOCAL
from coyote.contracts.operations import OperationResult
from pymongo import ReturnDocument

from coyote_mongo.repositories.base import BaseRepository
from coyote_mongo.results import (
    operation_from_delete,
    operation_from_insert_one,
    operation_from_update,
)

# -------------------------------------------------------------------------
# Class Definition
# -------------------------------------------------------------------------
if TYPE_CHECKING:
    from coyote_mongo.runtime_adapter import MongoAdapter


class UsersRepository(BaseRepository, RecoveryRepository):
    """
    The UsersRepository class provides methods to manage user data in the database.

    This class includes functionality for retrieving, creating, updating, and deleting user records,
    as well as managing user-specific attributes such as passwords, active status, and last login timestamps.
    """

    adapter: MongoAdapter

    def __init__(self, adapter):
        """
        Initialize the repository with a given adapter and bind the collection.
        """
        super().__init__(adapter)
        self.set_collection(self.adapter.users_collection)

    def ensure_indexes(self) -> None:
        """
        Create minimal indexes for hot user lookup/count paths.

        Kept intentionally small to avoid unnecessary disk growth.
        """
        col = self.get_collection()
        col.create_index(
            [("username", 1)],
            name="username_1",
            unique=True,
            background=True,
            partialFilterExpression={"username": {"$exists": True, "$type": "string"}},
        )
        col.create_index(
            [("email", 1)],
            name="email_1",
            unique=True,
            background=True,
            partialFilterExpression={"email": {"$exists": True, "$type": "string"}},
        )
        col.create_index([("roles", 1)], name="roles_1", background=True)
        col.create_index([("is_active", 1)], name="is_active_1", background=True)
        col.create_index([("firstname", 1)], name="firstname_1", background=True)
        col.create_index(
            [("password_recovery.status", 1), ("password_recovery.requested_at", 1)],
            name="password_recovery_pending",
        )

    def count_users(self, is_active: bool | None = None) -> int:
        """
        Count users with an optional active-status filter.
        """
        query = {}
        if is_active is not None:
            query["is_active"] = is_active
        return int(self.get_collection().count_documents(query))

    @staticmethod
    def _normalize_user_id(value: str | None) -> str | None:
        """Normalize user id.

        Args:
                value: Value.

        Returns:
                The  normalize user id result.
        """
        if value is None:
            return None
        normalized = str(value).strip().lower()
        return normalized or None

    def _identity_query(self, identity: str | None) -> dict:
        """Return identity lookup query using username as canonical key."""
        normalized = self._normalize_user_id(identity)
        if not normalized:
            return {"_id": None}
        return {"username": normalized}

    def user_by_email(self, email: str) -> dict | None:
        """Return a user by canonical email only."""
        normalized = self._normalize_user_id(email)
        if not normalized:
            return None
        doc = self.get_collection().find_one({"email": normalized})
        return dict(doc) if doc else None

    def user_by_username(self, username: str) -> dict | None:
        """Return a user by canonical username only."""
        normalized = self._normalize_user_id(username)
        if not normalized:
            return None
        doc = self.get_collection().find_one({"username": normalized})
        return dict(doc) if doc else None

    def user(self, user_mail: str) -> dict | None:
        """
        Retrieves a user document from the database by email.
        Args:
            user_mail (str): The email address of the user.
        Returns:
            dict: A dictionary representation of the user document.
        """
        normalized = self._normalize_user_id(user_mail)
        if not normalized:
            return None
        col = self.get_collection()
        doc = col.find_one({"email": normalized}) or col.find_one({"username": normalized})
        return dict(doc) if doc else None

    def user_with_id(self, user_id: str) -> dict | None:
        """
        Retrieve a user document from the database by user ID.
        Args:
            user_id (str): The unique identifier of the user.
        Returns:
            dict | None: A dictionary representation of the user document, or None when missing.
        """
        normalized = self._normalize_user_id(user_id)
        if not normalized:
            return None
        doc = self.get_collection().find_one(self._identity_query(normalized))
        return dict(doc) if doc else None

    def ensure_username(self, user_data: dict) -> dict:
        """
        Ensure user payload contains explicit business key (`username`).
        """
        if not isinstance(user_data, dict):
            return user_data
        normalized = self._normalize_user_id(user_data.get("username"))
        if normalized:
            user_data["username"] = normalized
            return user_data
        raise ValueError("users.username is required in strict business-key mode")

    def update_password(self, username, password_hash) -> OperationResult:
        """
        Updates the password for a given username in the database.
        Args:
            username (str): The username of the user whose password is to be updated.
            password_hash (str): The new hashed password to set.
        Returns:
            None
        """
        normalized = self._normalize_user_id(username)
        result = self.write(
            self.get_collection(),
            "update_one",
            self._identity_query(normalized),
            {"$set": {"password": password_hash}},
        )
        operation = operation_from_update(result)
        if operation.modified_count:
            self.invalidate_dashboard_metrics()
        return operation

    def upgrade_password_hash(self, username: str, previous: str, replacement: str) -> bool:
        """Upgrade a verified hash only while the same active account still owns it."""
        query = self._identity_query(self._normalize_user_id(username))
        result = self.write(
            self.get_collection(),
            "update_one",
            {**query, "password": previous, "is_active": {"$ne": False}},
            {"$set": {"password": replacement}},
        )
        return bool(result.modified_count)

    def user_exists(self, user_id=None, email=None, username=None) -> bool:
        """
        Check if a user exists in the database by user ID or email.
        Args:
            user_id (str, optional): The unique identifier of the user.
            email (str, optional): The email address of the user.
        Returns:
            bool: True if the user exists in the database, False otherwise.
        """
        if email:
            return bool(self.get_collection().find_one({"email": email}))

        identity = username or user_id
        if identity:
            normalized = self._normalize_user_id(identity)
            return bool(self.get_collection().find_one(self._identity_query(normalized)))

        return False

    def create_user(self, user_data: dict) -> OperationResult:
        """
        Inserts a new user document into the database.
        Args:
            user_data (dict): A dictionary containing user information to be stored.
        Returns:
            Structured write result for the insert.
        """
        payload = self.ensure_username(dict(user_data))
        result = self.write(self.get_collection(), "insert_one", payload)
        operation = operation_from_insert_one(result)
        self.invalidate_dashboard_metrics()
        return operation

    def dashboard_accounts(self, username: str) -> list[dict]:
        """Resolve the requested scope by indexed login or historical string document ID."""
        return list(
            self.get_collection().find({"$or": [{"username": username}, {"_id": username}]})
        )

    def get_all_users(self) -> list:
        """
        Retrieve all users from the database, sorted by fullname in ascending order.
        Returns:
            list: A list of user documents.
        """
        return list(self.get_collection().find().sort("firstname", 1))

    def list_active_users_for_notifications(
        self, *, role_ids: list[str] | None = None
    ) -> list[dict]:
        """Return active notification recipients, optionally limited by role."""
        query: dict = {"is_active": {"$ne": False}}
        normalized_roles = sorted(
            {
                role
                for value in (role_ids or [])
                if (role := self._normalize_user_id(value)) is not None
            }
        )
        if normalized_roles:
            query["roles"] = {"$in": normalized_roles}
        projection = {
            "username": 1,
            "firstname": 1,
            "lastname": 1,
            "fullname": 1,
            "email": 1,
            "roles": 1,
            "asp_ids": 1,
            "assay_access": 1,
            "asp_groups": 1,
            "envs": 1,
        }
        return list(self.get_collection().find(query, projection).sort("username", 1))

    def search_users(
        self, *, q: str = "", page: int = 1, per_page: int = 30
    ) -> tuple[list[dict], int]:
        """Search users directly in MongoDB and return paged results."""
        normalized_q = str(q or "").strip()
        query: dict = {}
        if normalized_q:
            pattern = re.escape(normalized_q)
            query["$or"] = [
                {"username": {"$regex": pattern, "$options": "i"}},
                {"email": {"$regex": pattern, "$options": "i"}},
                {"fullname": {"$regex": pattern, "$options": "i"}},
                {"firstname": {"$regex": pattern, "$options": "i"}},
                {"lastname": {"$regex": pattern, "$options": "i"}},
                {"roles": {"$regex": pattern, "$options": "i"}},
                {"job_title": {"$regex": pattern, "$options": "i"}},
            ]
        page = max(1, int(page or 1))
        per_page = max(1, min(int(per_page or 30), 200))
        skip = (page - 1) * per_page
        col = self.get_collection()
        total = int(col.count_documents(query))
        docs = list(
            col.find(query).sort([("firstname", 1), ("username", 1)]).skip(skip).limit(per_page)
        )
        return docs, total

    def get_dashboard_user_rollup(self) -> dict:
        """
        Aggregate user counts/role breakdowns for dashboard payloads.
        """
        pipeline = [
            {
                "$facet": {
                    "counts": [
                        {
                            "$group": {
                                "_id": None,
                                "users_total": {"$sum": 1},
                                "users_active": {
                                    "$sum": {"$cond": [{"$eq": ["$is_active", True]}, 1, 0]}
                                },
                            }
                        },
                        {"$project": {"_id": 0, "users_total": 1, "users_active": 1}},
                    ],
                    "role_counts": [
                        {
                            "$project": {
                                "roles": {
                                    "$cond": [
                                        {"$gt": [{"$size": {"$ifNull": ["$roles", []]}}, 0]},
                                        "$roles",
                                        ["unknown"],
                                    ]
                                }
                            }
                        },
                        {"$unwind": "$roles"},
                        {
                            "$project": {
                                "role": {"$toLower": {"$trim": {"input": "$roles", "chars": " "}}}
                            }
                        },
                        {"$group": {"_id": "$role", "count": {"$sum": 1}}},
                    ],
                    "profession_role": [
                        {
                            "$project": {
                                "roles": {
                                    "$cond": [
                                        {"$gt": [{"$size": {"$ifNull": ["$roles", []]}}, 0]},
                                        "$roles",
                                        ["unknown"],
                                    ]
                                },
                                "profession": {
                                    "$let": {
                                        "vars": {
                                            "resolved": {
                                                "$ifNull": [
                                                    "$job_title",
                                                    {
                                                        "$ifNull": [
                                                            "$profession",
                                                            {"$ifNull": ["$title", "Unknown"]},
                                                        ]
                                                    },
                                                ]
                                            }
                                        },
                                        "in": {
                                            "$cond": [
                                                {
                                                    "$eq": [
                                                        {
                                                            "$trim": {
                                                                "input": {
                                                                    "$toString": "$$resolved"
                                                                },
                                                                "chars": " ",
                                                            }
                                                        },
                                                        "",
                                                    ]
                                                },
                                                "Unknown",
                                                {
                                                    "$trim": {
                                                        "input": {"$toString": "$$resolved"},
                                                        "chars": " ",
                                                    }
                                                },
                                            ]
                                        },
                                    }
                                },
                            }
                        },
                        {"$unwind": "$roles"},
                        {
                            "$project": {
                                "role": {"$toLower": {"$trim": {"input": "$roles", "chars": " "}}},
                                "profession": 1,
                            }
                        },
                        {
                            "$group": {
                                "_id": {"profession": "$profession", "role": "$role"},
                                "count": {"$sum": 1},
                            }
                        },
                    ],
                }
            }
        ]

        doc = (list(self.get_collection().aggregate(pipeline, allowDiskUse=True)) or [{}])[0]
        counts_doc = (doc.get("counts") or [{}])[0]
        role_counts: dict[str, int] = {}
        for row in doc.get("role_counts", []) or []:
            role_counts[str(row.get("_id") or "unknown")] = int(row.get("count", 0) or 0)

        profession_role_matrix: dict[str, dict[str, int]] = {}
        for row in doc.get("profession_role", []) or []:
            key = row.get("_id") or {}
            profession = str(key.get("profession") or "Unknown")
            role = str(key.get("role") or "unknown")
            profession_role_matrix.setdefault(profession, {})
            profession_role_matrix[profession][role] = int(row.get("count", 0) or 0)

        return {
            "users_total": int(counts_doc.get("users_total", 0) or 0),
            "users_active": int(counts_doc.get("users_active", 0) or 0),
            "role_user_counts": role_counts,
            "profession_role_matrix": profession_role_matrix,
        }

    def delete_user(self, user_id, *, expected_version: int | None) -> OperationResult:
        """Delete only the account revision used for the authorization decision.

        Args:
            user_id: Username or persisted identity to delete.
            expected_version: Observed revision, or None for a record without a version.

        Returns:
            Delete counts; zero means the account changed or was already removed.
        """
        normalized = self._normalize_user_id(user_id)
        result = self.write(
            self.get_collection(),
            "delete_one",
            {
                **self._identity_query(normalized),
                "version": expected_version if expected_version is not None else {"$exists": False},
            },
        )
        operation = operation_from_delete(result)
        self.invalidate_dashboard_metrics()
        return operation

    def update_user(
        self, user_id, user_data, *, fields: set[str], expected_version: int | None
    ) -> OperationResult:
        """Update selected account fields without replacing authentication state.

        Args:
            user_id: Username or persisted identity of the account.
            user_data: Validated values; only explicitly selected fields are persisted.
            fields: Server-selected administrative or self-service fields to update.
            expected_version: Observed revision, or None when the record has no version.

        Returns:
            Write counts; no match means the account was removed or concurrently edited.

        Raises:
            ValueError: The requested fields include credentials or immutable metadata.

        Notes:
            Passwords, reset tokens, login timestamps and unselected preferences are
            untouched. The version check and field updates are one atomic operation.
        """
        allowed = {
            "email",
            "firstname",
            "lastname",
            "fullname",
            "job_title",
            "auth_type",
            "roles",
            "assay_access",
            "environments",
            "asp_ids",
            "asp_groups",
            "ui_settings",
            "is_active",
            "updated_by",
            "updated_on",
        }
        if fields - allowed:
            raise ValueError("Account update includes protected fields")
        normalized = self._normalize_user_id(user_id)
        payload = {key: user_data[key] for key in fields}
        payload["version"] = (expected_version or 1) + 1
        result = self.write(
            self.get_collection(),
            "update_one",
            {
                **self._identity_query(normalized),
                "version": expected_version if expected_version is not None else {"$exists": False},
            },
            {"$set": payload},
        )
        operation = operation_from_update(result)
        self.invalidate_dashboard_metrics()
        return operation

    def update_user_last_login(self, user_id: str):
        """
        Updates the last login timestamp for a user in the database.

        Args:
            user_id (str): The unique identifier of the user.
        """
        normalized = self._normalize_user_id(user_id)
        self.write(
            self.get_collection(),
            "update_one",
            self._identity_query(normalized),
            {"$set": {"last_login": datetime.now(timezone.utc)}},
        )

    def toggle_user_active(self, user_id: str, active_status: bool) -> bool:
        """
        Toggles the active status of a user in the database.
        Args:
            user_id (str): The unique identifier of the user.
            active_status (bool): The desired active status to set.
        Returns:
            bool: True if the update was successful, False otherwise.
        """
        normalized = self._normalize_user_id(user_id)
        result = self.write(
            self.get_collection(),
            "update_one",
            self._identity_query(normalized),
            {"$set": {"is_active": active_status}, "$inc": {"version": 1}},
        )
        self.invalidate_dashboard_metrics()
        return bool(getattr(result, "modified_count", 0) or getattr(result, "matched_count", 0))

    def set_password_action_token(
        self,
        *,
        user_id: str,
        token_hash: str,
        purpose: str,
        expires_at: datetime,
        issued_by: str | None = None,
    ) -> None:
        """Persist one-time password token metadata."""
        normalized = self._normalize_user_id(user_id)
        payload = {
            "password_action_token_hash": str(token_hash),
            "password_action_purpose": str(purpose),
            "password_action_expires_at": expires_at,
            "password_action_issued_at": datetime.now(timezone.utc),
        }
        if issued_by:
            payload["password_action_issued_by"] = str(issued_by)
        self.write(
            self.get_collection(),
            "update_one",
            self._identity_query(normalized),
            {"$set": payload},
        )

    def consume_password_action_token(
        self, *, user_id: str, token_hash: str, purpose: str, password_hash: str
    ) -> bool:
        """Consume a valid token and replace the password in one atomic update."""
        normalized = self._normalize_user_id(user_id)
        now = datetime.now(timezone.utc)
        result = self.write(
            self.get_collection(),
            "update_one",
            {
                **self._identity_query(normalized),
                "password_action_token_hash": str(token_hash),
                "password_action_purpose": str(purpose),
                "password_action_expires_at": {"$gt": now},
                "is_active": True,
                "auth_type": AUTH_PROVIDER_LOCAL,
            },
            {
                "$set": {
                    "password": str(password_hash),
                    "must_change_password": False,
                    "password_updated_on": now,
                },
                "$unset": {
                    "password_action_token_hash": "",
                    "password_action_purpose": "",
                    "password_action_expires_at": "",
                    "password_action_issued_at": "",
                    "password_action_issued_by": "",
                },
            },
        )
        return result.modified_count == 1

    def set_local_password(
        self,
        *,
        user_id: str,
        password_hash: str,
        expected_password_hash: str,
        require_password_change: bool = False,
    ) -> bool:
        """Replace a verified local credential only while it is still current.

        Args:
            user_id: Account whose current password was verified by the caller.
            password_hash: Newly derived password hash, never plaintext.
            expected_password_hash: Exact stored hash used for current-password verification.
            require_password_change: Whether another replacement is required at next login.

        Returns:
            True when replaced; False after a concurrent password change, account
            removal, deactivation, or removal of local authentication.

        Notes:
            Clears outstanding reset tokens atomically without enabling any provider.
        """
        normalized = self._normalize_user_id(user_id)
        result = self.write(
            self.get_collection(),
            "update_one",
            {
                **self._identity_query(normalized),
                "password": expected_password_hash,
                "is_active": True,
                "auth_type": AUTH_PROVIDER_LOCAL,
            },
            {
                "$set": {
                    "password": str(password_hash),
                    "must_change_password": bool(require_password_change),
                    "password_updated_on": datetime.now(timezone.utc),
                },
                "$unset": {
                    "password_action_token_hash": "",
                    "password_action_purpose": "",
                    "password_action_expires_at": "",
                    "password_action_issued_at": "",
                    "password_action_issued_by": "",
                },
            },
        )
        return result.modified_count == 1

    def request_recovery(self, username: str, record: dict) -> dict | None:
        """Open one pending request atomically, without modifying credentials."""
        col = self._recovery_collection()
        query = {
            "username": username,
            "is_active": {"$ne": False},
            "auth_type": record["provider"],
            "password_recovery.status": {"$ne": "pending"},
        }
        doc = self.write(
            col,
            "find_one_and_update",
            query,
            {"$set": {"password_recovery": record}},
            return_document=ReturnDocument.AFTER,
        )
        if not doc:
            doc = col.find_one(
                {
                    "username": username,
                    "is_active": {"$ne": False},
                    "password_recovery.status": "pending",
                }
            )
        return (doc or {}).get("password_recovery")

    def recovery_requests(self) -> list[dict]:
        """List pending requests, projecting away all credential fields."""
        return [
            row["password_recovery"]
            for row in self._recovery_collection()
            .find(
                {"password_recovery.status": "pending", "is_active": {"$ne": False}},
                {"_id": 0, "password_recovery": 1},
            )
            .sort("password_recovery.requested_at", 1)
            .limit(200)
        ]

    def complete_recovery(self, request_id: str, actor: str) -> dict | None:
        """Compare and set completion; retries preserve the first completion actor."""
        col = self._recovery_collection()
        query = {"password_recovery.request_id": request_id, "is_active": {"$ne": False}}
        doc = col.find_one(query, {"password_recovery": 1, "auth_type": 1})
        if not doc or doc["password_recovery"]["provider"] not in doc.get("auth_type", []):
            return None
        result = self.write(
            col,
            "find_one_and_update",
            {
                **query,
                "password_recovery.status": "pending",
                "auth_type": doc["password_recovery"]["provider"],
            },
            {
                "$set": {
                    "password_recovery.status": "completed",
                    "password_recovery.completed_at": datetime.now(timezone.utc),
                    "password_recovery.completed_by": actor,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if not result:
            result = col.find_one(
                {
                    **query,
                    "password_recovery.status": "completed",
                    "auth_type": doc["password_recovery"]["provider"],
                }
            )
        return (result or {}).get("password_recovery")

    def _recovery_collection(self):
        """Decode recovery timestamps as UTC without changing other user operations."""
        collection = self.get_collection()
        return collection.with_options(
            codec_options=collection.codec_options.with_options(tz_aware=True)
        )
