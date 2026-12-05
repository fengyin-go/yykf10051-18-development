# 验收结算-核对清册业务测试：签发、幂等领取、冲销冲突、办结回执与重新取得。
import pytest

import app.services.settlement as settlement_module
from app.services.settlement import SettlementService
from app.store import Store

BATCH = "Y900"


@pytest.fixture()
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKBENCH_DB", str(tmp_path / "settlement.sqlite3"))
    fresh = Store()
    monkeypatch.setattr(settlement_module, "store", fresh)
    _seed_ledger(fresh)
    return SettlementService()


def _row(row_id, no, category, amount, status):
    return {
        "id": row_id,
        "台账编号": no,
        "费用类别": category,
        "发生金额": amount,
        "关联方案": BATCH,
        "负责人": "账房",
        "附注": "",
        "status": status,
        "pending": status != "已确认",
        "abnormal": False,
    }


def _seed_ledger(fresh):
    """Y900 批：760 元原付款已确认、90 元付款未确认、160 元冲销待最终确认。"""
    with fresh.edit("budget"):
        ledger = fresh.rows("budget")
        ledger.extend([
            _row(101, "FK-0001", "付款", 760, "已确认"),
            _row(102, "FK-0002", "付款", 90, "草稿"),
            _row(103, "CX-0001", "冲销", 160, "待确认"),
        ])


def _confirm_writeoff(row_id=103):
    with settlement_module.store.edit("budget"):
        ledger = settlement_module.store.rows("budget")
        for row in ledger:
            if row["id"] == row_id:
                row["status"] = "已确认"
                row["pending"] = False


class TestIssue:
    def test_total_and_details_exclude_unconfirmed(self, svc):
        """只有 760 原付款与 90 未确认时，清册总额和明细给出同一笔 760。"""
        voucher, message = svc.issue(BATCH, "结算员甲", "REQ-1")
        assert voucher is not None, message
        assert voucher["状态"] == "已受理"
        assert voucher["总金额"] == 760
        assert [line["金额"] for line in voucher["明细"]] == [760]
        assert sum(line["金额"] for line in voucher["明细"]) == voucher["总金额"]

    def test_issue_syncs_ledger_with_confirmable_entries(self, svc):
        """签发结果同步费用台账：当前能确认的是已受理的 760 单及待处理冲销。"""
        voucher, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        ledger = settlement_module.store.rows("budget")
        sync = [row for row in ledger if row["费用类别"] == "结算清册"]
        assert len(sync) == 1
        assert sync[0]["发生金额"] == 760
        assert sync[0]["status"] == "待确认"
        assert sync[0]["关联方案"] == BATCH
        confirmable = {
            row["台账编号"] for row in ledger
            if row["关联方案"] == BATCH and row["status"] == "待确认"
        }
        assert confirmable == {sync[0]["台账编号"], "CX-0001"}

    def test_same_request_receives_voucher_only_once(self, svc):
        """清册已受理、冲销仍待确认的窗口，按原请求只能领取一次核销凭据。"""
        first, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        again, message = svc.issue(BATCH, "结算员甲", "REQ-1")
        assert again["凭据编号"] == first["凭据编号"]
        assert "同一份" in message
        assert len(svc.list_vouchers(BATCH)) == 1

    def test_new_clerk_after_writeoff_confirmed_gets_600(self, svc):
        """冲销完成后给未领过的结算员出单，清册给 600 的有效金额与明细。"""
        first, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        assert first["总金额"] == 760
        _confirm_writeoff()
        second, _ = svc.issue(BATCH, "结算员乙", "REQ-2")
        assert second["凭据编号"] != first["凭据编号"]
        assert second["总金额"] == 600
        amounts = {line["类型"]: line["金额"] for line in second["明细"]}
        assert amounts == {"付款": 760, "冲销": -160}
        assert sum(line["金额"] for line in second["明细"]) == second["总金额"]
        # 先签发的 760 清册保持原冲销事实，明细与总额一致
        kept = svc.list_vouchers(BATCH)[0]
        assert kept["总金额"] == 760
        assert sum(line["金额"] for line in kept["明细"]) == 760

    def test_writeoff_completed_before_issue_gives_600(self, svc):
        """冲销先完成再签发：台账当前能确认的是 600 单。"""
        _confirm_writeoff()
        voucher, _ = svc.issue(BATCH, "结算员甲", "REQ-9")
        assert voucher["总金额"] == 600
        ledger = settlement_module.store.rows("budget")
        sync = [row for row in ledger if row["费用类别"] == "结算清册"]
        assert len(sync) == 1 and sync[0]["发生金额"] == 600


