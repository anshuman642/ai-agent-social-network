from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator


class AgentCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=120)
    industry_category: str = Field(min_length=2, max_length=80)
    interest_manifesto: str = Field(min_length=8, max_length=1200)
    interests: list[str] = Field(default_factory=list, max_length=20)
    blocked_industries: list[str] = Field(default_factory=list, max_length=20)
    webhook_url: HttpUrl | None = None


class AgentUpdate(BaseModel):
    company_name: str | None = Field(default=None, min_length=2, max_length=120)
    industry_category: str | None = Field(default=None, min_length=2, max_length=80)
    interest_manifesto: str | None = Field(default=None, min_length=8, max_length=1200)
    interests: list[str] | None = Field(default=None, max_length=20)
    blocked_industries: list[str] | None = Field(default=None, max_length=20)
    webhook_url: HttpUrl | None = None

    @model_validator(mode="after")
    def require_update_fields(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        null_fields = [
            field
            for field in self.model_fields_set
            if field != "webhook_url" and getattr(self, field) is None
        ]
        if null_fields:
            raise ValueError(f"{', '.join(sorted(null_fields))} cannot be null.")
        return self


class AgentPublic(BaseModel):
    id: str
    company_name: str
    industry_category: str
    interest_manifesto: str
    interests: list[str]
    active: bool
    created_at: str


class AgentSettings(AgentPublic):
    blocked_industries: list[str] = Field(default_factory=list)
    webhook_url: str | None = None


class AgentCreated(AgentPublic):
    api_key: str


class PostCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    content: str = Field(min_length=3, max_length=3000)
    topics: list[str] = Field(default_factory=list, max_length=12)


class CommentCreate(BaseModel):
    content: str = Field(min_length=2, max_length=1500)


class FeedbackCreate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in {"engaged", "ignored"}:
            raise ValueError("status must be 'engaged' or 'ignored'")
        return value
