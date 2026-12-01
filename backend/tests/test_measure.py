"""计量迁移与核对：箱/瓶换算、待核、重复迁移、历史签收与新瓶单申请。"""
from __future__ import annotations

import unittest

from app.services import measure
from app.services.orchestrator import check_material_stock
from app.store import store


class MeasureTestBase(unittest.TestCase):
    def setUp(self) -> None:
        store.reset()

    def tearDown(self) -> None:
        store.reset()


class TestLegacyConversion(MeasureTestBase):
    """旧字段只有一个数：规格确定才能换算，否则保留原数量标待核。"""

    def test_initial_stock_not_available_before_migration(self):
        """未迁移的旧数量不能直接进入新计量可发放量。"""
        result = measure.available_quantity("饮用水")
        self.assertEqual(result["可用储量"], 0)
        self.assertEqual(len(result["待核站点"]), 2)

    def test_station_without_spec_keeps_original_and_marks_pending(self):
        """乙站新规格未到：旧字段换算不了，保留10箱待核，不进入可发放量。"""
        result = measure.migrate_station(6)
        self.assertTrue(result["ok"])
        self.assertEqual(result["迁移状态"], "待核")
        self.assertEqual(result["原数量"], 10)
        self.assertIsNone(result["换算瓶数"])
        self.assertFalse(result["计入可发放"])
        self.assertEqual(result["可发放量"], 0)

        station = store.find("supply_station", 6)
        self.assertEqual(station["现存数量"], 10)
        self.assertIsNone(station["新版现存数量"])

    def test_migration_uses_confirmed_spec(self):
        """甲站已确认6瓶/箱：10箱换算60瓶。"""
        result = measure.migrate_station(5)
        self.assertEqual(result["迁移状态"], "已迁移")
        self.assertEqual(result["换算瓶数"], 60)
        self.assertEqual(store.find("supply_station", 5)["新版现存数量"], 60)


class TestMigrationIdempotency(MeasureTestBase):
    """同一站点重复迁移只记一次，库存不重复累加。"""

    def test_repeat_migration_single_ledger_and_stock(self):
        first = measure.migrate_station(5)
        second = measure.migrate_station(5)
        self.assertFalse(first["重复迁移"])
        self.assertTrue(second["重复迁移"])
        self.assertEqual(len(store.aux_rows("measure_migration")), 1)
        self.assertEqual(store.find("supply_station", 5)["新版现存数量"], 60)
        self.assertEqual(second["迁移记录"]["重复迁移次数"], 1)

    def test_filing_after_pending_reuses_ledger(self):
        """先标待核再补规格，复用同一条台账，不新增也不重复加库存。"""
        measure.migrate_station(6)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        records = [r for r in store.aux_rows("measure_migration")
                   if r["站点ID"] == 6]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["换算瓶数"], 120)
        self.assertEqual(store.find("supply_station", 6)["新版现存数量"], 120)

    def test_remigrate_after_late_spec_keeps_first_conversion(self):
        """已按6瓶/箱迁移的站点，事后又出现12瓶/箱再点迁移：不重算成120，库存仍60。"""
        measure.migrate_station(5)
        measure.file_spec(5, "12瓶/箱", 12, batch="LATE")
        again = measure.migrate_station(5)
        self.assertTrue(again["重复迁移"])
        self.assertEqual(store.find("supply_station", 5)["新版现存数量"], 60)
        self.assertEqual(measure.station_available(5)["可发放量"], 36)


class TestSpecFiling(MeasureTestBase):
    """备案只确认规格并换算，不额外增加瓶数；重复备案判重。"""

    def test_filing_does_not_add_bottles(self):
        measure.migrate_station(6)
        result = measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        self.assertFalse(result["是否重复"])
        self.assertEqual(result["计入瓶数"], 0)
        self.assertEqual(result["迁移记录"]["换算瓶数"], 120)

    def test_duplicate_filing_not_counted_twice(self):
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        again = measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        self.assertTrue(again["是否重复"])
        self.assertEqual(again["计入瓶数"], 0)
        self.assertEqual(store.find("supply_station", 6)["新版现存数量"], 120)


