# FLOP Testnet connector for Japanese listing review

This review candidate accepts a local JSON listing, creates an exact reviewed Testnet request, reads signed offers and reference network fees, and verifies the financial facts in a historical or operator-submitted wallet transaction. The result is a draft for inventory staff. Deployment in a storefront and unattended payments are outside this connector. The selected integration is a file-based inventory workflow with a manual self-hosted n8n report importer. It covers operational review of used-product descriptions instead of duplicating chat or agent launchers.

| Existing surface | Role and evidence |
| --- | --- |
| FLOP CLI 0.11.0 and SDK 0.15.0 | The release exposes wallet funding and `session run --via offer`. The official signer-free `session offers` verifies the miner's signature, eligible offer fields and the nonce at finality. The SDK supports `beforeOpen` and guarded transcript flow. `--max-flop` is escrow, while opening, settlement and timeout fees are separately charged. [Signed offers and wallet route](https://docs.flop.network/docs/send-to-specific-miner) · [CLI registry](https://www.npmjs.com/package/@flop-labs/cli/v/0.11.0) · [SDK registry](https://www.npmjs.com/package/@flop-labs/sdk/v/0.15.0) |
| FLOP MCP, Codex and Claude Code | Hosted MCP is read-only Devnet. The official coding-agent launcher already covers wallet-paid coding workflows. [Package and MCP references](https://docs.flop.network/docs/sdk-references) · [Official coding-agent launcher](https://flop.finance/coding-agents/) |
| Hermes | The published CLI already ships Hermes wiring, including the direct wallet lane with per-completion and lifetime escrow. Network fees remain additional. [CLI registry](https://www.npmjs.com/package/@flop-labs/cli/v/0.11.0) |
| OpenClaw and LiteLLM | Both have OpenAI-compatible custom routes. A FLOP broker requires separate credentials and funding, and neither compatibility layer by itself establishes an owner-funded channel, total fee limit or finalized settlement. [OpenClaw custom providers](https://docs.openclaw.ai/gateway/config-tools/custom-providers) · [LiteLLM providers](https://docs.litellm.ai/docs/providers/) · [FLOP agent integration](https://docs.flop.network/docs/agent-integration) |
| Self-hosted n8n | The workflow imports one verified local result for review without enabling shell commands, configuring a wallet or exposing a payment API. The JSON workflow was schema-reviewed; this environment did not run an n8n host. [Read/write local files](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.readwritefile/) |

FLOP's FAQ discusses discretionary consideration for useful integrations. A research/demo artifact establishes no participation, demand, recognition, payout or Voucher. [Contributor FAQ](https://docs.flop.network/docs/technology-and-chain)

## Try the offline path

From the repository root with Python 3.12, use a new writable journal. The demo invokes the existing inventory fixtures and durable simulation. The listing format tests separately exercise the Phase 8 JSON output schema.

```powershell
python -m reliability_lab.phase8_connector demo --item camera-b --task listing-structure --operation local-demo --journal ./phase8-demo.sqlite
python -m pytest -q tests/test_phase8_connector.py
```

`SIMULATED_FINAL_NO_LIVE_EXECUTION` has zero real spend or Voucher. Reuse the operation ID only for identical input and settings. Simulated failures retain a hold and block further dispatches on that route until reviewed.

## Prepare one operator-reviewed request

Use `reliability_lab/fixtures/phase8-connector-item.json` as the input format. Publishable listing text only. The object contains `sku`, `title`, `public_listing` and the explicit boolean `content_approved_for_external_miner`. The SKU remains local. The short field extraction uses `model_number`, `condition` and `defects`, with null where the listing does not state a fact. The output checker rejects extra keys and claims that do not occur verbatim in the source. That check does not determine whether a true excerpt belongs in the right field or is misleading in context. A person reviews each draft.

```powershell
python -m reliability_lab.phase8_connector prepare --item item.json --request-id listing-001 --owner $Owner --miner $Miner --model-hash $ModelHash --precision 2 --escrow-planck 500000000000000000 --all-in-cap-planck 1000000000000000000 --output request.json
```

Use a dedicated trusted Node.js 22+ dependency directory. From a fresh directory, install pinned `@flop-labs/cli@0.11.0` and `@flop-labs/sdk@0.15.0` with `npm install --ignore-scripts --save-exact`. Preserve the package lock and use `npm ci --ignore-scripts` on retries. `--node-project` is the full path to that directory's `package.json`. `--cli-entry` is its `node_modules/@flop-labs/cli/dist/cli.js`. Both files are local operator-trusted components. The connector checks the npm CLI artifact's entry point by SHA-256 `06f3cd23553963d71e4f068585b66bdeb51bd35a462d72779d8cd31feddd3a83`.

```powershell
$Node = (Get-Command node).Source
python -m reliability_lab.phase8_connector preflight --request request.json --node $Node --node-project $NodeProject --cli-entry $CliEntry --quote-reference-fees --output preflight.json
```

Preflight pins official Testnet genesis, Runtime 1014047, the finalized offer/checkpoint hashes and the official mailbox. It returns matching signed offers and wallet headroom. The optional fee quote asks current finalized Runtime dispatch info about three **already-finalized public** example calls. It is a screening reference, which can reject a budget review but cannot authorize a purchase or bound future fees. It neither predicts fee payer incidence nor proves that the miner is reachable or eligible to serve the selected model. Use official endpoint verification as a separate step. A runtime mismatch fails closed. [Official chain identity](https://docs.flop.network/docs/official-links) · [Named miner preflight](https://docs.flop.network/docs/send-to-specific-miner)

On the live read check at height **899,760**, the pinned CLI returned two matching signed offers at 0.5 FLOP escrow. The opening, settlement and timeout reference fees were approximately 3.8125, 8.7180 and 5.1720 FLOP. The screening envelope including 0.5 FLOP escrow was **13.030429459949665063 FLOP**, above the 1 FLOP candidate budget. These quotes are for three historical call shapes at that head. Wallet spendability, exact fee handling and miner admission remain separate checks.

## Official paid handoff and receipt

The 0.11.0 command accepts a channel escrow limit. This release exposes no verified all-in enforceable fee cap for the named-miner CLI route, so the connector returns `MANUAL_REVIEW_WITHOUT_ENFORCEABLE_ALL_IN_CAP` and never invokes `session run`. The operator can review the approved request hash, independently obtain a supported fee bound for all legs, verify the named endpoint/admission and then use the official `session run --via offer` with the same miner, exact model hash, registry precision, escrow and `--max-tokens 256`. If the all-in bound is mandatory and unavailable, defer purchase. The released CLI may select another currently eligible offer for those terms; persist the accepted nonce from the open event. It passes the approved public prompt by command argument, which the host process table may expose. Keep the encrypted wallet and its password handler outside n8n, and use `--password-env` as documented. Do not enable any form of automatic retry for unknown submissions. [Official paid handoff](https://docs.flop.network/docs/send-to-specific-miner)

Save the CLI JSON separately. The connector accepts trusted-local pointers in this format, with concrete data from the public finalized explorer records.

```json
{
  "request_sha256": "fingerprint from request.json",
  "channel": "0x followed by 64 hex digits",
  "open": {"height": 123, "block_hash": "0x...", "tx_hash": "0x...", "extrinsic_index": 2},
  "terminal": {"height": 456, "block_hash": "0x...", "tx_hash": "0x...", "extrinsic_index": 3}
}
```

```powershell
python -m reliability_lab.phase8_connector reconcile --request request.json --evidence pointers.json --cli-result official-result.json --node $Node --node-project $NodeProject --output receipt.json
```

Reconciliation checks canonical finalized hashes, exact extrinsic position/phase, success, paid offer, owner, miner, model, escrow and terminal outcome. It reports each buyer-paid fee, the miner's payment or timeout principal refund, and an Agent Voucher when it occurs in the terminal dispatch. It requires a direct open and a supported direct settlement or timeout; unsupported fee shapes or runtime transitions fail closed. No automatic retry is enabled. Unavailable output can coexist with a verified expenditure. The chain proof cannot bind a local JSON draft cryptographically to the original input or independently verify its signing transcript. A full wallet ledger and eligibility decision remain separate.

The read-only historical smoke test independently matched blocks 850,025 → 851,034 for an existing offer-funded channel. The observed buyer opening fee was 5.730027183758965126 FLOP, the buyer paid zero in the terminal dispatch, and the terminal Agent Voucher amount was 0.5. This was a sample settlement belonging to an existing public channel, and did not run the test listing or incur any new payment. The connector returned `FINALIZED_CHAIN_SETTLEMENT_WITHOUT_OUTPUT`.

For n8n, import `connector-n8n-review.workflow.json`, set the exact local report path under a reviewed, restricted mount, and run the manual trigger. Keep untrusted users away from the report directory and keep the workflow manual. Inspect the payment state, the post-hoc cap flag and the proposed draft inside the last node. The importer has no signing, shell execution, automatic trigger or listing publishing. [n8n file access](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.readwritefile/) · [n8n shell node warning](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.executecommand/)
