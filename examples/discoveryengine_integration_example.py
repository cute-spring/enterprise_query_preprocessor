"""Example: turn preprocessing output into Discovery Engine search inputs."""

from enterprise_query_preprocessor import (
    ConfigProfileRepository,
    EnterpriseQueryPreprocessor,
    build_discoveryengine_search_plan,
)


def main() -> None:
    repository = ConfigProfileRepository.from_manifest_path("examples/profile_repository.json")
    preprocessor = EnterpriseQueryPreprocessor.from_profile_repository(repository)

    query = "E005报错，CRM登不上怎么办"
    result = preprocessor.process(query, context={"profile_name": "customer_service"})

    plan = build_discoveryengine_search_plan(
        result,
        entity_field_map={
            "错误码": "error_code",
            "手机号": "phone_number",
            "产品编码": "product_code",
        },
        entity_policies={
            "错误码": "filter",
            "产品编码": "filter",
            "手机号": "boost",
        },
        boost_weights={
            "手机号": 2.0,
        },
    )

    print("processed_query:", plan.query)
    print("filter_expression:", plan.filter_expression)
    print("boost_clauses:", plan.boost_clauses)
    print("synonym_pairs:", plan.synonym_pairs)
    print("unmapped_entities:", plan.unmapped_entities)

    # If google-cloud-discoveryengine is installed, you can also build a real SearchRequest:
    #
    # request = plan.to_search_request(
    #     serving_config="projects/.../locations/.../collections/default_collection/"
    #     "dataStores/.../servingConfigs/default_config",
    #     location="us",
    # )
    # print(request)


if __name__ == "__main__":
    main()

