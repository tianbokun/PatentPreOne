from __future__ import annotations
import re

from .base import FormalityRule
from ..models import PatentApplication, RequestForm


class InventorNameForeignRule(FormalityRule):
    rule_id = "BIBLIO-01"
    title = "发明人姓名填写不规范（含外文）"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        foreign_names = []
        for inv in request.inventors:
            name = inv.get("name", "")
            if re.search(r'[a-zA-Z]', name):
                foreign_names.append(name)
        if foreign_names:
            return self.failed(
                detail=f"以下发明人姓名包含外文字符：{'；'.join(foreign_names)}",
                suggestion="发明人姓名应为中文，外文姓名须翻译为中文",
                location="发明专利请求书 - 发明人栏",
                page=_page,
                matched_text=foreign_names[0],
            )
        return self.passed("发明人姓名均为中文")


class InventorNameDuplicateRule(FormalityRule):
    rule_id = "BIBLIO-02"
    title = "发明人姓名重复"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        names = [inv.get("name", "") for inv in request.inventors if inv.get("name")]
        seen = {}
        dup_name = ""
        for i, name in enumerate(names):
            if name in seen:
                dup_name = name
                break
            seen[name] = i
        if dup_name:
            return self.failed(
                detail=f"发明人「{dup_name}」重复出现",
                suggestion="删除重复的发明人",
                location="发明专利请求书 - 发明人栏",
                page=_page,
                matched_text=dup_name,
            )
        return self.passed("发明人姓名无重复")


class FirstInventorIdMissingRule(FormalityRule):
    rule_id = "BIBLIO-03"
    title = "未填写第一发明人身份证件号码"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        if request.inventors:
            first = request.inventors[0]
            id_no = first.get("id_number", "")
            if not id_no or len(id_no.strip()) < 15:
                return self.failed(
                    detail=f"第一发明人「{first.get('name', '')}」未填写身份证件号码",
                    suggestion="补充第一发明人的身份证件号码",
                    location="发明专利请求书 - 第一发明人身份证件号码栏",
                    page=_page,
                    matched_text=first.get('name', ''),
                )
        return self.passed("第一发明人身份证件号码已填写")


class ContactWithAgentRule(FormalityRule):
    rule_id = "BIBLIO-04"
    title = "联系人不是本单位的工作人员（有代理机构时不应填写联系人）"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        if request.has_agent and request.contact_person:
            return self.failed(
                detail=f"该申请已委托代理机构「{request.agent_name}」，但仍填写了联系人「{request.contact_person}」",
                suggestion="已委托代理机构的，无须同时填写联系人，应删除联系人信息",
                location="发明专利请求书 - 联系人栏",
                page=_page,
                matched_text=request.contact_person,
            )
        return self.passed("联系人填写合规（未委托代理机构或无联系人）")


class AddressNotDetailedRule(FormalityRule):
    rule_id = "BIBLIO-05"
    title = "申请人地址不详细"
    severity = "error"

    ADDR_KEYWORDS = ["省", "市", "区", "县", "镇", "路", "街", "号", "大道", "大厦", "层", "室", "幢", "栋", "产业园", "工业园", "科技园"]

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        addr = request.applicant.address
        if not addr:
            return self.failed(
                detail="申请人地址为空",
                suggestion="填写详细的申请人地址",
                location="发明专利请求书 - 申请人地址栏",
                page=_page,
            )
        keyword_count = sum(1 for k in self.ADDR_KEYWORDS if k in addr)
        if len(addr) < 8 or keyword_count < 2:
            return self.failed(
                detail=f"申请人地址「{addr}」不够详细（长度{len(addr)}字，含{keyword_count}个地址关键词）",
                suggestion="地址应包含省、市、区（县）、街道（路）、门牌号等详细信息",
                location="发明专利请求书 - 申请人地址栏",
                page=_page,
                matched_text=addr,
            )
        return self.passed("申请人地址详细")


