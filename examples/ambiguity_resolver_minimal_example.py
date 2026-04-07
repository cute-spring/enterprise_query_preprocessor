"""Minimal 30-second example for the lightweight ambiguity hook."""

from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


def ambiguity_resolver(ambiguous_term, context):
    for scope in (context or {}).get("scope_chain", []):
        for candidate in ambiguous_term["candidates"]:
            if candidate["scope"] == scope:
                return {
                    "action": "replace",
                    "target": candidate["target"],
                    "reason": f"matched_scope:{scope}",
                }
    return {"action": "keep_original", "reason": "ambiguous"}


def main() -> None:
    preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
        {
            "schema_version": 1,
            "entity_rules": [],
        },
        {
            "schema_version": 1,
            "mapping_list": [
                {"source": "回单", "target": "财务回单", "scope": "global", "priority": 1, "enabled": True},
                {"source": "回单", "target": "客服回单", "scope": "global", "priority": 1, "enabled": True},
            ],
        },
        {
            "schema_version": 1,
            "enhance_style": "inline",
            "enhance_label": "术语映射",
        },
    )

    result = preprocessor.process(
        "回单",
        context={"scope_chain": ["global"]},
        ambiguity_resolver=ambiguity_resolver,
    )
    print(result)


if __name__ == "__main__":
    main()
