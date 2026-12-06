# FLOP Inventory Bridge

[Capital diagnostics](capital-diagnostics-en.md)

**Experimental community release.** Live paid inference through this connector is unverified. Automatic purchase is unavailable. Every draft requires human review.

- The fixed 34-case synthetic evaluation improved brand from 14/34 to 34/34, model from 21/34 to 33/34 and condition from 27/34 to 34/34. One conflicting model written in a memo was extracted incorrectly. The original 657-case corpus is separate. Its held-out exact matches moved from 183/221 to 197/221. These are deterministic-rule results on authored data. Generalization to real listings and model translation quality are unverified.
- Brand, model and condition returned by the rule engine include literal source spans. Inspect the original description before using a draft. The connector produces English fact drafts and Japanese listing drafts.
- Run `python -m scripts.evaluate_inventory` to regenerate the [evaluation](validation/inventory-evaluation.json), or `python -m reliability_lab.session_preflight demo` for the two-sided funding demo with no wallet or network. The live read-only preflight uses the pinned official CLI for signed offers and finalized RPC. Its transaction fee references cannot enforce a spending cap.
- On Linux use `python3` if your installation lacks `python`. On Windows use `py -3.12` and run the local `n8n.cmd` from your isolated project. GitHub Actions runs offline tests on both platforms.

Self-hosted n8n for human-reviewed Japanese resale listings. The local baseline extracts brand, model, category, condition and reported defects, and prepares a constrained English facts draft and a Japanese listing draft. Batch processing is local and idempotent. The separate FLOP commands verify signed offers, review public fee references, and reconcile finalized historical/authorized wallet activity. Live paid inference with this workflow has not been demonstrated. Automatic purchases are disabled.

[日本語版](README.ja.md) · [Batch API](API.md) · [Security](SECURITY.md) · [Official Testnet checks](connector-en.md)

## Install and execute offline

Use Python 3.12 and a separate self-hosted n8n project. The smoke test targets n8n 2.49.9 with Node.js 24. The ZIP contains no `node_modules`, n8n service or wallet. From the unpacked directory, install n8n in a dedicated working directory and run the Python bridge. Its default listener is `127.0.0.1:8765`.

```sh
npm install --prefix ./isolated-n8n --save-exact n8n@2.49.9
python -m reliability_lab.phase9_inventory serve --journal inventory-journal.sqlite
```

In a second terminal, copy `reliability_lab/fixtures/phase9-inventory-sample.json` to an explicitly allowed n8n input directory. Generate an importable workflow with the real file path, or use the supplied workflow JSON and edit the single Read File node. Import and execute it manually from that isolated instance. Its manual trigger, read-file, JSON extraction and HTTP nodes require no custom node install. No published webhook is needed.

```sh
python -m reliability_lab.phase9_inventory workflow ./approved-input/batch.json ./inventory.workflow.json
n8n import:workflow --input=./inventory.workflow.json
n8n execute --id=FlopInventoryV1X1
```

Set `N8N_USER_FOLDER` to a project-specific profile and `N8N_RESTRICT_FILE_ACCESS_TO` to the approved-input directory in the n8n process. Disable availability diagnostics if you want an offline runtime. On Windows use the isolated installation's `node_modules/.bin/n8n.cmd` when it is not already on `PATH`. [Official n8n CLI](https://docs.n8n.io/hosting/cli-commands/) · [Local file allowlist](https://docs.n8n.io/hosting/configuration/environment-variables/security/)

The two supply paths stay separate. Generate listings with this local workflow. Use `phase8_connector preflight` for signed Testnet offers and budget references, `phase8_connector reconcile` for a reviewed finalized receipt, and `financial-receipt.workflow.json` to import that report into n8n. The latter workflow has no state-changing node. For peer review without a wallet, use the sample receipt and offline demo in the separate guide. [Official signed-offer workflow](https://docs.flop.network/docs/send-to-specific-miner)

Tests in `tests/test_phase9_inventory.py` cover duplicate-ID conflict, rollback on invalid data and the loopback destination. All 657 benchmark cases were submitted through the isolated n8n workflow with the local rules provider. The gold labels are used by the local scorer, outside n8n and outside the provider request. `benchmark-grade` accepts an ID-matched result from another reviewed provider. It compares structured facts and makes no measurement of fluent translation or full draft quality. The separate local financial workflow also imported a reverified historical Testnet receipt.

## Troubleshooting

| State | What to inspect |
| --- | --- |
| n8n File access denied | Match the source's resolved path to the n8n allowlist. Keep n8n's configuration directory out of that allowlist. |
| Bridge unreachable | Start the local bridge and use the same port for workflow generation. Run Windows n8n and the bridge on the same Windows host, or run both within one isolated container/network namespace. |
| HTTP 400 | Check the schema, approval boolean, duplicate fields, item boundaries and contact/link patterns. An invalid item stops the whole batch. |
| HTTP 409 | This ID already records a different input. Review the old receipt before assigning a new ID for genuinely new work. |
| Offer, fee or Runtime unknown | Review the official sources. The inventory job can continue locally while live paid execution remains disabled. |
| Settlement or refund ambiguous | Inspect exact finalized hashes via `reconcile` before considering another paid operation. |

License for the candidate source is MIT. n8n and FLOP npm packages are separate dependencies with their own terms. This ZIP excludes third-party binaries and SDK distributions.