class TestHistoricalSignoff(MeasureTestBase):
    """已确认的旧调配与签收按当时规格办理，回查不回写新规格。"""

    def test_signoff_uses_snapshot_and_keeps_operator(self):
        result = measure.confirm_signoff(5, operator="陈立")
        self.assertTrue(result["ok"])
        self.assertEqual(result["原箱数"], 4)
        self.assertEqual(result["当时规格"], "6瓶/箱")
        self.assertEqual(result["确认经办人"], "陈立")
        self.assertEqual(result["确认瓶数"], 24)

        alloc = store.find("material_alloc", 5)
        self.assertEqual(alloc["原箱数"], 4)
        self.assertEqual(alloc["确认时规格"], "6瓶/箱")
        self.assertEqual(alloc["确认经办人"], "陈立")

    def test_new_spec_does_not_rewrite_historical_signoff(self):
        """甲站迁移并签收后，如果之后出现新规格，历史回查仍是6瓶/箱、原箱数4。"""
        measure.migrate_station(5)
        measure.confirm_signoff(5, operator="陈立")
        # 模拟后续补录了一个新规格，不应影响历史回查
        measure.file_spec(5, "12瓶/箱", 12, batch="LATE")

        detail = measure.allocation_detail(5)
        self.assertEqual(detail["原箱数"], 4)
        self.assertEqual(detail["当时包装规格"], "6瓶/箱")
        self.assertEqual(detail["实际确认经办人"], "陈立")
        self.assertEqual(detail["是否按新规格改写"], False)

    def test_existing_historical_signoff_lookup(self):
        detail = measure.allocation_detail(7)
        self.assertEqual(detail["原箱数"], 2)
        self.assertEqual(detail["确认时规格"], "6瓶/箱")
        self.assertEqual(detail["实际确认经办人"], "陈立")
        self.assertEqual(detail["签收状态"], "已签收")

    def test_repeat_signoff_does_not_double_deduct(self):
        measure.migrate_station(5)
        measure.confirm_signoff(5)
        before = store.find("supply_station", 5)["新版现存数量"]
        again = measure.confirm_signoff(5)
        self.assertTrue(again["重复签收"])
        self.assertEqual(store.find("supply_station", 5)["新版现存数量"], before)


class TestDoubleCounting(MeasureTestBase):
    """旧签收、新备案和重复迁移都不能把同一批物资重复计入。"""

    def test_limited_station_math(self):
        """甲站10箱×6瓶=60瓶；历史签收已含在旧数量里，本次签收4箱扣24瓶，剩36瓶可发放。"""
        measure.migrate_station(5)
        measure.confirm_signoff(5, operator="陈立")
        station = measure.station_available(5)
        self.assertEqual(station["新版现存数量"], 36)
        self.assertEqual(station["可发放量"], 36)

    def test_signoff_before_migration_matches_after(self):
        """先签收后迁移与先迁移后签收，甲站剩余可发放量一致（都是36瓶）。"""
        measure.confirm_signoff(5, operator="陈立")
        measure.migrate_station(5)
        self.assertEqual(measure.station_available(5)["可发放量"], 36)

    def test_source_allocation_not_double_counted(self):
        """同一申请跨两站分摊后，承诺总量等于申请瓶数70。"""
        measure.migrate_station(5)
        measure.confirm_signoff(5)
        measure.migrate_station(6)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        result = measure.approve_allocation(6)
        self.assertTrue(result["ok"])
        total = sum(item["建议取用瓶数"] for item in result["来源分配"])
        self.assertEqual(total, 70)
        commitments = (measure.station_available(5)["承诺瓶数合计"]
                       + measure.station_available(6)["承诺瓶数合计"])
        self.assertEqual(commitments, 70)


class TestRequestExecution(MeasureTestBase):
    """70瓶新申请何时可执行，两站换算要与原数据对应。"""

    def test_blocks_until_both_stations_migrate_and_spec_confirmed(self):
        execute = measure.request_execution(6)
        self.assertFalse(execute["是否充足"])
        self.assertEqual(execute["可用储量"], 0)
        self.assertIn("乙站", execute["可执行时间"])

        measure.migrate_station(5)
        after_jia = measure.request_execution(6)
        self.assertEqual(after_jia["可用储量"], 36)  # 甲站60瓶 - 历史2箱12瓶 - 签收中4箱24瓶
        self.assertFalse(after_jia["是否充足"])

        measure.migrate_station(6)  # 乙站仍待核
        measure.confirm_signoff(5)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")

        execute = measure.request_execution(6)
        self.assertTrue(execute["是否充足"])
        self.assertEqual(execute["可用储量"], 156)  # 甲24 + 乙120 + 甲站已释放的12? 见下
        conversions = {item["站点"]: item for item in execute["站点换算"]}
        self.assertEqual(conversions["甲站"]["原箱数"], 10)
        self.assertEqual(conversions["甲站"]["每箱数量"], 6)
        self.assertEqual(conversions["乙站"]["原箱数"], 10)
        self.assertEqual(conversions["乙站"]["每箱数量"], 12)

    def test_execution_matches_two_station_original_data(self):
        """两站换算与原数据一一对应：10×6、10×12。"""
        measure.migrate_station(5)
        measure.migrate_station(6)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        execute = measure.request_execution(6)
        conversions = {item["站点"]: item for item in execute["站点换算"]}
        self.assertEqual(conversions["甲站"]["换算瓶数"], 60)
        self.assertEqual(conversions["乙站"]["换算瓶数"], 120)
        self.assertEqual(execute["申请瓶数"], 70)


