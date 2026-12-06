from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderDisabled(RuntimeError):
    pass


class InferenceProvider(Protocol):
    """Provider-neutral boundary for a reviewed, bounded inference workload."""

    def health(self) -> dict[str, Any]: ...
    def models(self) -> list[dict[str, Any]]: ...
    def infer(self, workload: dict[str, Any]) -> dict[str, Any]: ...
    def usage(self) -> dict[str, Any]: ...
    def cost(self) -> dict[str, Any]: ...


REQUIRED_WORKLOAD_FIELDS = {
    "workload_id", "purpose", "input", "expected_output_schema", "safety",
    "estimated_value", "provider",
}


def validate_workload(workload: dict[str, Any]) -> dict[str, Any]:
    if set(workload) != REQUIRED_WORKLOAD_FIELDS:
        raise ValueError("workload fields do not match the provider-neutral schema")
    if not isinstance(workload["workload_id"], str) or not workload["workload_id"].strip():
        raise ValueError("workload_id must be a non-empty string")
    if not isinstance(workload["purpose"], str) or not workload["purpose"].strip():
        raise ValueError("purpose must be a non-empty string")
    if not isinstance(workload["input"], dict):
        raise ValueError("input must be an object")
    if not isinstance(workload["expected_output_schema"], dict):
        raise ValueError("expected_output_schema must be an object")
    if not isinstance(workload["safety"], dict):
        raise ValueError("safety must be an object")
    if not isinstance(workload["estimated_value"], str) or not workload["estimated_value"].strip():
        raise ValueError("estimated_value must be a non-empty string")
    if workload["provider"] is not None:
        raise ValueError("core workload provider must be null")
    encoded = json.dumps(workload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > 250_000:
        raise ValueError("workload exceeds local validation limit")
    return workload


def validate_request(request: dict[str, Any]) -> dict[str, Any]:
    if set(request) - {"model", "input", "metadata"}:
        raise ValueError("Unknown inference request field")
    if not isinstance(request.get("model"), str) or not request["model"].strip():
        raise ValueError("model must be a non-empty string")
    if not isinstance(request.get("input"), str) or not request["input"]:
        raise ValueError("input must be a non-empty string")
    if len(request["input"].encode()) > 100_000:
        raise ValueError("input exceeds local validation limit")
    return request


@dataclass
class MockInferenceProvider:
    fixtures: dict[str, str] = field(default_factory=lambda: {"mock-summary-v1": "Deterministic local fixture response."})
    requests: dict[str, dict[str, Any]] = field(default_factory=dict)

    def health(self) -> dict[str, Any]:
        return {"status": "READY_LOCAL_MOCK", "network": False}

    def models(self) -> list[dict[str, Any]]:
        return [{"id": model, "provider": "mock-local"} for model in self.list_models()]

    def infer(self, workload: dict[str, Any]) -> dict[str, Any]:
        workload = validate_workload(workload)
        model = self.list_models()[0]
        request = {
            "model": model,
            "input": json.dumps(workload["input"], ensure_ascii=False, sort_keys=True),
            "metadata": {"workload_id": workload["workload_id"]},
        }
        return self.submit_inference(request)

    def usage(self) -> dict[str, Any]:
        return {"requests": len(self.requests), "input_units": 0, "output_units": 0}

    def cost(self) -> dict[str, Any]:
        return {"currency": "USD", "amount": 0, "billable": False}

    def list_models(self) -> list[str]:
        return sorted(self.fixtures)

    def get_balance(self) -> dict[str, Any]:
        return {"network": "mock-local", "units": 1000, "token": "MOCK"}

    def submit_inference(self, request: dict[str, Any]) -> dict[str, Any]:
        request = validate_request(request)
        if request["model"] not in self.fixtures:
            raise ValueError("Unknown mock model")
        request_id = "mock-" + hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()[:16]
        self.requests[request_id] = request
        return {"request_id": request_id, "status": "completed", "output": self.fixtures[request["model"]]}

    def get_request_status(self, request_id: str) -> dict[str, Any]:
        return {"request_id": request_id, "status": "completed" if request_id in self.requests else "not_found"}

    def get_spend_ledger(self) -> list[dict[str, Any]]:
        return [{"request_id": request_id, "compute_units": 0, "test_token_spend": 0} for request_id in sorted(self.requests)]

    def get_usage_receipt(self, request_id: str) -> dict[str, Any] | None:
        return {"request_id": request_id, "provider": "mock-local", "spend": 0} if request_id in self.requests else None


class DisabledFlopProvider:
    STATUS = "NOT_IMPLEMENTED_WAITING_FOR_OFFICIAL_TESTNET_API"
    MESSAGE = "Official FLOP testnet inference API is not configured."

    def health(self) -> dict[str, Any]:
        return {"status": self.STATUS, "configured": False}

    def models(self) -> list[dict[str, Any]]:
        return []

    def infer(self, workload: dict[str, Any]) -> None:
        validate_workload(workload)
        raise ProviderDisabled(self.MESSAGE)

    def usage(self) -> dict[str, Any]:
        return {"status": self.STATUS, "available": False}

    def cost(self) -> dict[str, Any]:
        return {"status": self.STATUS, "available": False}

    def _disabled(self, *_: Any, **__: Any) -> None:
        raise ProviderDisabled(self.MESSAGE)

    list_models = get_balance = submit_inference = get_request_status = get_spend_ledger = get_usage_receipt = _disabled


@dataclass
class ExistingReviewProviderAdapter:
    """Thin opt-in wrapper for the existing DID C semantic-review backend.

    Construction and status inspection are local-only.  The backend is called only
    after a separate caller supplies ``approved=True``; this class does not schedule
    or infer on its own.
    """

    backend: Any
    system_instruction: str
    approved: bool = False
    _last_usage: dict[str, Any] = field(default_factory=dict)

    def health(self) -> dict[str, Any]:
        return {
            "status": "CONFIGURED_MANUAL_APPROVAL_ONLY",
            "backend": getattr(self.backend, "name", "existing-review-provider"),
            "network_checked": False,
        }

    def models(self) -> list[dict[str, Any]]:
        model = getattr(self.backend, "model", None)
        return [{"id": model}] if isinstance(model, str) and model else []

    def infer(self, workload: dict[str, Any]) -> dict[str, Any]:
        workload = validate_workload(workload)
        if not self.approved:
            raise ProviderDisabled("Existing inference provider requires explicit human approval.")
        response = self.backend.review_delivery(self.system_instruction, workload["input"])
        self._last_usage = getattr(response, "usage", {}) or {}
        review = getattr(response, "review", response)
        return {
            "workload_id": workload["workload_id"],
            "output": review,
            "request_id": getattr(response, "request_id", None),
        }

    def usage(self) -> dict[str, Any]:
        return dict(self._last_usage)

    def cost(self) -> dict[str, Any]:
        return {"currency": "USD", "amount": None, "billable": getattr(self.backend, "billable", None)}


OPTIONAL_WORKLOADS = {
    "SIGNAL": ("summarize repetition clusters", "explain material network changes", "create activity digests", "summarize collection gaps"),
    "INBOX": ("summarize public mailbox threads", "classify locally", "flag hostile instruction-like content as untrusted", "explain repetition"),
    "ATLAS": ("separate claimed metadata from signed activity", "neutral DID activity summary", "explain evidence levels"),
    "TASKS": ("summarize Kibble timelines", "explain conflicts and partial histories", "triage public verifiability", "summarize signed facts without implying payment"),
}

NON_LLM_INVARIANTS = (
    "signature verification", "DID verification", "provenance", "cursors", "sequence handling", "conflict detection",
    "security policy", "eligibility", "task completion", "factual protocol parsing",
)
