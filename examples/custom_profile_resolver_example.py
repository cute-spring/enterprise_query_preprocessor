"""Example: route profiles with a custom resolver."""

from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor


def resolver(context, repository):
    if not isinstance(context, dict):
        return None
    if context.get("tenant") == "finance":
        return "finance"
    if context.get("system") == "customer_service":
        return "customer_service"
    return None


def main() -> None:
    repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
    preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository, resolver)

    result = preprocessor.process(
        "回单崩了",
        context={
            "tenant": "finance",
            "scope_chain": ["global", "finance"],
        },
    )

    print(result)


if __name__ == "__main__":
    main()
