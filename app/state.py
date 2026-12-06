from typing import Annotated, Any, TypedDict
from operator import add


class ProjectState(TypedDict, total=False):
    project_id: str
    user_request: str
    generation_mode: str
    llm_status: str
    requirements: dict[str, Any]
    architecture: dict[str, Any]
    task_plan: list[dict[str, Any]]
    developer_results: Annotated[list[dict[str, Any]], add]
    test_results: dict[str, Any]
    debug_results: Annotated[list[dict[str, Any]], add]
    review_results: dict[str, Any]
    documentation: dict[str, Any]
    quality_gate: dict[str, Any]
    updates: Annotated[list[dict[str, Any]], add]
    current_stage: str
    retry_count: int
    debug_attempts_applied: int
    approval_status: str
    approval_feedback: str
    errors: Annotated[list[str], add]
