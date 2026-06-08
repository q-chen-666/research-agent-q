#!/usr/bin/env python3
"""
Reviewer Skill 管理器
支持内置 skill、用户自定义 skill、优先级、启用/禁用与自动选择。
"""

import json
import os
import secrets
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional


BUILTIN_REVIEWER_SKILLS = [
    {
        "id": "builtin_novelty_contribution",
        "name": "创新性与贡献",
        "category": "core",
        "description": "评估论文是否提出了有意义的新问题、新方法或新证据。",
        "instructions": "从 reviewer 视角判断这篇论文的核心贡献是否清晰、是否具有新颖性、与已有工作的差异是否足够明确。输出包括：评价、主要依据、风险提示。",
        "priority": 10,
        "is_builtin": True,
    },
    {
        "id": "builtin_methodology_rigor",
        "name": "方法严谨性",
        "category": "methodology",
        "description": "评估研究设计、实验设置和方法描述是否足够严谨。",
        "instructions": "评估研究问题和方法是否匹配，实验设计是否足以支撑结论，是否存在明显的方法缺口、控制不足或偏差风险。输出包括：评价、主要依据、建议补充。",
        "priority": 20,
        "is_builtin": True,
    },
    {
        "id": "builtin_evidence_support",
        "name": "证据支撑度",
        "category": "evidence",
        "description": "检查结果与结论是否一致，是否存在过度宣称。",
        "instructions": "检查摘要和已有分析中呈现的结果，判断结论是否被证据支持，是否存在 overclaim、证据不足或推断跨度过大的问题。输出包括：评价、主要依据、风险提示。",
        "priority": 30,
        "is_builtin": True,
    },
    {
        "id": "builtin_reproducibility_reporting",
        "name": "可复现性与报告完整性",
        "category": "reporting",
        "description": "关注方法细节、可复现性和报告完整性。",
        "instructions": "从 reviewer 角度检查摘要层面能否看出可复现性风险，包括方法细节是否足够、关键实验条件是否可能缺失、结果报告是否完整。输出包括：评价、主要依据、建议补充。",
        "priority": 40,
        "is_builtin": True,
    },
    {
        "id": "builtin_reviewer_summary",
        "name": "综合审稿建议",
        "category": "summary",
        "description": "汇总优点、主要问题和总体建议。",
        "instructions": "综合前面的 reviewer 观察，输出：亮点、主要问题、次要问题、总体建议（值得关注 / 证据不足 / 需要补充验证 / 不建议基于当前信息强结论）。",
        "priority": 50,
        "is_builtin": True,
    },
]


