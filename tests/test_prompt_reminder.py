import pathlib
import unittest

from enterprise_query_preprocessor import (
    ConfigProfileRepository,
    EnterpriseQueryPreprocessor,
    attach_prompt_reminders,
    build_prompt_reminders,
    render_prompt_reminders,
)
from enterprise_query_preprocessor.preprocessor import ConfigurationError


ROOT = pathlib.Path(__file__).resolve().parents[1]
REGEX_CONFIG = ROOT / "configs" / "regex_config.json"
TERM_CONFIG = ROOT / "configs" / "term_mapping.json"
ENHANCE_CONFIG = ROOT / "configs" / "enhance_config.json"
PROFILE_REPOSITORY = ROOT / "examples" / "profile_repository.json"


class PromptReminderTests(unittest.TestCase):
    def setUp(self):
        self.preprocessor = EnterpriseQueryPreprocessor(
            str(REGEX_CONFIG),
            str(TERM_CONFIG),
            str(ENHANCE_CONFIG),
        )
        self.reminder_config = {
            "schema_version": 1,
            "reminder_rules": [
                {
                    "type": "concept_disambiguation",
                    "term": "CRM",
                    "canonical_name": "客户管理系统",
                    "message": "CRM 指客户管理系统，不要与 SRM 混淆。",
                    "confusable_with": ["SRM", "SRM"],
                    "priority": 100,
                    "aliases": ["客户系统"],
                    "enabled": True,
                },
                {
                    "type": "concept_disambiguation",
                    "term": "SRM",
                    "canonical_name": "供应商管理系统",
                    "message": "SRM 指供应商管理系统，不要与 CRM 混淆。",
                    "confusable_with": ["CRM"],
                    "priority": 50,
                    "enabled": True,
                },
                {
                    "type": "concept_disambiguation",
                    "term": "回单",
                    "canonical_name": "财务回单",
                    "message": "回单在财务场景下指财务回单，不要与客服回单混淆。",
                    "confusable_with": ["客服回单"],
                    "priority": 10,
                    "profiles": ["finance"],
                    "enabled": True,
                },
                {
                    "type": "concept_disambiguation",
                    "term": "禁用词",
                    "canonical_name": "禁用概念",
                    "message": "这条不应出现。",
                    "confusable_with": ["别名"],
                    "priority": 1,
                    "enabled": False,
                },
            ],
        }

    def test_build_prompt_reminders_uses_term_records(self):
        result = self.preprocessor.process("E005报错，CRM登不上怎么办")

        reminders = build_prompt_reminders(result, self.reminder_config)

        self.assertEqual(
            reminders,
            [
                {
                    "type": "concept_disambiguation",
                    "term": "CRM",
                    "canonical_name": "客户管理系统",
                    "message": "CRM 指客户管理系统，不要与 SRM 混淆。",
                    "confusable_with": ["SRM"],
                }
            ],
        )

    def test_build_prompt_reminders_uses_ambiguous_terms(self):
        result = {
            "original_query": "查回单怎么办",
            "processed_query": "查回单怎么办",
            "recognized_entities": [],
            "term_records": [],
            "ambiguity_decisions": [],
            "ambiguous_terms": [
                {
                    "source": "回单",
                    "matched_scope": None,
                    "candidates": [
                        {"target": "财务回单", "scope": "finance", "priority": 10},
                        {"target": "客服回单", "scope": "customer_service", "priority": 10},
                    ],
                }
            ],
        }

        reminders = build_prompt_reminders(result, self.reminder_config, context={"profile_name": "finance"})

        self.assertEqual(reminders[0]["term"], "回单")

    def test_build_prompt_reminders_uses_alias_hits(self):
        result = {
            "original_query": "客户系统登不上了",
            "processed_query": "客户系统登录失败了",
            "recognized_entities": [],
            "term_records": [],
            "ambiguity_decisions": [],
            "ambiguous_terms": [],
        }

        reminders = build_prompt_reminders(result, self.reminder_config)

        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["term"], "CRM")

    def test_build_prompt_reminders_truncates_by_priority(self):
        result = {
            "original_query": "CRM和SRM都混淆了",
            "processed_query": "CRM和SRM都混淆了",
            "recognized_entities": [],
            "term_records": [],
            "ambiguity_decisions": [],
            "ambiguous_terms": [],
        }

        reminders = build_prompt_reminders(result, self.reminder_config, max_prompt_reminders=1)

        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["term"], "CRM")

    def test_build_prompt_reminders_accepts_zero_limit(self):
        result = {
            "original_query": "CRM和SRM都混淆了",
            "processed_query": "CRM和SRM都混淆了",
            "recognized_entities": [],
            "term_records": [],
            "ambiguity_decisions": [],
            "ambiguous_terms": [],
        }

        reminders = build_prompt_reminders(result, self.reminder_config, max_prompt_reminders=0)

        self.assertEqual(reminders, [])

    def test_build_prompt_reminders_rejects_negative_limit(self):
        result = {
            "original_query": "CRM和SRM都混淆了",
            "processed_query": "CRM和SRM都混淆了",
            "recognized_entities": [],
            "term_records": [],
            "ambiguity_decisions": [],
            "ambiguous_terms": [],
        }

        with self.assertRaises(ValueError):
            build_prompt_reminders(result, self.reminder_config, max_prompt_reminders=-1)

    def test_build_prompt_reminders_filters_by_profile(self):
        result = {
            "original_query": "回单异常",
            "processed_query": "回单异常",
            "recognized_entities": [],
            "term_records": [],
            "ambiguity_decisions": [],
            "ambiguous_terms": [],
        }

        finance_reminders = build_prompt_reminders(result, self.reminder_config, context={"profile_name": "finance"})
        default_reminders = build_prompt_reminders(result, self.reminder_config, context={"profile_name": "default"})

        self.assertEqual(len(finance_reminders), 1)
        self.assertEqual(default_reminders, [])

    def test_attach_prompt_reminders_preserves_existing_fields(self):
        result = self.preprocessor.process("E005报错，CRM登不上怎么办")

        enriched = attach_prompt_reminders(result, self.reminder_config)

        self.assertEqual(enriched["processed_query"], result["processed_query"])
        self.assertEqual(enriched["prompt_reminders"][0]["term"], "CRM")

    def test_render_prompt_reminders(self):
        rendered = render_prompt_reminders(
            [
                {
                    "type": "concept_disambiguation",
                    "term": "CRM",
                    "canonical_name": "客户管理系统",
                    "message": "CRM 指客户管理系统，不要与 SRM 混淆。",
                    "confusable_with": ["SRM"],
                }
            ]
        )

        self.assertEqual(rendered, "[Reminder]\n- CRM 指客户管理系统，不要与 SRM 混淆。")

    def test_invalid_reminder_config_raises_configuration_error(self):
        invalid_config = {"schema_version": 1, "reminder_rules": [{"term": "CRM"}]}
        result = self.preprocessor.process("CRM登不上")

        with self.assertRaises(ConfigurationError):
            build_prompt_reminders(result, invalid_config)

    def test_profile_repository_runtime_exposes_prompt_reminder_config(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))

        runtime = repository.resolve(context={"profile_name": "finance"})

        self.assertEqual(runtime.prompt_reminder_config["reminder_rules"][0]["term"], "CRM")
        self.assertEqual(runtime.prompt_reminder_config["reminder_rules"][1]["term"], "回单")

    def test_preprocessor_attaches_prompt_reminders_from_profile_repository(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)
        context = {"profile_name": "finance"}
        result = preprocessor.process("回单崩了", context=context)

        enriched = preprocessor.attach_prompt_reminders(result, context=context)

        self.assertEqual(
            enriched["prompt_reminders"],
            [
                {
                    "type": "concept_disambiguation",
                    "term": "回单",
                    "canonical_name": "财务回单",
                    "message": "当前财务场景下，回单指财务回单，不要按客服回单理解。",
                    "confusable_with": ["客服回单"],
                }
            ],
        )

    def test_process_can_include_prompt_reminders_for_profile_repository(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

        result = preprocessor.process(
            "回单崩了",
            context={"profile_name": "finance"},
            include_prompt_reminders=True,
        )

        self.assertIn("prompt_reminders", result)
        self.assertEqual(result["prompt_reminders"][0]["term"], "回单")

    def test_process_can_include_prompt_reminders_with_explicit_config(self):
        result = self.preprocessor.process(
            "E005报错，CRM登不上怎么办",
            include_prompt_reminders=True,
            reminder_config=self.reminder_config,
        )

        self.assertIn("prompt_reminders", result)
        self.assertEqual(result["prompt_reminders"][0]["term"], "CRM")

    def test_process_can_truncate_prompt_reminders_for_profile_repository(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

        result = preprocessor.process(
            "CRM和回单都要看",
            context={"profile_name": "finance"},
            include_prompt_reminders=True,
            max_prompt_reminders=1,
        )

        self.assertEqual(len(result["prompt_reminders"]), 1)
        self.assertEqual(result["prompt_reminders"][0]["term"], "CRM")

    def test_process_allows_explicit_reminder_config_override_in_profile_repository(self):
        repository = ConfigProfileRepository.from_manifest_path(str(PROFILE_REPOSITORY))
        preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

        override_config = {
            "schema_version": 1,
            "reminder_rules": [
                {
                    "type": "concept_disambiguation",
                    "term": "SRM",
                    "canonical_name": "供应商管理系统",
                    "message": "SRM 指供应商管理系统。",
                    "confusable_with": ["CRM"],
                    "priority": 200,
                    "enabled": True,
                }
            ],
        }

        result = preprocessor.process(
            "CRM和SRM都在问",
            context={"profile_name": "finance"},
            include_prompt_reminders=True,
            reminder_config=override_config,
        )

        self.assertEqual(len(result["prompt_reminders"]), 1)
        self.assertEqual(result["prompt_reminders"][0]["term"], "SRM")


if __name__ == "__main__":
    unittest.main()
