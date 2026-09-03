from functools import lru_cache

from pydantic import Field
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="REGISTRY_", extra="ignore")

    app_name: str = "WP2 Registry Attributes Service"
    fuseki_sparql_endpoint: str = "http://localhost:3030/service_registry_store/sparql"
    fuseki_username: str | None = None
    fuseki_password: SecretStr | None = None
    sparql_timeout_seconds: float = 10.0
    proxy_max_response_size_mb: int = Field(default=10, ge=1)
    proxy_rate_limit_requests: int = 60
    proxy_rate_limit_window_seconds: float = 60.0
    cors_allowed_origins: list[str] = Field(default_factory=lambda: ["*"])
    repository_graph_prefix: str = "eden://harvester/harmonized/"
    repository_catalog_type_iri: str = "dcat:Catalog"
    repository_type_iri: str | None = None
    service_type_iri: str | None = None
    repository_title_predicates: list[str] = Field(
        default_factory=lambda: [
            "http://www.w3.org/2000/01/rdf-schema#label",
            "http://purl.org/dc/terms/title",
            "http://purl.org/dc/elements/1.1/title",
            "http://schema.org/name",
        ]
    )
    service_relation_predicates: list[str] = Field(
        default_factory=lambda: [
            "http://schema.org/hasPart",
            "http://purl.org/dc/terms/hasPart",
            "http://www.w3.org/ns/sosa/hosts",
            "http://www.w3.org/ns/sosa/hasSubSystem",
        ]
    )
    service_endpoint_url_predicates: list[str] = Field(
        default_factory=lambda: [
            "http://www.w3.org/ns/dcat#endpointURL",
        ]
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()