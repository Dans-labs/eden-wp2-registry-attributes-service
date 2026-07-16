from typing import Any

import httpx

from registry_attributes_service.config import Settings
from registry_attributes_service.models import RepositorySummary, ServiceSummary


PREFIXES = """
PREFIX dcat: <http://www.w3.org/ns/dcat#>
PREFIX dcterms: <http://purl.org/dc/terms/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
""".strip()


class FusekiClient:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client = httpx.AsyncClient(timeout=settings.sparql_timeout_seconds)

    async def close(self) -> None:
        await self._client.aclose()

    async def is_available(self) -> bool:
        try:
            response = await self._client.get(
                self._settings.fuseki_sparql_endpoint,
                params={"query": "ASK {}"},
                headers={"Accept": "application/sparql-results+json"},
                timeout=5.0,
            )
            response.raise_for_status()
            payload = response.json()
            # it must have this boolean, and if false it means the store has nothing in the default graph
            if "boolean" not in payload:
                print("Availability check: Error; Unexpected response from Fuseki SPARQL endpoint, missing 'boolean' field.")
                return False
            else:
                print(f"Availability check: Fuseki SPARQL endpoint returned boolean: {payload['boolean']}")
            # It can be false and still OK
            return True
        except (httpx.HTTPError, ValueError) as e:
            print(f"Availability check: Error connecting to Fuseki SPARQL endpoint: {e}")
            return False

    async def list_repositories(self) -> list[RepositorySummary]:
        catalog_type = self._escape_sparql_literal(self._settings.repository_catalog_type_literal)
        graph_prefix = self._escape_sparql_literal(self._settings.repository_graph_prefix)
        query = "\n".join(
            [
                PREFIXES,
                "SELECT DISTINCT ?g ?repository ?repositoryTitle WHERE {",
                "  GRAPH ?g {",
                f"    ?repository dcterms:type \"{catalog_type}\" .",
                "    OPTIONAL {",
                "      ?repository dcterms:title ?repositoryTitle .",
                "    }",
                "  }",
                f"  FILTER(STRSTARTS(STR(?g), \"{graph_prefix}\"))",
                "}",
                "ORDER BY ?repository ?repositoryTitle",
            ]
        )
        bindings = await self._execute_query(query)
        repositories: dict[str, str | None] = {}
        for row in bindings:
            repository_uri = self._binding_value(row, "repository")
            repository_title = self._optional_binding_value(row, "repositoryTitle")
            if repository_uri not in repositories:
                repositories[repository_uri] = repository_title
            elif repositories[repository_uri] is None and repository_title is not None:
                repositories[repository_uri] = repository_title
        return [
            RepositorySummary(uri=repository_uri, title=title)
            for repository_uri, title in sorted(repositories.items())
        ]

    async def list_repository_services(self, repository_uri: str) -> list[ServiceSummary]:
        catalog_type = self._escape_sparql_literal(self._settings.repository_catalog_type_literal)
        graph_prefix = self._escape_sparql_literal(self._settings.repository_graph_prefix)
        query = "\n".join(
            [
                PREFIXES,
                "SELECT DISTINCT ?g ?service ?serviceTitle ?serviceConformsTo ?serviceEndpointUrl WHERE {",
                "  GRAPH ?g {",
                f"    BIND(<{self._escape_iri(repository_uri)}> AS ?repository)",
                f"    ?repository dcterms:type \"{catalog_type}\" .",
                "    ?repository dcat:service ?service .",
                *self._service_type_clause(),
                self._values_clause("?serviceRelationPredicate", self._settings.service_relation_predicates),
                "    OPTIONAL { ?repository ?serviceRelationPredicate ?service . }",
                "    OPTIONAL { ?service dcterms:title ?serviceTitle . }",
                "    OPTIONAL { ?service dcterms:conformsTo ?serviceConformsTo . }",
                "    OPTIONAL {",
                self._values_clause("?serviceEndpointUrlPredicate", self._settings.service_endpoint_url_predicates),
                "      ?service ?serviceEndpointUrlPredicate ?serviceEndpointUrl .",
                "    }",
                "  }",
                f"  FILTER(STRSTARTS(STR(?g), \"{graph_prefix}\"))",
                "}",
                "ORDER BY ?service ?serviceTitle ?serviceConformsTo ?serviceEndpointUrl",
            ]
        )
        bindings = await self._execute_query(query)
        services: dict[str, dict[str, str | None]] = {}
        for row in bindings:
            service_uri = self._binding_value(row, "service")
            service_title = self._optional_binding_value(row, "serviceTitle")
            service_conforms_to = self._optional_binding_value(row, "serviceConformsTo")
            service_endpoint_url = self._optional_binding_value(row, "serviceEndpointUrl")
            if service_uri not in services:
                services[service_uri] = {
                    "title": service_title,
                    "conforms_to": service_conforms_to,
                    "endpoint_url": service_endpoint_url,
                }
                continue
            if services[service_uri]["title"] is None and service_title is not None:
                services[service_uri]["title"] = service_title
            if services[service_uri]["conforms_to"] is None and service_conforms_to is not None:
                services[service_uri]["conforms_to"] = service_conforms_to
            if services[service_uri]["endpoint_url"] is None and service_endpoint_url is not None:
                services[service_uri]["endpoint_url"] = service_endpoint_url
        return [
            ServiceSummary(
                uri=service_uri,
                title=service_data["title"],
                conformsTo=service_data["conforms_to"],
                endpointUrl=service_data["endpoint_url"],
            )
            for service_uri, service_data in sorted(services.items())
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
    def _optional_binding_value(row: dict[str, Any], field_name: str) -> str | None:
        field = row.get(field_name)
        if not field:
            return None
        return str(field["value"])

    @staticmethod
    def _escape_iri(value: str) -> str:
        return value.replace(">", "%3E")

    @staticmethod
    def _escape_sparql_literal(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')