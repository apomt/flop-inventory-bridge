# Security and operational boundaries

- Use a local trusted account, a closed n8n profile and a directory containing only approved listings. No public webhook, credentials, command node, task runner code node, storefront update or wallet operation is required by the workflows.
- Product text stays local on this path. Pattern filtering reduces accidental contact details and links. It cannot identify every personal name or address. Review text and drafts before sending an approved prompt to a miner or posting a listing.
- Stable job IDs and payload digests enforce one SQLite result per payload. Duplicate fields, unsupported modes, job conflicts and failed writes stop the workflow. Expired or unknown chain state and a Runtime change stop the separate signed-offer/receipt path.
- The 0.5 FLOP escrow and an advertised balance cannot guarantee payment of opening, settlement and timeout fees. The official CLI's escrow cap is not an all-in cap. The workflow has no purchase switch. Network settlement is checked separately against finalized events and transaction indices. Historical receipts and mock results remain separate from live work.
- The benchmark is not a live-host security audit and the included fixture labels do not establish performance on new sellers' listings. Maintain your n8n release and follow its license and security guidance.
