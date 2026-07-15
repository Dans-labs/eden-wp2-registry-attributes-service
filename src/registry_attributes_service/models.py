from pydantic import BaseModel


class RepositorySummary(BaseModel):
    uri: str
    title: str | None = None


class ServiceSummary(BaseModel):
    uri: str
    title: str | None = None
    conformsTo: str | None = None
    endpointUrl: str | None = None


class RepositoryListResponse(BaseModel):
    repositories: list[RepositorySummary]


class RepositoryServicesResponse(BaseModel):
    repository_uri: str
    services: list[ServiceSummary]


class HealthResponse(BaseModel):
    status: str
    fuseki_available: bool