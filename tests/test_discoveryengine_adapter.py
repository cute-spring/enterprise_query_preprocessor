import pathlib
import unittest

from enterprise_query_preprocessor import (
    EnterpriseQueryPreprocessor,
    build_discoveryengine_search_plan,
)


ROOT = pathlib.Path(__file__).resolve().parents[1]
REGEX_CONFIG = ROOT / "configs" / "regex_config.json"
TERM_CONFIG = ROOT / "configs" / "term_mapping.json"
ENHANCE_CONFIG = ROOT / "configs" / "enhance_config.json"


class DiscoveryEngineAdapterTests(unittest.TestCase):
    def setUp(self):
        self.preprocessor = EnterpriseQueryPreprocessor(
            str(REGEX_CONFIG),
            str(TERM_CONFIG),
            str(ENHANCE_CONFIG),
        )

    def test_build_search_plan_uses_entity_filter_and_synonyms(self):
        result = self.preprocessor.process("E005报错，CRM登不上怎么办")
        plan = build_discoveryengine_search_plan(
            result,
            entity_field_map={"错误码": "error_code"},
        )

        self.assertEqual(plan.query, "E005报错，客户管理系统登录失败怎么办【术语映射：CRM=客户管理系统，登不上=登录失败】")
        self.assertEqual(plan.filter_expression, 'error_code:ANY("E005")')
        self.assertEqual(
            plan.synonym_pairs,
            (
                ("CRM", "客户管理系统"),
                ("登不上", "登录失败"),
            ),
        )
        self.assertEqual(plan.boost_clauses, ())
        self.assertEqual(plan.unmapped_entities, ())

    def test_build_search_plan_can_boost_entity_matches(self):
        result = self.preprocessor.process("13812345678是哪个电话")
        plan = build_discoveryengine_search_plan(
            result,
            entity_field_map={"手机号": "phone_number"},
            entity_policies={"手机号": "boost"},
            boost_weights={"手机号": 2.5},
        )

        self.assertEqual(plan.query, "13812345678是哪个电话")
        self.assertEqual(plan.filter_expression, None)
        self.assertEqual(
            plan.boost_clauses,
            (('phone_number:ANY("13812345678")', 2.5),),
        )
        self.assertEqual(plan.synonym_pairs, ())
        self.assertEqual(plan.unmapped_entities, ())

    def test_build_search_plan_deduplicates_synonym_pairs(self):
        result = self.preprocessor.process("CRM和CRM都登不上")
        plan = build_discoveryengine_search_plan(
            result,
            entity_field_map={},
        )

        self.assertEqual(
            plan.synonym_pairs,
            (
                ("CRM", "客户管理系统"),
                ("登不上", "登录失败"),
            ),
        )


if __name__ == "__main__":
    unittest.main()