class ReviewerSkillManager:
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
            CREATE TABLE IF NOT EXISTS reviewer_skills (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT,
                instructions TEXT NOT NULL,
                priority INTEGER,
                is_enabled INTEGER DEFAULT 1,
                is_builtin INTEGER DEFAULT 0,
                created_at TEXT,
                updated_at TEXT
            )
            """
        )
        conn.commit()
        conn.close()
        self._seed_builtin_skills()

    def _seed_builtin_skills(self):
        conn = self._connect()
        cur = conn.cursor()
        now = datetime.now().isoformat()
        for skill in BUILTIN_REVIEWER_SKILLS:
            cur.execute(
                """
                INSERT OR IGNORE INTO reviewer_skills
                (id, user_id, name, category, description, instructions, priority, is_enabled, is_builtin, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?)
                """,
                (
                    skill["id"],
                    "system",
                    skill["name"],
                    skill["category"],
                    skill["description"],
                    skill["instructions"],
                    skill["priority"],
                    now,
                    now,
                ),
            )
        conn.commit()
        conn.close()

    def _row_to_dict(self, row) -> Dict:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "name": row["name"],
            "category": row["category"],
            "description": row["description"] or "",
            "instructions": row["instructions"],
            "priority": row["priority"],
            "is_enabled": bool(row["is_enabled"]),
            "is_builtin": bool(row["is_builtin"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_skills(self, user_id: str) -> List[Dict]:
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM reviewer_skills
            WHERE user_id IN ('system', ?)
            ORDER BY is_builtin DESC, 
                     CASE WHEN priority IS NULL THEN 9999 ELSE priority END ASC,
                     created_at ASC
            """,
            (user_id,),
        )
        rows = [self._row_to_dict(row) for row in cur.fetchall()]
        conn.close()
        return rows

    def create_skill(self, user_id: str, payload: Dict) -> Dict:
        now = datetime.now().isoformat()
        skill_id = f"skill_{int(datetime.now().timestamp())}_{secrets.token_hex(4)}"
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO reviewer_skills
            (id, user_id, name, category, description, instructions, priority, is_enabled, is_builtin, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                skill_id,
                user_id,
                payload["name"],
                payload.get("category", "custom"),
                payload.get("description", ""),
                payload["instructions"],
                payload.get("priority"),
                1 if payload.get("is_enabled", True) else 0,
                now,
                now,
            ),
        )
        conn.commit()
        conn.close()
        return self.get_skill(user_id, skill_id)

    def get_skill(self, user_id: str, skill_id: str) -> Optional[Dict]:
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM reviewer_skills
            WHERE id = ? AND user_id IN ('system', ?)
            """,
            (skill_id, user_id),
        )
        row = cur.fetchone()
        conn.close()
        return self._row_to_dict(row) if row else None

    def update_skill(self, user_id: str, skill_id: str, payload: Dict) -> Optional[Dict]:
        skill = self.get_skill(user_id, skill_id)
        if not skill:
            return None

        # 内置 skill 允许改优先级/启用状态，不允许改核心文本
        fields = []
        params = []
        allowed = ["priority", "is_enabled"] if skill["is_builtin"] else [
            "name",
            "category",
            "description",
            "instructions",
            "priority",
            "is_enabled",
        ]
        for key in allowed:
            if key in payload:
                fields.append(f"{key} = ?")
                value = payload[key]
                if key == "is_enabled":
                    value = 1 if value else 0
                params.append(value)

        if not fields:
            return skill

        params.extend([datetime.now().isoformat(), skill_id, user_id if not skill["is_builtin"] else "system"])
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            f"""
            UPDATE reviewer_skills
            SET {", ".join(fields)}, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            params,
        )
        conn.commit()
        conn.close()
        return self.get_skill(user_id, skill_id)

    def delete_skill(self, user_id: str, skill_id: str) -> bool:
        skill = self.get_skill(user_id, skill_id)
        if not skill or skill["is_builtin"]:
            return False
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM reviewer_skills WHERE id = ? AND user_id = ?",
            (skill_id, user_id),
        )
        deleted = cur.rowcount > 0
        conn.commit()
        conn.close()
        return deleted

    def choose_skills(
        self,
        user_id: str,
        paper: Dict,
        preferred_skill_ids: Optional[List[str]] = None,
    ) -> List[Dict]:
        skills = [s for s in self.list_skills(user_id) if s["is_enabled"]]
        if preferred_skill_ids:
            chosen = [s for s in skills if s["id"] in preferred_skill_ids]
            if chosen:
                return sorted(chosen, key=lambda x: (x["priority"] is None, x["priority"] or 9999))

        explicit_priority = [s for s in skills if s["priority"] is not None]
        if explicit_priority:
            return sorted(explicit_priority, key=lambda x: x["priority"])[:5]

        # 无优先级时使用启发式自动编排
        text = f"{paper.get('title', '')} {paper.get('abstract', '')}".lower()
        categories = {"core", "methodology", "evidence", "summary"}
        if any(k in text for k in ["benchmark", "evaluation", "trial", "experiment", "assay", "dataset"]):
            categories.add("reporting")

        chosen = [s for s in skills if s["category"] in categories]
        chosen = sorted(
            chosen,
            key=lambda x: (
                {"core": 1, "methodology": 2, "evidence": 3, "reporting": 4, "summary": 5}.get(x["category"], 99),
                x["name"],
            ),
        )
        return chosen[:5]

    def list_enabled_skills(self, user_id: str) -> List[Dict]:
        return [s for s in self.list_skills(user_id) if s["is_enabled"]]
