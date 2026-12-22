"""Request bodies accepted by the API."""

from pydantic import BaseModel, Field, field_validator

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Credentials(BaseModel):
    email: str = Field(pattern=EMAIL_PATTERN, max_length=254)
    password: str = Field(min_length=10, max_length=200)


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=2000)


class DomainIn(BaseModel):
    hostname: str = Field(min_length=1, max_length=253)
    port: int = Field(0, ge=0, le=65535)
    attested: bool

    @field_validator("hostname")
    @classmethod
    def clean(cls, value: str) -> str:
        import re

        value = value.strip().lower().rstrip(".")
        if not re.fullmatch(r"(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)*|\[?[0-9a-f:]+\]?", value) or value in ("*", "*.com"):
            raise ValueError("Enter a host name such as api.example.com, without scheme or path")
        if value.startswith("*.") and value.count(".") < 2:
            raise ValueError("Wildcards need at least a second-level domain")
        return value.strip("[]")


class BrowserStart(BaseModel):
    url: str = Field(max_length=2000)
    objective: str = Field("", max_length=1000)
    name: str = Field("", max_length=160)
    allow_writes: bool = False


class BrowserInput(BaseModel):
    type: str = Field(pattern="^(click|text|key|scroll|navigate|back|forward|reload)$")
    x: float = 0
    y: float = 0
    dx: float = 0
    dy: float = 0
    text: str = Field("", max_length=2000)
    key: str = Field("", max_length=30)
    url: str = Field("", max_length=2000)


class StepRequest(BaseModel):
    objective: str = Field(min_length=3, max_length=1000)
    provider: str
    model: str = ""


class StepApproval(BaseModel):
    action: str = Field(pattern="^(click|type|navigate)$")
    index: int | None = None
    text: str = Field("", max_length=500)
    url: str = Field("", max_length=2000)


class HarImport(BaseModel):
    name: str = Field("Imported HAR", max_length=160)
    har: dict


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: int | None = None
    provider: str = "builtin"
    model: str = Field("", max_length=100)


class SDKIn(BaseModel):
    language: str
    host: str | None = None


class SpecIn(BaseModel):
    title: str = Field("", max_length=200)


class SpecUpdate(BaseModel):
    content: str = Field(max_length=5_000_000)


class PlaygroundRequest(BaseModel):
    method: str = Field(pattern="^(?i:GET|POST|PUT|PATCH|DELETE|OPTIONS|HEAD)$")
    url: str = Field(min_length=1, max_length=4000)
    query: list[tuple[str, str]] = []
    headers: list[tuple[str, str]] = []
    body: str | None = Field(None, max_length=1_000_000)
    auth: dict = {}
    assertions: list[dict] = Field([], max_length=50)


class SendIn(BaseModel):
    request: PlaygroundRequest
    confirm_destructive: bool = False
    request_id: str = Field("", max_length=64)
    saved_request_id: int | None = None


class SavedIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    collection: str = Field("Default", min_length=1, max_length=100)
    request: PlaygroundRequest


class VariableIn(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z_]\w{0,99}$")
    value: str = Field(max_length=8000)
    secret: bool = True


class ExportIn(BaseModel):
    request: PlaygroundRequest
    language: str


class CodeScanIn(BaseModel):
    filename: str = Field(max_length=200)
    content: str = Field(max_length=2_000_000)


class FindingUpdate(BaseModel):
    status: str = Field(pattern="^(open|resolved|ignored)$")


class SandboxIn(BaseModel):
    allow_network: bool = False
    approved: bool = False


class CompareIn(BaseModel):
    base_capture_id: int
    head_capture_id: int


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    nodes: list[dict] = Field([], max_length=50)
    edges: list[dict] = Field([], max_length=100)
    interval_minutes: int = Field(0, ge=0, le=43200)


class DecisionIn(BaseModel):
    approve: bool


class PublishIn(BaseModel):
    repo: str
    visibility: str = "private"
    description: str = ""
    message: str = "Add generated API client"
    tag: str = ""
    approved: bool = False


class SettingsIn(BaseModel):
    ai_provider: str | None = None
    ai_model: str | None = Field(None, max_length=100)
    local_only: bool | None = None
    retention_days: int | None = Field(None, ge=0, le=3650)
