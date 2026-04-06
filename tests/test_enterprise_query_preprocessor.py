import pathlib
import tempfile
import unittest


from enterprise_query_preprocessor import EnterpriseQueryPreprocessor
from enterprise_query_preprocessor.preprocessor import ConfigurationError


ROOT = pathlib.Path(__file__).resolve().parents[1]
REGEX_CONFIG = ROOT / "configs" / "regex_config.json"
TERM_CONFIG = ROOT / "configs" / "term_mapping.json"
ENHANCE_CONFIG = ROOT / "configs" / "enhance_config.json"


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
