from __future__ import annotations
import re
from collections import Counter

from .base import FormalityRule
from ..models import PatentApplication, RequestForm
from ..pdf_extractor import parse_drawing_labels


class DrawingNumberingOrderRule(FormalityRule):
    rule_id = "DRAW-01"
    title = "说明书附图未按顺序连续编号"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "drawings")
        labels = [img.label.strip() for img in patent.images if img.label.strip()]
        if len(labels) <= 1:
            return self.passed("附图数量≤1，无需检查编号顺序")
        numbers = []
        for label in labels:
            nums = re.findall(r'\d+', label)
            if nums:
                numbers.append(int(nums[0]))
        if not numbers:
            return self.passed("无法解析附图编号")
        issues = []
        if numbers[0] != 1:
            issues.append(f"第一幅附图编号为{numbers[0]}，应为1")
        for i in range(len(numbers) - 1):
            if numbers[i + 1] <= numbers[i]:
                issues.append(f"图{numbers[i]}之后为图{numbers[i+1]}，编号未递增")
        duplicates = [k for k, v in Counter(numbers).items() if v > 1]
        if duplicates:
            issues.append(f"存在重复编号：{', '.join(str(d) for d in duplicates)}")
        first_label = labels[0] if labels else ""
        if issues:
            return self.failed(
                detail="；".join(issues[:5]),
                suggestion="调整附图编号，确保从图1开始连续递增且无重复",
                location="说明书附图",
                page=_page,
                matched_text=first_label,
            )
        return self.passed("附图编号顺序正确")


class DrawingForeignTextRule(FormalityRule):
    rule_id = "DRAW-02"
    title = "说明书附图包含外文"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        desc = patent.get("description") or ""
        drawing_notes = desc[desc.find("【附图说明】"):] if "【附图说明】" in desc else ""
        drawing_notes += desc[desc.find("附图说明"):] if "附图说明" in desc else ""

        for img in patent.images:
            label = img.label
            if label:
                pass
        if drawing_notes:
            pass

        return self.passed("外文检测需要OCR能力，当前版本跳过（请人工检查）")


class DrawingClarityRule(FormalityRule):
    rule_id = "DRAW-03"
    title = "说明书附图不清晰"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "drawings")
        if not patent.images:
            return self.passed("无附图")
        import cv2
        import numpy as np
        from PIL import Image
        import io

        unclear = []
        for img in patent.images:
            try:
                pil_img = Image.open(io.BytesIO(img.data))
                if pil_img.mode != "RGB":
                    pil_img = pil_img.convert("RGB")
                open_cv = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2GRAY)
                lap = cv2.Laplacian(open_cv, cv2.CV_64F).var()
                if lap < 50:
                    unclear.append(f"{img.label}（清晰度指标={lap:.1f}，阈值50）")
            except Exception:
                unclear.append(f"{img.label}（无法分析）")
        first_unclear_label = unclear[0].split("（")[0] if unclear else ""
        if unclear:
            return self.failed(
                detail="不清晰的附图：" + "；".join(unclear[:5]),
                suggestion="替换为高分辨率清晰图片",
                location="说明书附图",
                page=_page,
                matched_text=first_unclear_label,
            )
        return self.passed("附图清晰度合格")


class DrawingContainsQRCodeRule(FormalityRule):
    rule_id = "DRAW-04"
    title = "说明书附图包含二维码图片"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        return self.passed("二维码检测需要pyzbar库，当前版本跳过（请人工检查）")


class DrawingContainsFaceRule(FormalityRule):
    rule_id = "DRAW-05"
    title = "说明书附图包含清晰人脸"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        return self.passed("人脸检测需要face_recognition库，当前版本跳过（请人工检查）")


DRAWINGS_RULES = [
    DrawingNumberingOrderRule(),
    DrawingForeignTextRule(),
    DrawingClarityRule(),
    DrawingContainsQRCodeRule(),
    DrawingContainsFaceRule(),
]
