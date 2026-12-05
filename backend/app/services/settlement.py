"""验收结算领域服务：按验收批次签发核对清册、同步费用台账、办结核销并出具回执。

业务约定：
- 费用台账中「关联方案」记录验收批次号；「费用类别」含「冲销」的为冲销申请，
  其余（结算清册同步单除外）为付款记录；只有「已确认」的台账纳入清册，
  未确认的付款与尚未最终确认的冲销都不计入可核销金额。
- 清册明细与总金额在签发时一次算定并冻结，同一份清册始终采用同一笔冲销事实。
- 同一请求（批次号 + 请求号，请求号缺省时取结算员）重复签发，返回同一份凭据；
  已用来核销的清册可按原批号重新取得同一份凭据。
- 办结时按明细来源核销，同一笔费用只允许受理一次，并出具核销回执。
"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from app.store import store


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _amount(raw: Any) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def _fmt(value: Any) -> str:
    number = round(float(value), 2)
    if number == int(number):
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".")


class SettlementService:
    MODULE = "settlement"
    BUDGET = "budget"
    SYNC_CATEGORY = "结算清册"
    WRITEOFF_KEYWORD = "冲销"
    CONFIRMED = "已确认"
    ISSUED = "已受理"
    SETTLED = "已办结"

    # ---------- 查询：按原批号重新取得 ----------

    def list_vouchers(self, batch: str) -> list[dict[str, Any]]:
        batch = str(batch or "").strip()
        return [row for row in store.rows(self.MODULE) if row.get("验收批次") == batch]

    # ---------- 签发核对清册 ----------

    def issue(
        self, batch: str, clerk: str, request_no: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        batch = str(batch or "").strip()
        clerk = str(clerk or "").strip()
        if not batch:
            return None, "缺少验收批次，无法签发核对清册"
        if not clerk:
            return None, "缺少结算员，无法签发核对清册"
        key = str(request_no or "").strip() or clerk
        with store.edit(self.MODULE):
            vouchers = store.rows(self.MODULE)
            for row in vouchers:
                if row.get("验收批次") == batch and row.get("请求号") == key:
                    return row, f"核对清册 {row['凭据编号']} 已受理，按原请求领取同一份核销凭据"
            details, total = self._facts(batch)
            seq = sum(1 for row in vouchers if row.get("验收批次") == batch) + 1
            voucher = {
                "id": max((int(row.get("id", 0)) for row in vouchers), default=0) + 1,
                "凭据编号": f"QZ-{batch}-{seq:04d}",
                "验收批次": batch,
                "结算员": clerk,
                "请求号": key,
                "明细": details,
                "总金额": total,
                "状态": self.ISSUED,
                "签发时间": _now(),
                "办结时间": None,
                "核销回执": None,
                "台账单id": None,
            }
            voucher["台账单id"] = self._sync_ledger(batch, clerk, voucher)
            vouchers.append(voucher)
            return voucher, f"核对清册 {voucher['凭据编号']} 已签发，金额核对结果已同步费用台账"

    # ---------- 办结核销 ----------

    def settle(
        self, batch: str, voucher_no: str, clerk: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        batch = str(batch or "").strip()
        voucher_no = str(voucher_no or "").strip()
        with store.edit(self.MODULE):
            vouchers = store.rows(self.MODULE)
            voucher = next(
                (row for row in vouchers
                 if row.get("验收批次") == batch and row.get("凭据编号") == voucher_no),
                None,
            )
            if voucher is None:
                return None, f"验收批 {batch} 不存在核对清册 {voucher_no}"
            if voucher.get("状态") == self.SETTLED:
                return None, f"核对清册 {voucher_no} 已办结，同一费用不能重复核销"
            consumed = {
                line.get("来源id")
                for row in vouchers if row.get("状态") == self.SETTLED
                for line in row.get("明细", [])
            }
            mine = {line.get("来源id") for line in voucher.get("明细", [])}
            if mine & consumed:
                return None, "同一费用只能核销一次：本清册所含费用已由其他凭据受理"
            writeoff_total = round(
                sum(-line["金额"] for line in voucher["明细"] if line["类型"] == "冲销"), 2
            )
            receipt = {
                "回执编号": f"HX-{batch}-{voucher['凭据编号'].rsplit('-', 1)[-1]}",
                "凭据编号": voucher["凭据编号"],
                "验收批次": batch,
                "核销金额": voucher["总金额"],
                "冲销金额": writeoff_total,
                "明细": [dict(line) for line in voucher["明细"]],
                "结算员": str(clerk or "").strip() or voucher["结算员"],
                "办结时间": _now(),
            }
            voucher["状态"] = self.SETTLED
            voucher["办结时间"] = receipt["办结时间"]
            voucher["核销回执"] = receipt
            self._confirm_ledger(voucher)
            return voucher, f"核对清册 {voucher_no} 已办结，核销回执 {receipt['回执编号']}"

    # ---------- 导出凭据包 ----------

    def export_csv(self, batch: str, voucher_no: str | None = None) -> tuple[str | None, str]:
        vouchers = self.list_vouchers(batch)
        if voucher_no:
            voucher_no = str(voucher_no).strip()
            vouchers = [row for row in vouchers if row.get("凭据编号") == voucher_no]
        if not vouchers:
            return None, f"验收批 {batch} 尚未签发核对清册"
        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output, lineterminator="\n")
        for index, voucher in enumerate(vouchers):
            if index:
                writer.writerow([])
            writer.writerow(["核对清册（验收结算凭据包）"])
            writer.writerow(["凭据编号", voucher["凭据编号"]])
            writer.writerow(["验收批次", voucher["验收批次"]])
            writer.writerow(["结算员", voucher["结算员"]])
            writer.writerow(["请求号", voucher["请求号"]])
            writer.writerow(["状态", voucher["状态"]])
            writer.writerow(["签发时间", voucher["签发时间"]])
            if voucher.get("办结时间"):
                writer.writerow(["办结时间", voucher["办结时间"]])
            writer.writerow(["总金额", _fmt(voucher["总金额"])])
            writer.writerow(["明细"])
            writer.writerow(["类型", "单号", "金额"])
            for line in voucher["明细"]:
                writer.writerow([line["类型"], line["单号"], _fmt(line["金额"])])
            receipt = voucher.get("核销回执")
            writer.writerow(["核销回执"])
            if receipt:
                writer.writerow(["回执编号", receipt["回执编号"]])
                writer.writerow(["核销金额", _fmt(receipt["核销金额"])])
                writer.writerow(["冲销金额", _fmt(receipt["冲销金额"])])
                writer.writerow(["办结时间", receipt["办结时间"]])
            else:
                writer.writerow(["暂无（清册未办结）"])
        return output.getvalue(), "ok"

    # ---------- 内部：事实计算与台账同步 ----------

    def _facts(self, batch: str) -> tuple[list[dict[str, Any]], float]:
        """汇总本批已确认付款与已确认冲销；明细和总金额来自同一笔冲销事实。"""
        details: list[dict[str, Any]] = []
        total = 0.0
        for row in store.rows(self.BUDGET):
            if str(row.get("关联方案", "")).strip() != batch:
                continue
            if row.get("status") != self.CONFIRMED:
                continue
            category = str(row.get("费用类别", ""))
            if category == self.SYNC_CATEGORY:
                continue
            amount = _amount(row.get("发生金额"))
            if self.WRITEOFF_KEYWORD in category:
                kind, value = "冲销", -abs(amount)
            else:
                kind, value = "付款", amount
            details.append({
                "类型": kind,
                "单号": str(row.get("台账编号", "")),
                "金额": round(value, 2),
                "来源id": row.get("id"),
            })
            total += value
        return details, round(total, 2)

    def _sync_ledger(self, batch: str, clerk: str, voucher: dict[str, Any]) -> int:
        """签发结果同步到费用台账，生成一张待确认的结算清册单。"""
        rows = store.rows(self.BUDGET)
        entry = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "台账编号": f"JS-{batch}-{voucher['凭据编号'].rsplit('-', 1)[-1]}",
            "费用类别": self.SYNC_CATEGORY,
            "发生金额": voucher["总金额"],
            "关联方案": batch,
            "负责人": clerk,
            "附注": f"验收批 {batch} 核对清册 {voucher['凭据编号']} 签发同步",
            "status": "待确认",
            "pending": True,
            "abnormal": False,
        }
        rows.append(entry)
        store.write(self.BUDGET, rows)
        return int(entry["id"])

    def _confirm_ledger(self, voucher: dict[str, Any]) -> None:
        """办结后把签发同步的台账单确认掉，结算员从清册继续完成台账确认。"""
        ledger_id = voucher.get("台账单id")
        if ledger_id is None:
            return
        rows = store.rows(self.BUDGET)
        entry = next((row for row in rows if row.get("id") == ledger_id), None)
        if entry is None:
            return
        entry["status"] = self.CONFIRMED
        entry["pending"] = False
        store.write(self.BUDGET, rows)


settlement_service = SettlementService()
