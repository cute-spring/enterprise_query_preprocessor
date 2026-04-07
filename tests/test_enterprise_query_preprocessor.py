import pathlib
import tempfile
import unittest


from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor
from enterprise_query_preprocessor.preprocessor import ConfigurationError


ROOT = pathlib.Path(__file__).resolve().parents[1]
REGEX_CONFIG = ROOT / "configs" / "regex_config.json"
TERM_CONFIG = ROOT / "configs" / "term_mapping.json"
ENHANCE_CONFIG = ROOT / "configs" / "enhance_config.json"
PROFILE_REPOSITORY = ROOT / "examples" / "profile_repository.json"


class InjectCustomEntityStrategy:
    priority = 10

    def detect(self, query, context=None):
        if "策略电话" not in query:
            return []
        start = query.index("策略电话")
        return [
            {
                "text": "策略电话",
                "entity_type": "自定义实体",
                "start": start,
                "end": start + len("策略电话"),
                "rule_name": "自定义实体",
            }
        ]


class HighPriorityOverlapStrategy:
    priority = 20

    def detect(self, query, context=None):
        if "策略码" not in query:
            return []
        start = query.index("策略码")
        return [
            {
                "text": "策略码",
                "entity_type": "高优先实体",
                "start": start,
                "end": start + len("策略码"),
                "rule_name": "高优先实体",
            }
        ]


class LowPriorityOverlapStrategy:
    priority = 5

    def detect(self, query, context=None):
        if "策略码" not in query:
            return []
        start = query.index("策略码")
        return [
            {
                "text": "策略码",
                "entity_type": "低优先实体",
                "start": start,
                "end": start + len("策略码"),
                "rule_name": "低优先实体",
            }
        ]


class InvalidSpanStrategy:
    priority = 1

    def detect(self, query, context=None):
        return [
            {
                "text": "策略电话",
                "entity_type": "非法实体",
                "start": 100,
                "end": 200,
                "rule_name": "非法实体",
            }
        ]


class NonSequenceStrategy:
    priority = 1

    def detect(self, query, context=None):
        return "not-a-sequence"


class NonObjectStrategy:
    priority = 1

    def detect(self, query, context=None):
        return ["not-an-object"]


