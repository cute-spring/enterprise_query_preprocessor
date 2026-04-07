"""Example: use the lightweight library-side ambiguity resolver hook."""

from enterprise_query_preprocessor import EnterpriseQueryPreprocessor


def ambiguity_resolver(ambiguous_term, context):
    candidates = ambiguous_term["candidates"]
    scope_chain = (context or {}).get("scope_chain", [])
    for scope in scope_chain:
        for candidate in candidates:
            if candidate["scope"] == scope:
                return {
                    "action": "replace",
                    "target": candidate["target"],
                    "reason": f"matched_scope:{scope}",
                }
    return {
        "action": "keep_original",
        "reason": "no_preferred_scope",
    }


def main() -> None:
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

    preprocessor = EnterpriseQueryPreprocessor.from_config_dicts(
        regex_config,
        term_config,
        enhance_config,
    )
    result = preprocessor.process(
        "回单",
        context={"scope_chain": ["global"]},
        ambiguity_resolver=ambiguity_resolver,
    )

    print(result)


if __name__ == "__main__":
    main()
