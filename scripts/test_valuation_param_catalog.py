# -*- coding: utf-8 -*-
"""估值参数页：按行业列出参数与依据，页面修改存为本机修改（config/valuation_params.local.json）。

1. 每个行业列出同一组参数，取值等于参数文件里的生效值，增速修正附 SEC 年报检验依据；
2. 页面修改只改本机修改文件：版本号带“本机修改”，估值读到的就是新值；撤销后回到参数文件原值；
3. 只接受本页列出的参数，越界、类型不符、未知行业一律拒绝；
4. HTTP 接口 GET/POST /api/valuation-params。
"""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines import valuation_params as vp  # noqa: E402
from financial_reporting import valuation_param_catalog as cat  # noqa: E402


class _TempOverrides(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._patch = patch.object(vp, "OVERRIDES_PATH", Path(self._tmp.name) / "valuation_params.local.json")
        self._patch.start()
        vp.reload_valuation_params()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()
        vp.reload_valuation_params()


class CatalogContents(_TempOverrides):
    def test_data_flagged_cyclical_industries_are_in_group(self):
        # 2026-12-14.29（用户定）：数据显示周期的半导体设备、油服列入周期组；化工按此前决定保留
        cyc = vp.load_base_valuation_params()["cyclical"]["industries"]
        for ind in ("semi_equipment", "energy_services", "chemicals", "oil_gas", "mining"):
            self.assertIn(ind, cyc)

    def test_cyclical_mismatch_with_data_is_explained(self):
        c = cat.build_valuation_param_catalog()
        for ind in c["industries"]:
            item = next(p for p in ind["params"] if p["key"] == "cyclical")
            says = (item.get("evidence") or {}).get("data_says_cyclical")
            mismatch = says is not None and bool(says) != bool(item["value"])
            self.assertEqual(mismatch, any("周期" in n for n in item.get("notes", [])), ind["industry_id"])

    def test_every_industry_lists_same_params_with_effective_values(self):
        c = cat.build_valuation_param_catalog()
        keys = [s["key"] for s in c["industry_param_specs"]]
        self.assertEqual(len(c["industries"]), 41)
        params = vp.load_valuation_params()
        for ind in c["industries"]:
            self.assertEqual([p["key"] for p in ind["params"]], keys)
            by_key = {p["key"]: p for p in ind["params"]}
            self.assertEqual(by_key["cyclical"]["value"], ind["industry_id"] in params["cyclical"]["industries"])
        sw = {p["key"]: p for p in next(i for i in c["industries"] if i["industry_id"] == "software")["params"]}
        self.assertAlmostEqual(sw["growth_correction"]["value"],
                               params["growth"]["industry_bias_correction"]["by_industry"]["software"])
        self.assertEqual(sw["growth_correction"]["evidence"]["verdict"], "采用修正")
        self.assertIn("Damodaran", next(s for s in c["industry_param_specs"] if s["key"] == "asset_beta")["source"])
        self.assertTrue(sw["asset_beta"]["source_detail"])
        self.assertTrue(all(s["explanation"] or s["source"] for s in c["industry_param_specs"]))
        self.assertEqual(c["version"], c["base_version"])
        self.assertEqual(c["overrides"], [])


class LocalOverrides(_TempOverrides):
    def test_set_number_changes_version_and_effective_value_then_reset(self):
        base_version = vp.load_valuation_params()["version"]
        out = cat.apply_param_change({"action": "set", "path": "relative_multiple.by_industry.software", "value": 20.0})
        self.assertIn("本机修改", out["version"])
        self.assertEqual(vp.load_valuation_params()["relative_multiple"]["by_industry"]["software"], 20.0)
        self.assertEqual(vp.load_base_valuation_params()["relative_multiple"]["by_industry"]["software"], 24.0)
        saved = json.loads(vp.OVERRIDES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(saved["values"], {"relative_multiple.by_industry.software": 20.0})
        self.assertEqual(saved["history"][-1]["before"], 24.0)
        c = cat.build_valuation_param_catalog()
        self.assertTrue(next(p for p in next(i for i in c["industries"] if i["industry_id"] == "software")["params"]
                             if p["key"] == "relative_multiple")["overridden"])
        cat.apply_param_change({"action": "reset", "path": "relative_multiple.by_industry.software"})
        self.assertEqual(vp.load_valuation_params()["version"], base_version)

    def test_membership_toggle_and_new_industry_number(self):
        cat.apply_param_change({"action": "membership", "path": "cyclical.industries", "industry": "semi_equipment", "member": True})
        self.assertIn("semi_equipment", vp.load_valuation_params()["cyclical"]["industries"])
        cat.apply_param_change({"action": "membership", "path": "cyclical.industries", "industry": "chemicals", "member": False})
        self.assertNotIn("chemicals", vp.load_valuation_params()["cyclical"]["industries"])
        cat.apply_param_change({"action": "set", "path": "growth.industry_bias_correction.by_industry.pharma", "value": 0.01})
        self.assertEqual(vp.load_valuation_params()["growth"]["industry_bias_correction"]["by_industry"]["pharma"], 0.01)
        cat.apply_param_change({"action": "reset_all"})
        self.assertEqual(vp.load_valuation_params()["cyclical"]["industries"], vp.load_base_valuation_params()["cyclical"]["industries"])
        self.assertNotIn("local_overrides", vp.load_valuation_params())

    def test_setting_back_to_base_value_removes_override(self):
        cat.apply_param_change({"action": "set", "path": "discount.terminal_growth.US", "value": 0.02})
        cat.apply_param_change({"action": "set", "path": "discount.terminal_growth.US", "value": 0.025})
        self.assertEqual(vp.load_param_overrides()["values"], {})

    def test_rejects_unknown_out_of_range_and_wrong_type(self):
        bad = [
            {"action": "set", "path": "version", "value": "x"},
            {"action": "set", "path": "discount.terminal_growth.US", "value": 0.2},
            {"action": "set", "path": "growth.industry_bias_correction.enabled", "value": 1},
            {"action": "set", "path": "relative_multiple.by_industry.not_an_industry", "value": 10.0},
            {"action": "membership", "path": "cyclical.industries", "industry": "nope", "member": True},
            {"action": "membership", "path": "model_routing.profiles", "industry": "banks", "member": True},
            {"action": "set", "path": "forecast_years", "value": 7.5},
        ]
        for body in bad:
            with self.subTest(body=body):
                with self.assertRaises((ValueError, KeyError)):
                    cat.apply_param_change(body)
        self.assertEqual(vp.load_param_overrides()["values"], {})

    def test_corrupt_override_value_is_refused_at_load(self):
        vp.OVERRIDES_PATH.write_text(json.dumps({"values": {"forecast_years": "ten"}}), encoding="utf-8")
        vp.reload_valuation_params()
        with self.assertRaises(ValueError):
            vp.load_valuation_params()
        vp.OVERRIDES_PATH.unlink()
        vp.reload_valuation_params()


class IndustryMembershipEdits(_TempOverrides):
    """开关类行业名单：逐行业撤销、逐行业标记已改、关了再开不留修改。"""

    PATH = "cyclical.industries"

    @staticmethod
    def _item(catalog, industry, key="cyclical"):
        ind = next(i for i in catalog["industries"] if i["industry_id"] == industry)
        return ind, next(p for p in ind["params"] if p["key"] == key)

    def test_undo_one_industry_restores_only_that_industry(self):
        self.assertNotIn("software", vp.load_base_valuation_params()["cyclical"]["industries"])
        cat.apply_param_change({"action": "membership", "path": self.PATH, "industry": "software", "member": True})
        cat.apply_param_change({"action": "membership", "path": self.PATH, "industry": "chemicals", "member": False})
        # 页面上的“撤销”：名单路径加行业，只恢复该行业
        cat.apply_param_change({"action": "reset", "path": self.PATH, "industry": "software"})
        cyc = vp.load_valuation_params()["cyclical"]["industries"]
        self.assertNotIn("software", cyc)
        self.assertNotIn("chemicals", cyc)
        # 页面也可直接按原值发开关
        _, item = self._item(cat.build_valuation_param_catalog(), "chemicals")
        cat.apply_param_change({"action": "membership", "path": self.PATH, "industry": "chemicals", "member": item["base_value"]})
        self.assertEqual(vp.load_param_overrides()["values"], {})
        self.assertEqual(vp.load_valuation_params()["version"], vp.load_base_valuation_params()["version"])

    def test_overridden_flag_and_count_are_per_industry(self):
        cat.apply_param_change({"action": "membership", "path": self.PATH, "industry": "software", "member": True})
        c = cat.build_valuation_param_catalog()
        changed = [i["industry_id"] for i in c["industries"]
                   if next(p for p in i["params"] if p["key"] == "cyclical")["overridden"]]
        self.assertEqual(changed, ["software"])
        self.assertEqual([i["industry_id"] for i in c["industries"] if i["overridden_count"]], ["software"])
        ind, item = self._item(c, "software")
        self.assertEqual((item["value"], item["base_value"], ind["overridden_count"]), (True, False, 1))

    def test_switch_off_then_on_leaves_no_override(self):
        base = list(vp.load_base_valuation_params()["cyclical"]["industries"])
        first = base[0]
        cat.apply_param_change({"action": "membership", "path": self.PATH, "industry": first, "member": False})
        self.assertIn(self.PATH, vp.load_param_overrides()["values"])
        cat.apply_param_change({"action": "membership", "path": self.PATH, "industry": first, "member": True})
        self.assertEqual(vp.load_param_overrides()["values"], {})
        self.assertEqual(vp.load_valuation_params()["cyclical"]["industries"], base)
        self.assertFalse(any(i["overridden_count"] for i in cat.build_valuation_param_catalog()["industries"]))

    def test_history_shows_chinese_label_and_membership_change(self):
        cat.apply_param_change({"action": "membership", "path": self.PATH, "industry": "software", "member": True})
        cat.apply_param_change({"action": "set", "path": "relative_multiple.by_industry.software", "value": 20.0})
        c = cat.build_valuation_param_catalog()
        latest, first = c["history"][0], c["history"][1]
        name = self._item(c, "software")[0]["name_zh"]
        self.assertEqual(latest["label"], f"{name} · 行业 EV/EBITDA 锚")
        self.assertEqual((latest["before"], latest["after"]), (24.0, 20.0))
        self.assertEqual(latest["unit"], "x")
        self.assertEqual(first["label"], next(s["label"] for s in c["industry_param_specs"] if s["key"] == "cyclical"))
        self.assertEqual(first["membership_changes"], [{"industry": name, "member": True}])
        for h in c["history"]:
            self.assertNotIn(".", h["label"].replace("EV/EBITDA", ""))

    def test_errors_use_chinese_label_not_config_path(self):
        cases = [
            {"action": "set", "path": "discount.terminal_growth.US", "value": 0.2},
            {"action": "set", "path": "forecast_years", "value": 7.5},
            {"action": "set", "path": "growth.industry_bias_correction.enabled", "value": 1},
        ]
        for body in cases:
            with self.subTest(body=body):
                with self.assertRaises(ValueError) as ctx:
                    cat.apply_param_change(body)
                self.assertNotIn(body["path"], str(ctx.exception))
                self.assertRegex(str(ctx.exception), r"[\u4e00-\u9fff]")

    def test_integer_flag_from_base_value_type(self):
        c = cat.build_valuation_param_catalog()
        flags = {p["key"]: p["integer"] for p in c["common"]}
        self.assertTrue(flags["forecast_years"])
        self.assertTrue(flags["cyc_years"])
        self.assertFalse(flags["terminal_growth_us"])
        self.assertFalse(flags["industry_correction_on"])
        self.assertFalse(next(s for s in c["industry_param_specs"] if s["key"] == "relative_multiple")["integer"])

    def test_user_facing_sources_have_no_file_paths(self):
        c = cat.build_valuation_param_catalog()
        texts = [s["source"] for s in c["industry_param_specs"] + c["common"]] + [c["evidence"]["source"] or ""]
        for t in texts:
            self.assertNotRegex(t, r"scripts/|config/|data/|\.py|\.json|companyfacts", t)


class HttpEndpoints(_TempOverrides):
    def test_get_and_post(self):
        sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
        from test_watersource_terminal_api import _InProcessDispatcher  # noqa: E402
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        svc = WatersourceTerminalService(project_root=PROJECT_ROOT)

        class _Server:
            service = svc
            frontend_html_path = PROJECT_ROOT / "financial_reporting" / "watersource_terminal_prototype.html"

        d = _InProcessDispatcher(_Server())
        code, _, raw = d.request("/api/valuation-params")
        self.assertEqual(code, 200)
        self.assertEqual(len(json.loads(raw)["data"]["industries"]), 41)
        code, _, raw = d.request("/api/valuation-params", method="POST",
                                 body={"action": "set", "path": "cyclical.current_weight_in_base", "value": 0.4})
        self.assertEqual(code, 200)
        self.assertIn("本机修改", json.loads(raw)["data"]["change"]["version"])
        code, _, raw = d.request("/api/valuation-params", method="POST",
                                 body={"action": "set", "path": "cyclical.current_weight_in_base", "value": 4})
        self.assertEqual((code, json.loads(raw)["error"]["code"]), (400, "INVALID_VALUATION_PARAM"))


if __name__ == "__main__":
    unittest.main()
