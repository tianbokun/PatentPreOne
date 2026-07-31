from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Optional

DB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data")
DB_PATH = os.path.join(DB_DIR, "cases.db")

ALL_ISSUE_TYPES = [
    # 著录项目 (9)
    "发明人姓名填写不规范（含外文）",
    "发明人姓名重复",
    "未填写第一发明人身份证件号码",
    "联系人不是本单位的工作人员（有代理机构时不应填写联系人）",
    "申请人地址不详细",
    "申请人邮编与地址不对应",
    "申请人统一社会信用代码格式异常",
    "发明人身份证件号码格式异常",
    "误勾选不丧失新颖性宽限期声明项",
    # 说明书 (11)
    "发明名称与请求书中不一致",
    "缺少附图说明",
    "提及附图但缺少附图",
    "提及表格但缺少表格",
    "小标题【发明内容】重复",
    "包含\"见附件\"等不规范用语",
    "说明书结尾缺少句号",
    "说明书中含有插图",
    "附图说明与附图明显不对应",
    "含有错别字",
    "发明名称未包含权利要求书保护的客体",
    # 权利要求书 (4)
    "权项编号明显有误",
    "一项权利要求中包含多项权利要求内容",
    "权利要求书中包含外文",
    "权利要求书中包含乱码",
    # 说明书附图 (5)
    "说明书附图未按顺序连续编号",
    "说明书附图包含外文",
    "说明书附图不清晰",
    "说明书附图包含二维码图片",
    "说明书附图包含清晰人脸",
    # 其他/意识形态 (9)
    "申请文件中含有非技术用语",
    "申请文件中包含外文",
    "申请文件中包含乱码",
    "违反专利法第五条（涉及违法/妨害公共秩序内容）",
    "申请文件中公式、表格、附图等显示不完整或重叠",
    "摘要附图不是说明书附图中的一幅",
    "摘要附图是现有技术",
    "地图绘制不规范",
    "表述不规范（意识形态相关）",
    # 文本校对-规则 (8)
    "疑似括号不匹配",
    "疑似多余的关闭括号",
    "疑似未关闭的括号",
    "疑似段落截断",
    "疑似段落起始异常",
    "疑似末句不完整",
    "疑似截断",
    "疑似错字",
    # 文本校对-AI (2)
    "疑似错字 (统计)",
    "疑似错字 (深度)",
]

ISSUE_TYPE_GROUPS = [
    ("著录项目", ALL_ISSUE_TYPES[0:9]),
    ("说明书", ALL_ISSUE_TYPES[9:20]),
    ("权利要求书", ALL_ISSUE_TYPES[20:24]),
    ("说明书附图", ALL_ISSUE_TYPES[24:29]),
    ("其他/意识形态", ALL_ISSUE_TYPES[29:38]),
    ("文本校对-规则", ALL_ISSUE_TYPES[38:46]),
    ("文本校对-AI", ALL_ISSUE_TYPES[46:48]),
]

ISSUE_TYPE_PREFIXED = [
    f"[{group}] {t}" for group, types in ISSUE_TYPE_GROUPS for t in types
]


class AnnotationRepo:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        d = os.path.dirname(db_path)
        if d:
            os.makedirs(d, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS annotations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_id TEXT NOT NULL,
                    patent_title TEXT,
                    action TEXT NOT NULL,
                    section TEXT,
                    page INTEGER,
                    original TEXT,
                    suggested TEXT,
                    issue_type TEXT NOT NULL,
                    layer TEXT,
                    confidence REAL,
                    note TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_ann_case ON annotations(case_id)
            """)

    def save_annotation(self, case_id: str, patent_title: str, action: str,
                        section: str, page: int, original: str,
                        suggested: str, issue_type: str, layer: str,
                        confidence: float, note: str) -> int:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO annotations (case_id, patent_title, action, section, page, "
                "original, suggested, issue_type, layer, confidence, note) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (case_id, patent_title, action, section, page,
                 original, suggested, issue_type, layer, confidence, note),
            )
            return cur.lastrowid

    def save_annotations_batch(self, case_id: str, patent_title: str,
                               annotations: list[dict]) -> int:
        with sqlite3.connect(self.db_path) as conn:
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            rows = []
            for a in annotations:
                rows.append((
                    case_id, patent_title, a.get("action", "fp"),
                    a.get("section", ""), a.get("page"),
                    a.get("original", ""), a.get("suggested", ""),
                    a.get("issue_type", ""), a.get("layer", ""),
                    a.get("confidence"), a.get("note", ""), now,
                ))
            conn.executemany(
                "INSERT INTO annotations (case_id, patent_title, action, section, page, "
                "original, suggested, issue_type, layer, confidence, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            return len(rows)

    def get_annotations(self, case_id: Optional[str] = None,
                        issue_type: Optional[str] = None) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            parts = ["SELECT * FROM annotations WHERE 1=1"]
            params = []
            if case_id:
                parts.append("AND case_id = ?")
                params.append(case_id)
            if issue_type:
                parts.append("AND issue_type = ?")
                params.append(issue_type)
            parts.append("ORDER BY created_at DESC")
            rows = conn.execute(" ".join(parts), params).fetchall()
            return [dict(r) for r in rows]

    def delete_annotation(self, ann_id: int) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM annotations WHERE id = ?", (ann_id,))
            return conn.total_changes > 0

    def delete_case_annotations(self, case_id: str) -> int:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM annotations WHERE case_id = ?", (case_id,))
            return conn.total_changes

    def get_stats(self) -> dict:
        with sqlite3.connect(self.db_path) as conn:
            cases = conn.execute(
                "SELECT COUNT(DISTINCT case_id) FROM annotations"
            ).fetchone()[0]
            total = conn.execute(
                "SELECT COUNT(*) FROM annotations"
            ).fetchone()[0]
            fp = conn.execute(
                "SELECT COUNT(*) FROM annotations WHERE action='fp'"
            ).fetchone()[0]
            fn = conn.execute(
                "SELECT COUNT(*) FROM annotations WHERE action='fn'"
            ).fetchone()[0]
            return {"cases": cases, "total": total, "fp": fp, "fn": fn}

    def export_json(self, case_id: Optional[str] = None) -> str:
        annotations = self.get_annotations(case_id)
        return json.dumps(annotations, ensure_ascii=False, indent=2)