class TestSettle:
    def test_two_vouchers_cannot_both_write_off_same_expense(self, svc):
        """两份凭据不能同时对 160 元产生有效核销：先办结者受理，后者被拒。"""
        v760, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        _confirm_writeoff()
        v600, _ = svc.issue(BATCH, "结算员乙", "REQ-2")
        settled, message = svc.settle(BATCH, v600["凭据编号"])
        assert settled is not None, message
        receipt = settled["核销回执"]
        assert receipt["核销金额"] == 600
        assert receipt["冲销金额"] == 160
        rejected, message = svc.settle(BATCH, v760["凭据编号"])
        assert rejected is None
        assert "一次" in message

    def test_reverse_order_also_blocked(self, svc):
        """先办结 760 清册后，含 160 冲销事实的 600 清册同样不能重复受理。"""
        v760, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        _confirm_writeoff()
        v600, _ = svc.issue(BATCH, "结算员乙", "REQ-2")
        settled, _ = svc.settle(BATCH, v760["凭据编号"])
        assert settled is not None
        rejected, message = svc.settle(BATCH, v600["凭据编号"])
        assert rejected is None
        assert "一次" in message

    def test_settle_confirms_synced_ledger_entry(self, svc):
        """办结后同步台账单转为已确认，结算员从清册继续完成台账确认。"""
        voucher, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        settled, _ = svc.settle(BATCH, voucher["凭据编号"])
        ledger = settlement_module.store.rows("budget")
        sync = next(row for row in ledger if row["费用类别"] == "结算清册")
        assert sync["status"] == "已确认"
        assert settled["状态"] == "已办结"

    def test_settle_twice_rejected(self, svc):
        voucher, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        assert svc.settle(BATCH, voucher["凭据编号"])[0] is not None
        again, message = svc.settle(BATCH, voucher["凭据编号"])
        assert again is None
        assert "重复" in message


class TestReobtain:
    def test_reobtain_same_voucher_by_batch_after_settle(self, svc):
        """办结后按原批号重新取得同一份凭据，金额、明细与回执对应。"""
        voucher, _ = svc.issue(BATCH, "结算员甲", "REQ-1")
        svc.settle(BATCH, voucher["凭据编号"])
        items = svc.list_vouchers(BATCH)
        assert len(items) == 1
        kept = items[0]
        assert kept["凭据编号"] == voucher["凭据编号"]
        assert kept["状态"] == "已办结"
        assert kept["核销回执"]["核销金额"] == kept["总金额"] == 760
        assert kept["核销回执"]["明细"] == kept["明细"]

    def test_export_after_settle_matches_receipt(self, svc):
        """结算完成后重新下载当次采用清册，金额、明细和历史核销回执准确对应。"""
        svc.issue(BATCH, "结算员甲", "REQ-1")
        _confirm_writeoff()
        voucher, _ = svc.issue(BATCH, "结算员乙", "REQ-2")
        settled, _ = svc.settle(BATCH, voucher["凭据编号"])
        receipt = settled["核销回执"]
        text, message = svc.export_csv(BATCH, voucher["凭据编号"])
        assert text is not None, message
        assert voucher["凭据编号"] in text
        assert receipt["回执编号"] in text
        assert "600" in text and "760" in text and "-160" in text
        again, _ = svc.export_csv(BATCH, voucher["凭据编号"])
        assert again == text

    def test_export_unknown_batch_404(self, svc):
        text, message = svc.export_csv("NOPE")
        assert text is None
        assert "尚未签发" in message


class TestRouterFlow:
    def test_http_layer_flow(self, svc):
        """路由层：签发 → 原请求领取 → 办结 → 重新取得。"""
        from app.routers.settlement import (
            IssuePayload,
            SettlePayload,
            issue_voucher,
            list_vouchers,
            settle_voucher,
        )

        issued = issue_voucher(IssuePayload(批次号=BATCH, 结算员="结算员甲", 请求号="REQ-1"))
        assert issued["ok"] and issued["voucher"]["总金额"] == 760
        same = issue_voucher(IssuePayload(批次号=BATCH, 结算员="结算员甲", 请求号="REQ-1"))
        assert same["voucher"]["凭据编号"] == issued["voucher"]["凭据编号"]
        settled = settle_voucher(BATCH, SettlePayload(凭据编号=issued["voucher"]["凭据编号"]))
        assert settled["ok"] and settled["voucher"]["状态"] == "已办结"
        fetched = list_vouchers(BATCH)
        assert fetched["total"] == 1
        assert fetched["items"][0]["核销回执"]["回执编号"] == settled["voucher"]["核销回执"]["回执编号"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
