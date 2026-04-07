"""Example: end-to-end quickstart."""

from enterprise_query_preprocessor import ConfigProfileRepository, EnterpriseQueryPreprocessor


def main() -> None:
    repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
    preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

    query = "E005报错，CRM登不上怎么办"
    result = preprocessor.process(
        query,
        context={
            "profile_name": "customer_service",
            "scope_chain": ["global", "customer_service"],
        },
    )

    identify_only_result = preprocessor.process(
        query,
        context={"profile_name": "customer_service"},
        mode="identify_only",
    )

    print("full:", result)
    print("identify_only:", identify_only_result)


if __name__ == "__main__":
    main()
