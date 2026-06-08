#!/usr/bin/env python3
"""
Reviewer 分析结果缓存管理。
"""

import hashlib
import json
import os
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional


class ReviewerAnalysisCacheManager:
    def __init__(self, db_path: str = "data/literature.db"):
        if not os.path.isabs(db_path):
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            db_path = os.path.join(project_root, db_path)
        self.db_path = db_path
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS reviewer_analysis_cache (
                cache_key TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                paper_hash TEXT NOT NULL,
                skill_ids_json TEXT NOT NULL,
                selected_skills_json TEXT NOT NULL,
                review_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_reviewer_analysis_lookup
            ON reviewer_analysis_cache (user_id, paper_hash)
            """
        )
        conn.commit()
        conn.close()

    def _build_cache_key(self, user_id: str, paper_hash: str, skill_ids: List[str]) -> str:
        normalized_skill_ids = sorted(str(skill_id) for skill_id in skill_ids)
        raw = f"{user_id}:{paper_hash}:{'|'.join(normalized_skill_ids)}"
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def get_cached_review(
        self,
        user_id: str,
        paper_hash: str,
        skill_ids: List[str],
    ) -> Optional[Dict]:
        cache_key = self._build_cache_key(user_id, paper_hash, skill_ids)
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM reviewer_analysis_cache WHERE cache_key = ?",
            (cache_key,),
        )
        row = cur.fetchone()
        conn.close()
        if not row:
            return None
        return {
            "cache_key": row["cache_key"],
            "user_id": row["user_id"],
            "paper_hash": row["paper_hash"],
            "skill_ids": json.loads(row["skill_ids_json"]),
            "selected_skills": json.loads(row["selected_skills_json"]),
            "review": json.loads(row["review_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_history(self, user_id: str, paper_hash: str) -> List[Dict]:
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM reviewer_analysis_cache
            WHERE user_id = ? AND paper_hash = ?
            ORDER BY updated_at DESC
            """,
            (user_id, paper_hash),
        )
        rows = cur.fetchall()
        conn.close()
        history = []
        for row in rows:
            history.append(
                {
                    "cache_key": row["cache_key"],
                    "user_id": row["user_id"],
                    "paper_hash": row["paper_hash"],
                    "skill_ids": json.loads(row["skill_ids_json"]),
                    "selected_skills": json.loads(row["selected_skills_json"]),
                    "review": json.loads(row["review_json"]),
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
            )
        return history

    def delete_cached_review(
        self,
        user_id: str,
        paper_hash: str,
        skill_ids: List[str],
    ) -> bool:
        cache_key = self._build_cache_key(user_id, paper_hash, skill_ids)
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            """
            DELETE FROM reviewer_analysis_cache
            WHERE cache_key = ? AND user_id = ?
            """,
            (cache_key, user_id),
        )
        deleted = cur.rowcount > 0
        conn.commit()
        conn.close()
        return deleted

    def cache_review(
        self,
        user_id: str,
        paper_hash: str,
        skill_ids: List[str],
        selected_skills: List[Dict],
        review: Dict,
    ) -> None:
        normalized_skill_ids = sorted(str(skill_id) for skill_id in skill_ids)
        cache_key = self._build_cache_key(user_id, paper_hash, normalized_skill_ids)
        now = datetime.now().isoformat()
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO reviewer_analysis_cache
            (cache_key, user_id, paper_hash, skill_ids_json, selected_skills_json, review_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                selected_skills_json = excluded.selected_skills_json,
                review_json = excluded.review_json,
                updated_at = excluded.updated_at
            """,
            (
                cache_key,
                user_id,
                paper_hash,
                json.dumps(normalized_skill_ids, ensure_ascii=False),
                json.dumps(selected_skills, ensure_ascii=False),
                json.dumps(review, ensure_ascii=False),
                now,
                now,
            ),
        )
        conn.commit()
        conn.close()