class ZipCodeMismatchRule(FormalityRule):
    rule_id = "BIBLIO-06"
    title = "申请人邮编与地址不对应"
    severity = "error"

    ZIP_MAP = {
        "10": "北京", "11": "北京", "200": "上海", "201": "上海",
        "30": "天津", "31": "天津", "40": "重庆", "41": "重庆",
        "51": "广东", "52": "广东", "710": "陕西",
        "100": "北京", "102": "北京",
        "210": "江苏", "211": "江苏", "212": "江苏", "213": "江苏",
        "214": "江苏", "215": "江苏", "216": "江苏", "220": "江苏",
        "221": "江苏", "222": "江苏", "223": "江苏", "224": "江苏",
        "225": "江苏", "226": "江苏",
        "310": "浙江", "311": "浙江", "312": "浙江", "313": "浙江",
        "314": "浙江", "315": "浙江", "316": "浙江", "317": "浙江",
        "320": "浙江", "321": "浙江", "322": "浙江", "323": "浙江",
        "324": "浙江",
        "350": "福建", "351": "福建", "361": "福建",
        "430": "湖北", "436": "湖北",
        "610": "四川", "611": "四川",
        "510": "广东", "511": "广东", "513": "广东",
    }

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        zip_code = request.applicant.zip_code
        addr = request.applicant.address
        if not zip_code or not addr:
            return self.passed("邮编或地址缺失，跳过检查")
        zip_str = re.sub(r'\D', '', zip_code)
        if len(zip_str) < 3:
            return self.passed(f"邮编「{zip_code}」格式异常，跳过")
        matched_province = None
        for prefix, province in sorted(self.ZIP_MAP.items(), key=lambda x: -len(x[0])):
            if zip_str.startswith(prefix):
                matched_province = province
                break
        if matched_province:
            if matched_province not in addr:
                return self.failed(
                    detail=f"邮编「{zip_code}」对应地区为「{matched_province}」，但申请人地址「{addr}」不包含该地区信息",
                    suggestion="检查邮编是否填写错误，确保邮编与地址所在省份一致",
                    location="发明专利请求书 - 申请人邮编栏",
                    page=_page,
                    matched_text=zip_code,
                )
        return self.passed("邮编与地址对应")


class CreditCodeFormatRule(FormalityRule):
    rule_id = "BIBLIO-07"
    title = "申请人统一社会信用代码格式异常"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        code = request.applicant.credit_code
        if not code:
            return self.passed("统一社会信用代码为空（个人申请人可能无需填写）")
        code_clean = re.sub(r'\s', '', code)
        if not re.match(r'^[0-9A-HJ-NPQRTUWXY]{18}$', code_clean):
            return self.failed(
                detail=f"统一社会信用代码「{code}」格式异常（应为18位数字或大写字母）",
                suggestion="核对统一社会信用代码是否正确",
                location="发明专利请求书 - 申请人统一社会信用代码栏",
                page=_page,
                matched_text=code,
            )
        return self.passed("统一社会信用代码格式正确")


class InventorIdFormatRule(FormalityRule):
    rule_id = "BIBLIO-08"
    title = "发明人身份证件号码格式异常"
    severity = "warning"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        issues = []
        for inv in request.inventors:
            name = inv.get("name", "")
            id_no = inv.get("id_number", "")
            if not id_no:
                continue
            clean = re.sub(r'\s', '', id_no)
            if not re.match(r'^\d{17}[\dXx]$', clean):
                issues.append(f"发明人「{name}」身份证号「{id_no}」格式异常")
        if issues:
            return self.failed(detail="；".join(issues), suggestion="核对发明人身份证件号码", location="发明专利请求书", page=_page, matched_text=issues[0].split("「")[1].split("」")[0] if "「" in issues[0] else "")
        return self.passed("发明人身份证件号码格式正确")


class NoveltyGracePeriodCheckRule(FormalityRule):
    rule_id = "BIBLIO-09"
    title = "误勾选不丧失新颖性宽限期声明项"
    severity = "error"

    def check(self, patent: PatentApplication, request: RequestForm) -> CheckResult:
        _page = self._sec_page(patent, "request_form")
        if request.novelty_grace_period:
            return self.failed(
                detail="请求书中勾选了「不丧失新颖性宽限期」声明，但多数情况属于误勾选",
                suggestion="确认是否确实需要声明不丧失新颖性宽限期；如无需声明，应取消勾选",
                location="发明专利请求书 - 不丧失新颖性宽限期声明栏",
                page=_page,
                matched_text="不丧失新颖性宽限期",
            )
        return self.passed("未勾选不丧失新颖性宽限期声明")


BIBLIOGRAPHIC_RULES = [
    InventorNameForeignRule(),
    InventorNameDuplicateRule(),
    FirstInventorIdMissingRule(),
    ContactWithAgentRule(),
    AddressNotDetailedRule(),
    ZipCodeMismatchRule(),
    CreditCodeFormatRule(),
    InventorIdFormatRule(),
    NoveltyGracePeriodCheckRule(),
]
