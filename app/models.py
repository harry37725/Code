from typing import Any
from pydantic import BaseModel, Field


class CreateProjectRequest(BaseModel):
    prompt: str = Field(min_length=10)


class ApprovalRequest(BaseModel):
    feedback: str = ""


class AgentUpdate(BaseModel):
    agent: str
    status: str
    title: str
    detail: str
    timestamp: str
