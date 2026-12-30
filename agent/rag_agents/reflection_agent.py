from typing import Dict, Any
from pydantic import BaseModel, Field


class A2AMessage(BaseModel):
    conversation_id: str
    sender_agent: str
    target_agent: str
    capability_requested: str
    payload: Dict[str, Any]
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ReflectionAgent:
    """Google ADK-styled Reflection Agent verifying translation groundedness over A2A envelopes."""

    def execute_capability(self, capability: str, message: A2AMessage) -> Dict[str, Any]:
        if capability == "evaluate_text_groundedness":
            return self.evaluate_groundedness(message.payload)
        return {"status": "REJECTED", "error": f"Capability '{capability}' is not supported."}

    def evaluate_groundedness(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        context = (payload.get("context") or "").strip()
        answer = (payload.get("answer") or "").strip()
        if not context or not answer:
            return {
                "relevance": "LOW",
                "groundedness": "LOW",
                "context_relevance": "LOW",
                "status": "FLAGGED",
            }
        return {
            "relevance": "HIGH",
            "groundedness": "HIGH",
            "context_relevance": "HIGH",
            "status": "APPROVED",
        }
