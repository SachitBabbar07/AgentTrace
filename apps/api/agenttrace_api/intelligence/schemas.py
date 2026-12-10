import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

Metric = Literal[
    "groundedness", "exact_match", "similarity", "json_schema", "contains", "human", "judge"
]
Provider = Literal["local", "openai", "anthropic", "gemini", "ollama"]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(max_length=12_000)]
Context = Annotated[list[Text], Field(max_length=20)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class EvaluationInput(InputModel):
    metric: Metric
    output: Text | None = None
    reference: Text | None = None
    context: Context = Field(default_factory=list)
    json_schema: dict[str, JsonValue] | None = Field(None, alias="schema")
    criterion: Text | None = None
    score: float | None = Field(None, ge=0, le=1)
    trace_id: Identifier | None = None
    send_to_provider: bool = False
    model: Label | None = None
    provider: Provider = "openai"


class DatasetItem(InputModel):
    input: JsonValue
    expected_output: JsonValue = None
    context: Context = Field(default_factory=list)

    @model_validator(mode="after")
    def limit_payload(self):
        if len(json.dumps(self.model_dump(mode="json"), ensure_ascii=False).encode()) > 24_000:
            raise ValueError("A dataset row exceeds 24 KB.")
        return self


class DatasetContent(InputModel):
    items: list[DatasetItem] = Field(min_length=1, max_length=100)


class DatasetInput(DatasetContent):
    name: Label
    description: Annotated[str, StringConstraints(max_length=1000)] = ""


class DatasetImport(InputModel):
    name: Label
    format: Literal["csv", "json"]
    content: str = Field(min_length=1, max_length=500_000)


class PromptContent(InputModel):
    template: str = Field(min_length=1, max_length=12_000)


class PromptInput(PromptContent):
    name: Label
    description: Annotated[str, StringConstraints(max_length=1000)] = ""


class PromptPublish(InputModel):
    version: int = Field(ge=1)
    environment: Label


class PromptRender(InputModel):
    version: int | None = Field(None, ge=1)
    environment: Label | None = None
    variables: dict[str, JsonValue] = Field(default_factory=dict, max_length=50)

    @model_validator(mode="after")
    def one_selector(self):
        if self.version is not None and self.environment is not None:
            raise ValueError("Choose a version or an environment.")
        return self


class Variant(InputModel):
    provider: Provider
    model: Label


class PlaygroundInput(InputModel):
    prompt: Text = Field(min_length=1)
    system_prompt: Text = ""
    temperature: float = Field(0, ge=0, le=1)
    variants: list[Variant] = Field(min_length=1, max_length=3)
    send_to_provider: bool = False
    evaluation_metric: Literal["groundedness", "exact_match", "similarity"] | None = None
    reference: Text | None = None
    context: Context = Field(default_factory=list)


class ExperimentInput(InputModel):
    name: Label
    dataset_id: Identifier
    dataset_version: int | None = Field(None, ge=1)
    metric: Literal["groundedness", "exact_match", "similarity", "contains"]
    provider: Provider = "local"
    model: Label = "extractive"
    prompt_id: Identifier | None = None
    prompt_version: int | None = Field(None, ge=1)
    send_to_provider: bool = False
    temperature: float = Field(0, ge=0, le=1)


class AlertRuleInput(InputModel):
    name: Label
    metric: Literal[
        "error_rate",
        "avg_latency_ms",
        "total_tokens",
        "cost_usd",
        "security_signals",
        "evaluation_score",
    ]
    threshold: float = Field(ge=0, le=1e15)
    cooldown_minutes: int = Field(60, ge=1, le=10_080)
    severity: Literal["low", "medium", "high"] = "medium"

    @model_validator(mode="after")
    def validate_fraction(self):
        if self.metric in {"error_rate", "evaluation_score"} and self.threshold > 1:
            raise ValueError("The threshold for a fraction must be between zero and one.")
        return self