class EnterpriseQueryPreprocessorTests(unittest.TestCase):
    def setUp(self):
        self.preprocessor = EnterpriseQueryPreprocessor(
            str(REGEX_CONFIG),
            str(TERM_CONFIG),
            str(ENHANCE_CONFIG),
        )

    def test_mixed_entity_and_term(self):
        result = self.preprocessor.process("E005报错，CRM登不上怎么办")

        self.assertEqual(result["original_query"], "E005报错，CRM登不上怎么办")
        self.assertEqual(result["processed_query"], "E005报错，客户管理系统登录失败怎么办【术语映射：CRM=客户管理系统，登不上=登录失败】")
        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "E005",
                    "entity_type": "错误码",
                    "start": 0,
                    "end": 4,
                    "rule_name": "错误码",
                }
            ],
        )
        self.assertEqual(
            result["term_records"],
            [
                {"source": "CRM", "target": "客户管理系统"},
                {"source": "登不上", "target": "登录失败"},
            ],
        )

    def test_only_entity(self):
        result = self.preprocessor.process("13812345678是哪个电话")

        self.assertEqual(result["processed_query"], "13812345678是哪个电话")
        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "13812345678",
                    "entity_type": "手机号",
                    "start": 0,
                    "end": 11,
                    "rule_name": "手机号",
                }
            ],
        )
        self.assertEqual(result["term_records"], [])

    def test_phone_number_is_filtered_in_amount_context(self):
        result = self.preprocessor.process("我买了13812345678元的东西，想退货")

        self.assertEqual(result["recognized_entities"], [])

    def test_phone_number_is_filtered_when_embedded_in_longer_digits(self):
        result = self.preprocessor.process("订单号2024010113812345678查不到了")

        self.assertEqual(result["recognized_entities"], [])

    def test_phone_number_is_filtered_in_work_order_context(self):
        result = self.preprocessor.process("工单号13812345678查不到")

        self.assertEqual(result["recognized_entities"], [])

    def test_phone_number_is_filtered_in_customer_id_context(self):
        result = self.preprocessor.process("客户编号13812345678有误")

        self.assertEqual(result["recognized_entities"], [])

    def test_custom_strategy_can_inject_entity(self):
        regex_config = {"schema_version": 1, "entity_rules": []}
        term_config = {"schema_version": 1, "mapping_list": []}
        enhance_config = {"schema_version": 1, "enhance_style": "inline"}

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
            entity_detection_strategies=[InjectCustomEntityStrategy()],
        )
        result = preprocessor.process("请联系策略电话")

        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "策略电话",
                    "entity_type": "自定义实体",
                    "start": 3,
                    "end": 7,
                    "rule_name": "自定义实体",
                }
            ],
        )

    def test_custom_strategies_resolve_overlap_by_priority(self):
        regex_config = {"schema_version": 1, "entity_rules": []}
        term_config = {"schema_version": 1, "mapping_list": []}
        enhance_config = {"schema_version": 1, "enhance_style": "inline"}

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
            entity_detection_strategies=[
                LowPriorityOverlapStrategy(),
                HighPriorityOverlapStrategy(),
            ],
        )
        result = preprocessor.process("请处理策略码")

        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "策略码",
                    "entity_type": "高优先实体",
                    "start": 3,
                    "end": 6,
                    "rule_name": "高优先实体",
                }
            ],
        )

    def test_custom_strategy_rejects_invalid_span(self):
        regex_config = {"schema_version": 1, "entity_rules": []}
        term_config = {"schema_version": 1, "mapping_list": []}
        enhance_config = {"schema_version": 1, "enhance_style": "inline"}

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
            entity_detection_strategies=[InvalidSpanStrategy()],
        )

        with self.assertRaises(ConfigurationError):
            preprocessor.process("请联系策略电话")

    def test_custom_strategy_rejects_non_sequence_output(self):
        regex_config = {"schema_version": 1, "entity_rules": []}
        term_config = {"schema_version": 1, "mapping_list": []}
        enhance_config = {"schema_version": 1, "enhance_style": "inline"}

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
            entity_detection_strategies=[NonSequenceStrategy()],
        )

        with self.assertRaises(ConfigurationError):
            preprocessor.process("请联系策略电话")

    def test_custom_strategy_rejects_non_object_output(self):
        regex_config = {"schema_version": 1, "entity_rules": []}
        term_config = {"schema_version": 1, "mapping_list": []}
        enhance_config = {"schema_version": 1, "enhance_style": "inline"}

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
            entity_detection_strategies=[NonObjectStrategy()],
        )

        with self.assertRaises(ConfigurationError):
            preprocessor.process("请联系策略电话")

    def test_only_colloquial(self):
        result = self.preprocessor.process("系统崩了怎么处理")

        self.assertEqual(result["processed_query"], "系统系统异常怎么处理【术语映射：崩了=系统异常】")
        self.assertEqual(result["recognized_entities"], [])
        self.assertEqual(
            result["term_records"],
            [{"source": "崩了", "target": "系统异常"}],
        )

    def test_multiple_entities_and_term(self):
        result = self.preprocessor.process("E001和E002报错，工单查不到")

        self.assertEqual(result["processed_query"], "E001和E002报错，工单数据未返回【术语映射：查不到=数据未返回】")
        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "E001",
                    "entity_type": "错误码",
                    "start": 0,
                    "end": 4,
                    "rule_name": "错误码",
                },
                {
                    "text": "E002",
                    "entity_type": "错误码",
                    "start": 5,
                    "end": 9,
                    "rule_name": "错误码",
                },
            ],
        )
        self.assertEqual(
            result["term_records"],
            [{"source": "查不到", "target": "数据未返回"}],
        )

    def test_standard_sentence(self):
        result = self.preprocessor.process("客户管理系统登录失败如何处理")

        self.assertEqual(result["processed_query"], "客户管理系统登录失败如何处理")
        self.assertEqual(result["recognized_entities"], [])
        self.assertEqual(result["term_records"], [])

    def test_irrelevant_sentence(self):
        result = self.preprocessor.process("今天天气怎么样")

        self.assertEqual(result["processed_query"], "今天天气怎么样")
        self.assertEqual(result["recognized_entities"], [])
        self.assertEqual(result["term_records"], [])

    def test_literal_placeholder_like_text_is_preserved(self):
        result = self.preprocessor.process("E005 和 [ENTITY_0]")

        self.assertEqual(result["processed_query"], "E005 和 [ENTITY_0]")
        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "E005",
                    "entity_type": "错误码",
                    "start": 0,
                    "end": 4,
                    "rule_name": "错误码",
                }
            ],
        )
        self.assertEqual(result["term_records"], [])

    def test_repeated_term_records_are_preserved_per_occurrence(self):
        result = self.preprocessor.process("CRM和CRM都登不上")

        self.assertEqual(
            result["processed_query"],
            "客户管理系统和客户管理系统都登录失败【术语映射：CRM=客户管理系统，登不上=登录失败】",
        )
        self.assertEqual(
            result["term_records"],
            [
                {"source": "CRM", "target": "客户管理系统"},
                {"source": "CRM", "target": "客户管理系统"},
                {"source": "登不上", "target": "登录失败"},
            ],
        )

    def test_identify_only_mode_keeps_original_text(self):
        result = self.preprocessor.process(
            "E005报错，CRM登不上怎么办",
            mode="identify_only",
        )

        self.assertEqual(result["original_query"], "E005报错，CRM登不上怎么办")
        self.assertEqual(result["processed_query"], "E005报错，CRM登不上怎么办")
        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "E005",
                    "entity_type": "错误码",
                    "start": 0,
                    "end": 4,
                    "rule_name": "错误码",
                }
            ],
        )
        self.assertEqual(result["term_records"], [])
        self.assertEqual(result["ambiguous_terms"], [])

    def test_empty_query_returns_empty_result(self):
        result = self.preprocessor.process("")

        self.assertEqual(result["original_query"], "")
        self.assertEqual(result["processed_query"], "")
        self.assertEqual(result["recognized_entities"], [])
        self.assertEqual(result["term_records"], [])
        self.assertEqual(result["ambiguous_terms"], [])

    def test_process_rejects_invalid_query_type(self):
        with self.assertRaises(TypeError):
            self.preprocessor.process(123)  # type: ignore[arg-type]

    def test_process_rejects_invalid_context_type(self):
        with self.assertRaises(TypeError):
            self.preprocessor.process("E005报错", context="crm")  # type: ignore[arg-type]

    def test_process_rejects_invalid_mode_type(self):
        with self.assertRaises(TypeError):
            self.preprocessor.process("E005报错", mode=1)  # type: ignore[arg-type]

    def test_process_rejects_unknown_mode_value(self):
        with self.assertRaises(ValueError):
            self.preprocessor.process("E005报错", mode="unknown")

    def test_disabled_entity_and_term_rules_are_skipped(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [
                {"name": "错误码", "regex": "E\\d{3}", "enabled": False},
                {"name": "手机号", "regex": "1[3-9]\\d{9}", "enabled": True},
            ],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "CRM", "target": "客户管理系统", "scope": "global", "priority": 1, "enabled": False},
                {"source": "登不上", "target": "登录失败", "scope": "global", "priority": 1, "enabled": True},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "术语映射",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("E005和CRM都登不上，13812345678")

        self.assertEqual(
            result["processed_query"],
            "E005和CRM都登录失败，13812345678【术语映射：登不上=登录失败】",
        )
        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "13812345678",
                    "entity_type": "手机号",
                    "start": 13,
                    "end": 24,
                    "rule_name": "手机号",
                }
            ],
        )
        self.assertEqual(
            result["term_records"],
            [{"source": "登不上", "target": "登录失败"}],
        )

    def test_error_code_priority_beats_product_code_on_overlap(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [
                {
                    "name": "错误码",
                    "regex": "ERR-\\d+",
                    "enabled": True,
                    "priority": 120,
                    "boundary_mode": "word",
                },
                {
                    "name": "产品编码",
                    "regex": "[A-Z]+-\\d+",
                    "enabled": True,
                    "priority": 80,
                    "boundary_mode": "word",
                },
            ],
        }
        term_config = {"schema_version": 1, "mapping_list": []}
        enhance_config = {"schema_version": 1, "enhance_style": "inline"}

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("ERR-1001报错了")

        self.assertEqual(
            result["recognized_entities"],
            [
                {
                    "text": "ERR-1001",
                    "entity_type": "错误码",
                    "start": 0,
                    "end": 8,
                    "rule_name": "错误码",
                }
            ],
        )

    def test_scope_priority_prefers_local_by_default(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "回单", "target": "全局回单", "scope": "global", "priority": 1, "enabled": True},
                {"source": "回单", "target": "领域回单", "scope": "domain", "priority": 1, "enabled": True},
                {"source": "回单", "target": "画像回单", "scope": "profile", "priority": 1, "enabled": True},
                {"source": "回单", "target": "局部回单", "scope": "local", "priority": 1, "enabled": True},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "术语映射",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("回单")

        self.assertEqual(result["processed_query"], "局部回单【术语映射：回单=局部回单】")
        self.assertEqual(result["term_records"], [{"source": "回单", "target": "局部回单"}])
        self.assertEqual(result["ambiguous_terms"], [])

    def test_context_scope_chain_can_prefer_custom_scopes(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "回单", "target": "财务回单", "scope": "finance", "priority": 1, "enabled": True},
                {"source": "回单", "target": "客服回单", "scope": "customer_service", "priority": 1, "enabled": True},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "术语映射",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process(
            "回单",
            context={
                "system": "customer_service",
                "scenario": "search",
                "profile": "customer_service_default",
                "scope_chain": ["finance", "customer_service"],
            },
        )

        self.assertEqual(result["processed_query"], "客服回单【术语映射：回单=客服回单】")
        self.assertEqual(result["term_records"], [{"source": "回单", "target": "客服回单"}])
        self.assertEqual(result["ambiguous_terms"], [])

    def test_ambiguous_terms_are_reported_when_top_rank_ties(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "回单", "target": "财务回单", "scope": "global", "priority": 1, "enabled": True},
                {"source": "回单", "target": "客服回单", "scope": "global", "priority": 1, "enabled": True},
                {"source": "查不到", "target": "数据未返回", "scope": "global", "priority": 1, "enabled": True},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "术语映射",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("回单查不到")

        self.assertEqual(result["processed_query"], "回单数据未返回【术语映射：查不到=数据未返回】")
        self.assertEqual(result["term_records"], [{"source": "查不到", "target": "数据未返回"}])
        self.assertEqual(len(result["ambiguous_terms"]), 1)
        self.assertEqual(result["ambiguous_terms"][0]["source"], "回单")
        self.assertIsNone(result["ambiguous_terms"][0]["matched_scope"])
        self.assertEqual(
            result["ambiguous_terms"][0]["candidates"],
            [
                {"target": "财务回单", "scope": "global", "priority": 1},
                {"target": "客服回单", "scope": "global", "priority": 1},
            ],
        )

    def test_ambiguity_resolver_can_replace_candidate(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "回单", "target": "财务回单", "scope": "finance", "priority": 1, "enabled": True},
                {"source": "回单", "target": "客服回单", "scope": "customer_service", "priority": 1, "enabled": True},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "术语映射",
        }

        def resolver(ambiguous_term, context):
            return {
                "action": "replace",
                "target": "客服回单",
                "reason": "choose_customer_service",
            }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process(
            "回单",
            context={"scope_chain": ["global"]},
            ambiguity_resolver=resolver,
        )

        self.assertEqual(result["processed_query"], "客服回单【术语映射：回单=客服回单】")
        self.assertEqual(result["term_records"], [{"source": "回单", "target": "客服回单"}])
        self.assertEqual(result["ambiguous_terms"], [])
        self.assertEqual(
            result["ambiguity_decisions"],
            [
                {
                    "source": "回单",
                    "action": "replace",
                    "target": "客服回单",
                    "reason": "choose_customer_service",
                }
            ],
        )

    def test_ambiguity_resolver_keep_original_records_decision(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "回单", "target": "财务回单", "scope": "global", "priority": 1, "enabled": True},
                {"source": "回单", "target": "客服回单", "scope": "global", "priority": 1, "enabled": True},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "术语映射",
        }

        def resolver(ambiguous_term, context):
            return {
                "action": "keep_original",
                "reason": "needs_review",
            }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process(
            "回单",
            context={"scope_chain": ["global"]},
            ambiguity_resolver=resolver,
        )

        self.assertEqual(result["processed_query"], "回单")
        self.assertEqual(result["term_records"], [])
        self.assertEqual(len(result["ambiguous_terms"]), 1)
        self.assertEqual(
            result["ambiguity_decisions"],
            [
                {
                    "source": "回单",
                    "action": "keep_original",
                    "reason": "needs_review",
                }
            ],
        )

    def test_profile_repository_can_inherit_and_select_profile(self):
        manifest = {
            "schema_version": 1,
            "default_profile": "global",
            "profiles": {
                "global": {
                    "scope_chain": ["global", "domain", "profile", "local"],
                    "regex_config": {
                        "schema_version": 1,
                        "entity_rules": [],
                    },
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "崩了", "target": "系统异常", "scope": "global", "priority": 1, "enabled": True}
                        ],
                    },
                    "enhance_config": {
                        "schema_version": 1,
                        "enhance_style": "inline",
                        "enhance_label": "术语映射",
                    },
                },
                "customer_service": {
                    "extends": "global",
                    "scope_chain": ["global", "customer_service"],
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "回单", "target": "客服回单", "scope": "customer_service", "priority": 10, "enabled": True}
                        ],
                    },
                },
            },
        }

        repository = ConfigProfileRepository.from_manifest_dict(manifest)
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
        result = preprocessor.process("回单崩了", context={"profile": "customer_service"})

        self.assertEqual(
            result["processed_query"],
            "客服回单系统异常【术语映射：回单=客服回单，崩了=系统异常】",
        )
        self.assertEqual(
            result["term_records"],
            [
                {"source": "回单", "target": "客服回单"},
                {"source": "崩了", "target": "系统异常"},
            ],
        )
        self.assertEqual(result["ambiguous_terms"], [])

    def test_profile_resolver_callable_can_route_by_tenant(self):
        manifest = {
            "schema_version": 1,
            "default_profile": "global",
            "profiles": {
                "global": {
                    "scope_chain": ["global", "domain", "profile", "local"],
                    "regex_config": {
                        "schema_version": 1,
                        "entity_rules": [],
                    },
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "查不到", "target": "数据未返回", "scope": "global", "priority": 1, "enabled": True}
                        ],
                    },
                    "enhance_config": {
                        "schema_version": 1,
                        "enhance_style": "inline",
                        "enhance_label": "术语映射",
                    },
                },
                "finance": {
                    "extends": "global",
                    "scope_chain": ["global", "finance"],
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "回单", "target": "财务回单", "scope": "finance", "priority": 20, "enabled": True}
                        ],
                    },
                },
            },
        }

        def resolver(context, repository):
            if isinstance(context, dict) and context.get("tenant") == "finance":
                return "finance"
            return repository.default_profile

        repository = ConfigProfileRepository.from_manifest_dict(manifest)
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository, resolver)
        result = preprocessor.process("回单查不到", context={"tenant": "finance"})

        self.assertEqual(
            result["processed_query"],
            "财务回单数据未返回【术语映射：回单=财务回单，查不到=数据未返回】",
        )
        self.assertEqual(
            result["term_records"],
            [
                {"source": "回单", "target": "财务回单"},
                {"source": "查不到", "target": "数据未返回"},
            ],
        )
        self.assertEqual(result["ambiguous_terms"], [])

    def test_custom_resolver_none_falls_back_to_default_resolver(self):
        manifest = {
            "schema_version": 1,
            "default_profile": "global",
            "profiles": {
                "global": {
                    "scope_chain": ["global", "domain", "profile", "local"],
                    "regex_config": {
                        "schema_version": 1,
                        "entity_rules": [],
                    },
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "崩了", "target": "系统异常", "scope": "global", "priority": 1, "enabled": True}
                        ],
                    },
                    "enhance_config": {
                        "schema_version": 1,
                        "enhance_style": "inline",
                        "enhance_label": "术语映射",
                    },
                },
                "finance": {
                    "extends": "global",
                    "scope_chain": ["global", "finance"],
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "回单", "target": "财务回单", "scope": "finance", "priority": 20, "enabled": True}
                        ],
                    },
                },
            },
        }

        def resolver(context, repository):
            return None

        repository = ConfigProfileRepository.from_manifest_dict(manifest)
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository, resolver)
        result = preprocessor.process("回单崩了", context={"profile": "finance"})

        self.assertEqual(
            result["processed_query"],
            "财务回单系统异常【术语映射：回单=财务回单，崩了=系统异常】",
        )

    def test_profile_repository_default_resolver_matches_single_config(self):
        single_result = self.preprocessor.process("E005报错，CRM登不上怎么办")

        manifest = {
            "schema_version": 1,
            "default_profile": "default",
            "profiles": {
                "default": {
                    "scope_chain": ["global", "domain", "profile", "local"],
                    "regex_config": {
                        "schema_version": 1,
                        "entity_rules": [
                            {"name": "错误码", "regex": "[A-Za-z]{1,4}\\d{1,5}|ERR-\\d+", "enabled": True},
                        ],
                    },
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "CRM", "target": "客户管理系统", "scope": "global", "priority": 1, "enabled": True},
                            {"source": "登不上", "target": "登录失败", "scope": "global", "priority": 1, "enabled": True},
                        ],
                    },
                    "enhance_config": {
                        "schema_version": 1,
                        "enhance_style": "inline",
                        "enhance_label": "术语映射",
                    },
                },
            },
        }

        repository = ConfigProfileRepository.from_manifest_dict(manifest)
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
        repository_result = preprocessor.process("E005报错，CRM登不上怎么办")

        self.assertEqual(repository_result, single_result)

    def test_profile_repository_default_resolver_uses_context_profile(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

        result = preprocessor.process("回单崩了", context={"profile": "finance"})

        self.assertEqual(
            result["processed_query"],
            "财务回单系统异常【术语映射：回单=财务回单，崩了=系统异常】",
        )
        self.assertEqual(
            result["term_records"],
            [
                {"source": "回单", "target": "财务回单"},
                {"source": "崩了", "target": "系统异常"},
            ],
        )

    def test_profile_repository_default_resolver_uses_context_profile_name(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

        result = preprocessor.process("回单崩了", context={"profile_name": "finance"})

        self.assertEqual(
            result["processed_query"],
            "财务回单系统异常【术语映射：回单=财务回单，崩了=系统异常】",
        )

    def test_profile_repository_manifest_path_example_is_loadable(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
        result = preprocessor.process("回单崩了", context={"profile": "finance"})

        self.assertEqual(
            result["processed_query"],
            "财务回单系统异常【术语映射：回单=财务回单，崩了=系统异常】",
        )
        self.assertEqual(
            result["term_records"],
            [
                {"source": "回单", "target": "财务回单"},
                {"source": "崩了", "target": "系统异常"},
            ],
        )

    def test_profile_repository_scope_chain_string_is_supported(self):
        manifest = {
            "schema_version": 1,
            "default_profile": "global",
            "profiles": {
                "global": {
                    "scope_chain": "local",
                    "regex_config": {
                        "schema_version": 1,
                        "entity_rules": [],
                    },
                    "term_config": {
                        "schema_version": 1,
                        "mapping_list": [
                            {"source": "回单", "target": "全局回单", "scope": "global", "priority": 1, "enabled": True},
                            {"source": "回单", "target": "局部回单", "scope": "local", "priority": 1, "enabled": True},
                        ],
                    },
                    "enhance_config": {
                        "schema_version": 1,
                        "enhance_style": "inline",
                        "enhance_label": "术语映射",
                    },
                }
            },
        }

        repository = ConfigProfileRepository.from_manifest_dict(manifest)
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
        result = preprocessor.process("回单")

        self.assertEqual(result["processed_query"], "局部回单【术语映射：回单=局部回单】")
        self.assertEqual(result["ambiguous_terms"], [])

    def test_profile_repository_rejects_missing_manifest_file(self):
        with self.assertRaises(ConfigurationError):
            ConfigProfileRepository.from_manifest_path("/tmp/definitely-not-exist-profile-manifest.json")

    def test_profile_repository_rejects_invalid_manifest_json(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as handle:
            handle.write("{invalid json")
            handle.flush()

            with self.assertRaises(ConfigurationError):
                ConfigProfileRepository.from_manifest_path(handle.name)

    def test_profile_repository_rejects_empty_profiles_object(self):
        with self.assertRaises(ConfigurationError):
            ConfigProfileRepository.from_manifest_dict(
                {
                    "schema_version": 1,
                    "default_profile": "global",
                    "profiles": {},
                }
            )

    def test_profile_repository_rejects_missing_default_profile(self):
        with self.assertRaises(ConfigurationError):
            ConfigProfileRepository.from_manifest_dict(
                {
                    "schema_version": 1,
                    "default_profile": "missing",
                    "profiles": {
                        "global": {
                            "scope_chain": ["global"],
                            "regex_config": {"schema_version": 1, "entity_rules": []},
                            "term_config": {"schema_version": 1, "mapping_list": []},
                            "enhance_config": {"schema_version": 1, "enhance_style": "inline"},
                        }
                    },
                }
            )

    def test_profile_repository_rejects_cyclic_inheritance(self):
        with self.assertRaises(ConfigurationError):
            ConfigProfileRepository.from_manifest_dict(
                {
                    "schema_version": 1,
                    "default_profile": "a",
                    "profiles": {
                        "a": {
                            "extends": "b",
                            "regex_config": {"schema_version": 1, "entity_rules": []},
                            "term_config": {"schema_version": 1, "mapping_list": []},
                            "enhance_config": {"schema_version": 1, "enhance_style": "inline"},
                        },
                        "b": {
                            "extends": "a",
                            "regex_config": {"schema_version": 1, "entity_rules": []},
                            "term_config": {"schema_version": 1, "mapping_list": []},
                            "enhance_config": {"schema_version": 1, "enhance_style": "inline"},
                        },
                    },
                }
            )

    def test_profile_repository_rejects_invalid_extends_type(self):
        with self.assertRaises(ConfigurationError):
            ConfigProfileRepository.from_manifest_dict(
                {
                    "schema_version": 1,
                    "default_profile": "global",
                    "profiles": {
                        "global": {
                            "extends": 123,
                            "regex_config": {"schema_version": 1, "entity_rules": []},
                            "term_config": {"schema_version": 1, "mapping_list": []},
                            "enhance_config": {"schema_version": 1, "enhance_style": "inline"},
                        }
                    },
                }
            )

    def test_profile_repository_rejects_unknown_resolved_profile(self):
        manifest = {
            "schema_version": 1,
            "default_profile": "global",
            "profiles": {
                "global": {
                    "scope_chain": ["global"],
                    "regex_config": {"schema_version": 1, "entity_rules": []},
                    "term_config": {"schema_version": 1, "mapping_list": []},
                    "enhance_config": {"schema_version": 1, "enhance_style": "inline"},
                }
            },
        }

        repository = ConfigProfileRepository.from_manifest_dict(manifest)

        def resolver(context, repo):
            return "missing"

        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository, resolver)

        with self.assertRaises(ConfigurationError):
            preprocessor.process("回单")

    def test_inline_enhancement_template_can_customize_label(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [
                {"name": "错误码", "regex": "[A-Za-z]{1,4}\\d{1,5}", "enabled": True},
            ],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "CRM", "target": "客户管理系统", "remark": ""},
                {"source": "登不上", "target": "登录失败", "remark": ""},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "同义归一",
            "enhance_prefix": "【",
            "enhance_suffix": "】",
            "enhance_item_separator": "，",
            "enhance_item_template": "{source}->{target}",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("E005报错，CRM登不上怎么办")

        self.assertEqual(
            result["processed_query"],
            "E005报错，客户管理系统登录失败怎么办【同义归一：CRM->客户管理系统，登不上->登录失败】",
        )

    def test_single_line_preset_uses_semicolon_separator(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [
                {"name": "错误码", "regex": "[A-Za-z]{1,4}\\d{1,5}", "enabled": True},
            ],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "CRM", "target": "客户管理系统", "remark": ""},
                {"source": "登不上", "target": "登录失败", "remark": ""},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "single_line",
            "enhance_label": "术语映射",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("E005报错，CRM登不上怎么办")

        self.assertEqual(
            result["processed_query"],
            "E005报错，客户管理系统登录失败怎么办【术语映射：CRM=客户管理系统；登不上=登录失败】",
        )

    def test_multiline_enhancement_template_can_use_newlines(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [
                {"name": "错误码", "regex": "[A-Za-z]{1,4}\\d{1,5}", "enabled": True},
            ],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "CRM", "target": "客户管理系统", "remark": ""},
                {"source": "登不上", "target": "登录失败", "remark": ""},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "multiline",
            "enhance_label": "查询增强",
            "enhance_prefix": "【",
            "enhance_suffix": "】",
            "enhance_item_separator": "\n",
            "enhance_item_template": "- {source} => {target}",
            "enhance_before_items_newline": True,
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("E005报错，CRM登不上怎么办")

        self.assertEqual(
            result["processed_query"],
            "E005报错，客户管理系统登录失败怎么办【查询增强：\n- CRM => 客户管理系统\n- 登不上 => 登录失败】",
        )

    def test_bullet_list_preset_renders_list_items(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [
                {"name": "错误码", "regex": "[A-Za-z]{1,4}\\d{1,5}", "enabled": True},
            ],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "CRM", "target": "客户管理系统", "remark": ""},
                {"source": "登不上", "target": "登录失败", "remark": ""},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "bullet_list",
            "enhance_label": "同义归一",
            "enhance_before_items_newline": True,
            "enhance_item_template": "- {source} => {target}",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("E005报错，CRM登不上怎么办")

        self.assertEqual(
            result["processed_query"],
            "E005报错，客户管理系统登录失败怎么办【同义归一：\n- CRM => 客户管理系统\n- 登不上 => 登录失败】",
        )

    def test_compact_preset_omits_label_but_keeps_frame(self):
        regex_config = {
            "schema_version": 1,
            "entity_rules": [
                {"name": "错误码", "regex": "[A-Za-z]{1,4}\\d{1,5}", "enabled": True},
            ],
        }
        term_config = {
            "schema_version": 1,
            "mapping_list": [
                {"source": "CRM", "target": "客户管理系统", "remark": ""},
                {"source": "登不上", "target": "登录失败", "remark": ""},
            ],
        }
        enhance_config = {
            "schema_version": 1,
            "enhance_style": "compact",
            "enhance_item_template": "{source}={target}",
        }

        preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
            regex_config,
            term_config,
            enhance_config,
        )
        result = preprocessor.process("E005报错，CRM登不上怎么办")

        self.assertEqual(
            result["processed_query"],
            "E005报错，客户管理系统登录失败怎么办【CRM=客户管理系统；登不上=登录失败】",
        )

    def test_invalid_config_raises_domain_error(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as handle, tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as enhance_handle:
            handle.write("{\"entity_rules\": [{\"name\": \"手机号\"}], \"schema_version\": 1}")
            enhance_handle.write("{\"schema_version\": 1, \"enhance_style\": \"inline\"}")
            handle.flush()
            enhance_handle.flush()

            with self.assertRaises(ConfigurationError):
                EnterpriseQueryPreprocessor(
                    handle.name,
                    str(TERM_CONFIG),
                    enhance_handle.name,
                )

    def test_schema_version_is_required(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as regex_handle, tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as term_handle, tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as enhance_handle:
            regex_handle.write(
                "{\"entity_rules\": [{\"name\": \"手机号\", \"regex\": \"1[3-9]\\\\d{9}\"}], \"schema_version\": 1}"
            )
            term_handle.write(
                "{\"mapping_list\": [], \"schema_version\": 1}"
            )
            enhance_handle.write(
                "{\"enhance_style\": \"inline\", \"schema_version\": 1}"
            )
            regex_handle.flush()
            term_handle.flush()
            enhance_handle.flush()

            EnterpriseQueryPreprocessor(
                str(regex_handle.name),
                str(term_handle.name),
                str(enhance_handle.name),
            )

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as regex_handle, tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as term_handle, tempfile.NamedTemporaryFile("w", suffix=".json", delete=True, encoding="utf-8") as enhance_handle:
            regex_handle.write(
                "{\"entity_rules\": [{\"name\": \"手机号\", \"regex\": \"1[3-9]\\\\d{9}\"}]}"
            )
            term_handle.write(
                "{\"mapping_list\": []}"
            )
            enhance_handle.write(
                "{\"enhance_style\": \"inline\"}"
            )
            regex_handle.flush()
            term_handle.flush()
            enhance_handle.flush()

            with self.assertRaises(ConfigurationError):
                EnterpriseQueryPreprocessor(
                    str(regex_handle.name),
                    str(term_handle.name),
                    str(enhance_handle.name),
                )


if __name__ == "__main__":
    unittest.main()
