# Capital diagnostics | experimental, read-only

FLOP Inventory Bridge separates finalized cash-flow evidence from prospective budget references. All monetary values ending in planck are decimal strings, with 10^18 planck per FLOP. Null means the input cannot establish the value. A quoted fee, a gross balance withdrawal, a fee-return credit, a charged fee and a session principal are different quantities.

## Historical example

Run the fixed-block fixture on Windows or Linux with Python 3.12. It works offline, requires no wallet, and writes JSON to standard output.

    python -m reliability_lab.capital_diagnostic historical --wallet-planck 250000000000000000000 --sessions 2

Use py -3.12 on Windows or python3 on Linux if python is unavailable. For another transaction, supply a normalized flop-capital-history-v1 evidence record using --input and the fixture as the format example. A historical input should contain execution-parent RPC components, typed dispatch identifiers, a unique fee event, same-dispatch balance events filtered by the fee payer, and separately sourced principal and account observations. The offline command checks the supplied quantities and consistency. It relies on the evidence producer to verify finality, version, provenance and event attribution. Missing or multiple candidate balance events suppress the gross fee reserve. A same-dispatch credit can count toward the fee-return example only after reconciliation with the charged fee.

At block 879317, extrinsic 2, the inclusion-fee quote was 344.967166065216874340 FLOP. The actual withdrawal was 345.641166065216874340 FLOP after including the 0.674 FLOP signed tip. A same-dispatch credit of 344.955166065216874340 FLOP left a net charge of 0.686 FLOP. The non-tip charge, 0.012 FLOP, matches the execution-parent SessionEvidenceInclusionFeeCap. The RPC quote components were 0.000522445 base fee, 0.000000000930 length fee, and 344.966643619286874340 adjusted weight fee. The raw fee-details response omitted the tip field. Extrinsic 3 reconciles identically except for its length fee. [Issue #2931](https://github.com/flop-labs/network/issues/2931)

The decoded System success-event weight equals the queried weight plus the Normal-class base extrinsic weight. The fixture records boundary balances and leaves the exact admission threshold and separately verified principal deposit unknown. A 250 FLOP scenario falls 95.641166065216874340 FLOP short of the observed gross **fee-only** reservation for extrinsic 2. Two exclusive occurrences of that historical fee would reserve approximately 691.282 FLOP, before any other fees, principal, balance holds or recovery amount. It is a reference for that chosen cash-flow scenario. It does not establish rejection conditions for other wallets.

### Refresh the witness through the official archival RPC

From the repository root with Node.js 24 and the existing locked dependency project, run:

    npm ci --prefix flop-node-deps --ignore-scripts
    node reliability_lab/fixtures/reproduce-capital-879317.cjs flop-node-deps

To reuse the resulting JSON, save the output as a local file (UTF-8 recommended) and pass it to the historical command with --input. This optional helper checks the known Genesis and hashes, the reported finalized height, SCALE metadata, signed tip, event phase and payer. Only already-finalized public transaction bytes are sent to the quote methods. The offline fixture remains usable if archival reads are unavailable. Head claims and account storage are read from the official RPC; independent consensus and storage-trie proofs are outside this helper.

## Current offer budget reference

    python -m reliability_lab.capital_diagnostic offer --sessions 2

This uses the existing offline Session Preflight assumptions. Use --input with JSON from the existing preflight command to inspect a saved reference. For a fresh, signed-offer reference without any wallet key, run:

    python -m reliability_lab.capital_diagnostic offer-live --request REQUEST.json --node NODE --node-project flop-node-deps/package.json --official-cli OFFICIAL_CLI --spend-planck 500000000000000000

Use the existing connector guide for the request structure and the pinned CLI path. The live command checks the signed offer, expiry, Runtime and chain scope through Session Preflight, then attaches current official fee references where available. Miner fees, admission checks, most pending account effects and actual payment are independent fields. If either branch lacks fee input, the corresponding full reference and shortfall are unknown. Parallel scenarios multiply separate no-reuse reserves for each party. They do not estimate scheduling capacity. Supported Runtime behavior depends on the existing pinned preflight. A different Runtime can leave the live reference unavailable. The historical mode can still read an evidence package for that Runtime.

Both modes have automatic_purchase and hard_all_in_cap_verified set to false. The optional network paths use HTTP POST as transport for read-only JSON-RPC. A zero shortfall means the selected reference inputs fit the supplied balance. The actual requested cap, other balance holds and unobserved fees still matter. No purchase, signing, transaction broadcasting, or wallet secret is needed. The validated Phase 13 forecast missed its 90% interval target, so this tool does not use it to authorize purchases. [Connector guide](connector-en.md)
