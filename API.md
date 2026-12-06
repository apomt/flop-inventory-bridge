# Inventory batch API v1

`POST http://127.0.0.1:8765/v1/jobs` uses `Content-Type: application/json` and `X-FLOP-Workflow: inventory-v1`. The service binds to loopback and rejects browser `Origin` headers. That header is a local routing marker. Use an isolated operator account or container for host-level access controls.

```json
{
  "schema": "flop-inventory-batch/v1",
  "job_id": "example-001",
  "mode": "inventory",
  "items": [{"id": "a", "description": "Nikon A100 中古カメラ。", "local_processing_approved": true}]
}
```

Requests have a 2 MB maximum. Inventory allows 1–100 items, descriptions up to 4,000 characters and unique identifiers. `local_benchmark` is operator-enabled, accepts up to 700 known task/field contracts per batch, and receives `id`, `task`, `prompt`, and `keys`; gold and extra fields are invalid. Results contain the request SHA-256, stable job ID, provider, item results and a human review marker. No wallet request or payment data can enter this endpoint. `automatic_purchase` remains false and chain spend is zero.

| Response | Meaning |
| --- | --- |
| 200 | Local results committed, or an identical stored job replayed. |
| 400 | Request failed validation. No partially completed receipt. |
| 409 | Same job ID belongs to different contents. |
| 503 | Local SQLite journal unavailable. Confirm the committed result before retrying. |

For an alternate provider, use the same ID and field contract and export ID-keyed predictions for the scorer. This API has no external HTTP dispatch function. Use the approved standalone CLI for chain-linked financial reports.

Brand, model and condition evidence spans are returned as Unicode code-point offsets in `evidence`. `review_reasons` lists uncertainty signals. The entire result always requires human review.
