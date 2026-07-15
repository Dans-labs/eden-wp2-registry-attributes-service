from collections import defaultdict
from typing import Any

import httpx

from registry_attributes_service.config import Settings
from registry_attributes_service.models import RepositorySummary, ServiceSummary


PREFIXES = """
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
""".strip()


class FusekiClient:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client = httpx.AsyncClient(timeout=settings.sparql_timeout_seconds)

    async def close(self) -> None:
        await self._client.aclose()

    async def list_repositories(self) -> list[RepositorySummary]:
        query = "\n".join(
            [
                PREFIXES,
                "SELECT DISTINCT ?repository ?repositoryUrl WHERE {",
                *self._repository_type_clause(),
                self._values_clause("?serviceRelationPredicate", self._settings.service_relation_predicates),
                self._values_clause("?repositoryUrlPredicate", self._settings.repository_url_predicates),
                "  ?repository ?serviceRelationPredicate ?service .",
                "  ?repository ?repositoryUrlPredicate ?repositoryUrl .",
                "}",
                "ORDER BY ?repository ?repositoryUrl",
            ]
        )
        bindings = await self._execute_query(query)
        repositories: dict[str, set[str]] = defaultdict(set)
        for row in bindings:
            repository_uri = self._binding_value(row, "repository")
            repository_url = self._binding_value(row, "repositoryUrl")
            repositories[repository_uri].add(repository_url)
        return [
            RepositorySummary(uri=repository_uri, urls=sorted(urls))
            for repository_uri, urls in sorted(repositories.items())
        ]

    async def list_repository_services(self, repository_uri: str) -> list[ServiceSummary]:
        query = "\n".join(
            [
                PREFIXES,
                "SELECT DISTINCT ?service ?serviceUrl WHERE {",
                f"  BIND(<{self._escape_iri(repository_uri)}> AS ?repository)",
                *self._service_type_clause(),
                self._values_clause("?serviceRelationPredicate", self._settings.service_relation_predicates),
                self._values_clause("?serviceUrlPredicate", self._settings.service_url_predicates),
                "  ?repository ?serviceRelationPredicate ?service .",
                "  ?service ?serviceUrlPredicate ?serviceUrl .",
                "}",
                "ORDER BY ?service ?serviceUrl",
            ]
        )
        bindings = await self._execute_query(query)
        services: dict[str, set[str]] = defaultdict(set)
        for row in bindings:
            service_uri = self._binding_value(row, "service")
            service_url = self._binding_value(row, "serviceUrl")
            services[service_uri].add(service_url)
        return [
            ServiceSummary(uri=service_uri, urls=sorted(urls))
            for service_uri, urls in sorted(services.items())
        ]

    async def _execute_query(self, query: str) -> list[dict[str, Any]]:
        response = await self._client.post(
            self._settings.fuseki_sparql_endpoint,
            data={"query": query},
            headers={"Accept": "application/sparql-results+json"},
        )
        response.raise_for_status()
        payload = response.json()
        return payload.get("results", {}).get("bindings", [])

    def _repository_type_clause(self) -> list[str]:
        if not self._settings.repository_type_iri:
            return []
        repository_type_iri = self._escape_iri(self._settings.repository_type_iri)
        return [f"  ?repository rdf:type <{repository_type_iri}> ."]

    def _service_type_clause(self) -> list[str]:
        if not self._settings.service_type_iri:
            return []
        service_type_iri = self._escape_iri(self._settings.service_type_iri)
        return [f"  ?service rdf:type <{service_type_iri}> ."]

    @staticmethod
    def _values_clause(variable_name: str, iris: list[str]) -> str:
        values = " ".join(f"<{FusekiClient._escape_iri(iri)}>" for iri in iris)
        return f"  VALUES {variable_name} {{ {values} }}"

    @staticmethod
    def _binding_value(row: dict[str, Any], field_name: str) -> str:
        return str(row[field_name]["value"])

    @staticmethod
    def _escape_iri(value: str) -> str:
        return value.replace(">", "%3E")