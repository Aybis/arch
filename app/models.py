"""Pydantic data models for LLM settings, diagram specs, and generation outputs."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class LLMConfig(BaseModel):
    provider_format: Literal["openai", "anthropic"] = "openai"
    base_url: str = Field(..., min_length=1)
    api_key: str = ""
    use_server_key: bool = False
    model: str = Field(..., min_length=1)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=8192, ge=16, le=65536)
    anthropic_version: str = "2023-06-01"
    extra_headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=120, ge=5, le=600)


class IconSpec(BaseModel):
    key: str = Field(..., min_length=1)
    spec: str = Field(..., min_length=1)


class GroupSpec(BaseModel):
    id: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1)
    style: str = "ga"
    icon: str | None = None
    parent_id: str | None = None


class NodeSpec(BaseModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    role: str = ""
    icon: str = Field(..., min_length=1)
    group_id: str | None = None
    tile_style: str = "default"
    description: str = ""
    reason: str = ""
    row: int = 0
    col: int = 0


class EdgeSpec(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source: str = Field(..., alias="from", min_length=1)
    target: str = Field(..., alias="to", min_length=1)
    label: str = ""
    kind: Literal["primary", "internal", "dev", "aws"] = "primary"
    dashed: bool = False


class DiagramSpec(BaseModel):
    title: str = Field(..., min_length=1)
    kicker: str = "architecture / horus"
    lede: str = ""
    lang: str = "en"
    show_canvas_legend: bool = True
    architecture_summary: str = ""
    key_flows: list[str] = Field(default_factory=list)
    business_summary: str = ""
    flow_reasons: list[str] = Field(default_factory=list)
    reasoning: str = ""
    change_notes: list[str] = Field(default_factory=list)
    icons: list[IconSpec] = Field(default_factory=list)
    groups: list[GroupSpec] = Field(default_factory=list)
    nodes: list[NodeSpec] = Field(..., min_length=1)
    edges: list[EdgeSpec] = Field(default_factory=list)


    @field_validator("change_notes", "key_flows", "flow_reasons", mode="before")
    @classmethod
    def _coerce_str_list(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, list):
            return [v if isinstance(v, str) else str(v) for v in value]
        return value

    @field_validator("reasoning", "business_summary", mode="before")
    @classmethod
    def _coerce_reasoning(cls, value):
        if value is None:
            return ""
        if isinstance(value, list):
            return " ".join(str(v) for v in value)
        return value if isinstance(value, str) else str(value)


class ReferenceImage(BaseModel):
    name: str = "reference.png"
    media_type: Literal["image/png", "image/jpeg", "image/webp", "image/gif"] = "image/png"
    data_base64: str = Field(..., min_length=4, max_length=15_000_000)

    @field_validator("data_base64")
    @classmethod
    def _strip_data_uri(cls, value: str) -> str:
        raw = (value or "").strip()
        if raw.startswith("data:") and ";base64," in raw:
            raw = raw.split(";base64,", 1)[1].strip()
        if not raw:
            raise ValueError("Reference image base64 data cannot be empty.")
        return raw


class SavedReference(BaseModel):
    name: str
    media_type: str
    url: str


class RevisionEntry(BaseModel):
    generation_id: str
    version: int
    prompt: str
    created_at: str
    reference_names: list[str] = Field(default_factory=list)


class GenerateRequest(BaseModel):
    prompt: str = ""
    llm: LLMConfig
    title_override: str | None = None
    lang: str = "en"
    show_canvas_legend: bool = True
    parent_generation_id: str | None = None
    regenerate_of: str | None = None
    base_spec: DiagramSpec | None = None
    reference_images: list[ReferenceImage] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _require_prompt_or_image(self) -> "GenerateRequest":
        if len((self.prompt or "").strip()) < 3 and not self.reference_images:
            raise ValueError(
                "Provide either a prompt (at least 3 characters) or at least 1 reference image."
            )
        return self


class RerenderRequest(BaseModel):
    spec: DiagramSpec
    source_generation_id: str | None = None


class ExplainRequest(BaseModel):
    llm: LLMConfig


class TestLLMRequest(BaseModel):
    llm: LLMConfig


class GenerationFile(BaseModel):
    name: str
    format: str
    size_bytes: int
    url: str
    download_url: str


class VersionDiff(BaseModel):
    from_id: str
    from_version: int
    to_id: str
    to_version: int
    headline: str
    nodes_added: list[str] = Field(default_factory=list)
    nodes_removed: list[str] = Field(default_factory=list)
    nodes_modified: list[str] = Field(default_factory=list)
    groups_added: list[str] = Field(default_factory=list)
    groups_removed: list[str] = Field(default_factory=list)
    groups_modified: list[str] = Field(default_factory=list)
    edges_added: list[str] = Field(default_factory=list)
    edges_removed: list[str] = Field(default_factory=list)
    edges_modified: list[str] = Field(default_factory=list)
    metadata_changes: list[str] = Field(default_factory=list)


class GenerationRecord(BaseModel):
    id: str
    created_at: str
    title: str
    prompt: str
    provider_format: str
    model: str
    base_url: str
    parent_id: str | None = None
    root_id: str | None = None
    version: int = 1
    conversation_history: list[RevisionEntry] = Field(default_factory=list)
    reference_images: list[SavedReference] = Field(default_factory=list)
    diff_from_parent: VersionDiff | None = None
    warnings: list[str] = Field(default_factory=list)
    files: list[GenerationFile] = Field(default_factory=list)
    bundle_zip_url: str
    markdown: str
    spec: DiagramSpec
