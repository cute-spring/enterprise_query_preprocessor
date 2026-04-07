"""Example: inject a custom entity detection strategy."""

from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


class CustomPhoneLikeStrategy:
    priority = 10

    def detect(self, query, context=None):
        token = "策略电话"
        if token not in query:
            return []
        start = query.index(token)
        return [
            {
                "text": token,
                "entity_type": "自定义实体",
                "start": start,
                "end": start + len(token),
                "rule_name": "自定义实体",
            }
        ]


def main() -> None:
    regex_config = {"schema_version": 1, "entity_rules": []}
    term_config = {"schema_version": 1, "mapping_list": []}
    enhance_config = {"schema_version": 1, "enhance_style": "inline"}

    preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
        regex_config,
        term_config,
        enhance_config,
        entity_detection_strategies=[CustomPhoneLikeStrategy()],
    )

    result = preprocessor.process("请联系策略电话")
    print(result["recognized_entities"])


if __name__ == "__main__":
    main()