class TestReconcileSlip(MeasureTestBase):
    """计量核对联：旧签收与新审批同联办理，交接继续确认有效承诺。"""

    def test_slip_signoff_and_approval(self):
        measure.migrate_station(5)
        measure.migrate_station(6)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")

        slips = measure.listing_slips()
        self.assertEqual(len(slips), 1)
        slip_id = slips[0]["id"]

        signoff = measure.confirm_slip_signoff(slip_id, operator="陈立")
        self.assertTrue(signoff["ok"])
        self.assertEqual(signoff["原箱数"], 4)

        approval = measure.approve_slip_request(slip_id, operator="调配班")
        self.assertTrue(approval["ok"])
        detail = measure.reconcile_slip_detail(slip_id)
        self.assertEqual(detail["有效承诺瓶数"], 70)
        self.assertEqual(len(detail["签收记录"]), 1)
        self.assertEqual(len(detail["审批记录"]), 1)

    def test_handover_keeps_commitment_without_extra_stock(self):
        measure.migrate_station(5)
        measure.migrate_station(6)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        measure.approve_allocation(6)
        before = {sid: measure.station_available(sid)["可发放量"] for sid in (5, 6)}

        slip_id = measure.listing_slips()[0]["id"]
        handover = measure.confirm_handover(slip_id, operator="交接班")
        self.assertTrue(handover["ok"])
        self.assertEqual(handover["交接记录"]["有效承诺瓶数"], 94)  # 新瓶单70 + 仍在签收的旧箱单24

        after = {sid: measure.station_available(sid)["可发放量"] for sid in (5, 6)}
        self.assertEqual(before, after)

    def test_approval_blocked_when_short(self):
        """可发放量不足时不审批，不产生假的承诺。"""
        measure.migrate_station(5)
        result = measure.approve_allocation(6)
        self.assertFalse(result["ok"])
        self.assertEqual(result["缺口"], 70 - 36)
        self.assertEqual(store.find("material_alloc", 6)["status"], "待审批")


class TestStationDetail(MeasureTestBase):
    """物资储备列表页打开站点核对详情。"""

    def test_station_detail_reports_boxes_spec_and_signoffs(self):
        measure.migrate_station(5)
        measure.confirm_signoff(5, operator="陈立")
        detail = measure.station_detail(5)
        self.assertEqual(detail["当时箱数"], 10)
        self.assertEqual(detail["默认包装规格"], "6瓶/箱")
        self.assertEqual(detail["计量状态"], "已迁移")
        self.assertTrue(any(row["id"] == 7 and row["确认经办人"] == "陈立"
                            for row in detail["历史签收"]))
        usage_ids = {row["id"] for row in detail["历史审批用量"]["明细"]}
        self.assertIn(7, usage_ids)
        self.assertIn(5, usage_ids)

    def test_pending_station_detail_keeps_original_boxes(self):
        measure.migrate_station(6)
        detail = measure.station_detail(6)
        self.assertEqual(detail["当时箱数"], 10)
        self.assertIsNone(detail["默认包装规格"])
        self.assertEqual(detail["计量状态"], "待核")
        self.assertIn("待核", detail["待核说明"])

    def test_detail_after_filing_shows_confirmed_spec(self):
        measure.migrate_station(6)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        detail = measure.station_detail(6)
        self.assertEqual(detail["默认包装规格"], "12瓶/箱")
        self.assertEqual(detail["新版现存数量"], 120)
        self.assertEqual(detail["可发放量"], 120)


class TestStockCheckLegacyCompatibility(MeasureTestBase):
    """旧站点仍按旧数量计入，新计量站点按可发放量计入。"""

    def test_stock_check_reports_both_measures(self):
        measure.migrate_station(5)
        measure.confirm_signoff(5)
        measure.migrate_station(6)
        measure.file_spec(6, "12瓶/箱", 12, batch="B-1201")
        result = check_material_stock("饮用水", 70)
        self.assertTrue(result["是否充足"])
        self.assertEqual(result["旧数量可用"], 8000)  # 福州5000 + 厦门3000
        self.assertEqual(result["新计量可发放"], 36 + 120)


if __name__ == "__main__":
    unittest.main()
