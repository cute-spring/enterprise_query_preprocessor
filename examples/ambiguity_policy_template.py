"""Example: application-side ambiguity handling template.

This example keeps the library unchanged and shows how a caller can consume
`ambiguous_terms` in its own business layer.
"""

from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor


def choose_ambiguity(ambiguous_term, context):
    candidates = ambiguous_term["candidates"]
    if not candidates:
        return {"action": "keep_original", "reason": "no_candidates"}

    if len(candidates) == 1:
        return {
            "action": "replace",
            "target": candidates[0]["target"],
            "reason": "single_candidate",
        }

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
        "reason": "ambiguous",
        "candidates": candidates,
    }


def main() -> None:
    repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
    preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

    context = {
        "profile_name": "global",
        "scope_chain": ["global", "finance", "customer_service"],
    }
    result = preprocessor.process("查回单怎么办", context=context)

    decisions = [choose_ambiguity(item, context) for item in result["ambiguous_terms"]]

    print("result:", result)
    print("decisions:", decisions)


if __name__ == "__main__":
    main()
