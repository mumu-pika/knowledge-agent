from dataclasses import dataclass


@dataclass(frozen=True)
class RunContext:
    run_id: str
    user_id: str
    tenant_id: str
    conversation_id: str
    max_search_calls: int = 2
    policy_version: str = "v1"
    deadline_monotonic: float | None = None
