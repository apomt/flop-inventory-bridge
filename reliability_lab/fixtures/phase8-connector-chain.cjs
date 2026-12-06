"use strict";

const fs = require("node:fs");
const { createRequire } = require("node:module");
const { resolve } = require("node:path");

const RPC = "https://testnet.flop.network/";
const GENESIS = "0x918abd58fb16306b30ef3886514cfaebffecb4de43e82b6f8ec4795c43cfd800";
const ASSET_AGENT = "0x9eeb574d95c5fec6786b691f65a4b78ca519c5241883113a15418f44f7f076ee";
const RUNTIME = 1014047;
const HASH = /^0x[0-9a-f]{64}$/u;
const FEE_REFERENCES = [
  { path: "open", height: 850025, method: "openChannelWithProfiledOffer",
    tx: "0x2f454a43209209b247b6000bd8650a1cb0a4932e82243b90b159b597ba3a4ad0" },
  { path: "settle", height: 851034, method: "settle",
    tx: "0x43a935d8c4e1d13c8846c46caa59e4221fdf3afdfcb0a8fd7aa718f4623e47f2" },
  { path: "timeout", height: 746992, method: "timeout",
    tx: "0x06ef267fad89cfdf81b7bf6969f32bb6e5f924da13dd701ab93dc0576e24fa5d" },
];

function assert(condition, code) {
  if (!condition) throw new Error(code);
}

function findOne(events, section, method) {
  const matches = events.filter(event => event.section === section && event.method === method);
  assert(matches.length === 1, "unexpected_event_count");
  return matches[0].data;
}

async function viewTransaction(api, record, finalizedHeight) {
  const { height, block_hash, tx_hash, extrinsic_index } = record;
  assert(Number.isSafeInteger(height) && height > 0 && height <= finalizedHeight && HASH.test(block_hash) &&
    HASH.test(tx_hash) && Number.isSafeInteger(extrinsic_index) && extrinsic_index >= 0, "invalid_evidence_pointer");
  const canonical = await api.rpc.chain.getBlockHash(height);
  assert(canonical.toHex() === block_hash, "outside_finalized_chain");
  const [bundle, historical] = await Promise.all([api.rpc.chain.getBlock(canonical), api.at(canonical)]);
  const prior = await api.rpc.state.getRuntimeVersion(bundle.block.header.parentHash);
  assert(prior.specVersion.toNumber() === RUNTIME && historical.runtimeVersion.specVersion.toNumber() === RUNTIME,
    "unreviewed_runtime_or_upgrade_boundary");
  const extrinsic = bundle.block.extrinsics[extrinsic_index];
  assert(extrinsic?.hash.toHex() === tx_hash, "extrinsic_hash_mismatch");
  const phased = await historical.query.system.events();
  const events = phased.filter(({ phase }) => phase.isApplyExtrinsic && phase.asApplyExtrinsic.toNumber() === extrinsic_index)
    .map(({ event }) => event);
  findOne(events, "system", "ExtrinsicSuccess");
  assert(!events.some(event => event.section === "system" && event.method === "ExtrinsicFailed"), "failed_extrinsic");
  return { events, extrinsic, height, extrinsic_index };
}

async function referenceFees(api, state, top, height) {
  const quotes = {};
  for (const reference of FEE_REFERENCES) {
    assert(reference.height <= height, "fee_reference_is_not_finalized");
    const blockHash = await api.rpc.chain.getBlockHash(reference.height);
    const previous = await api.rpc.chain.getBlock(blockHash);
    const sample = previous.block.extrinsics.find(ext => ext.hash.toHex() === reference.tx);
    assert(sample && sample.isSigned, "missing_public_fee_reference");
    const currentCodec = state.registry.createType("Extrinsic", sample.toHex());
    assert(currentCodec.method.section === "computeChannel" && currentCodec.method.method === reference.method,
      "public_fee_reference_no_longer_compatible");
    const length = Buffer.alloc(4);
    length.writeUInt32LE(sample.encodedLength);
    // Only already-finalized public sample bytes go back to this read-only state API.
    const info = await api.rpc.state.call("TransactionPaymentApi_query_info", sample.toHex() + length.toString("hex"), top);
    const fee = state.registry.createType("RuntimeDispatchInfo", info.toHex()).partialFee.toString();
    quotes[reference.path] = { public_height: reference.height, public_extrinsic: reference.tx,
      quoted_network_fee_planck: fee };
  }
  return quotes;
}

async function main() {
  const dependency = createRequire(resolve(process.argv[2]));
  const { ApiPromise, HttpProvider } = dependency("@polkadot/api");
  const { decodeAddress } = dependency("@polkadot/util-crypto");
  const { u8aToHex } = dependency("@polkadot/util");
  const pubkey = address => u8aToHex(decodeAddress(address.toString()));
  const input = JSON.parse(fs.readFileSync(0, "utf8"));
  const req = input.request;
  assert(req.network === "testnet" && req.genesis === GENESIS && req.approved_runtime === RUNTIME &&
    HASH.test(req.model_hash) && pubkey(req.wallet) !== pubkey(req.miner), "unexpected_route");
  const api = await ApiPromise.create({ provider: new HttpProvider(RPC, 12_000), noInitWarn: true, throwOnConnect: true });
  try {
    assert(api.genesisHash.toHex() === GENESIS, "unexpected_genesis");
    const top = await api.rpc.chain.getFinalizedHead();
    const [header, state] = await Promise.all([api.rpc.chain.getHeader(top), api.at(top)]);
    const runtime = state.runtimeVersion.specVersion.toNumber();
    const height = header.number.toNumber();
    assert(runtime === RUNTIME, "unreviewed_runtime");
    if (input.mode === "snapshot") {
      assert(/^(0|[1-9][0-9]{0,15})$/u.test(input.offer_height), "invalid_offer_height");
      const [account, miner, multiplier] = await Promise.all([
        state.query.system.account(req.wallet), state.query.system.account(req.miner),
        state.query.transactionPayment.nextFeeMultiplier(),
      ]);
      const offerBlock = await api.rpc.chain.getBlockHash(Number(input.offer_height));
      const references = input.quote_reference_fees === true ? await referenceFees(api, state, top, height) : null;
      const minimumBalance = state.consts.balances.existentialDeposit.toBigInt();
      const minerFrozen = miner.data.frozen.toBigInt();
      const minerFree = miner.data.free.toBigInt();
      const minerReserve = minerFrozen > minimumBalance ? minerFrozen : minimumBalance;
      console.log(JSON.stringify({ genesis: GENESIS, runtime, hash: top.toHex(), height: String(height),
        offer_block_hash: offerBlock.toHex(), wallet_key: pubkey(req.wallet), miner_key: pubkey(req.miner),
        free_planck: account.data.free.toString(), frozen_planck: account.data.frozen.toString(),
        minimum_balance_planck: minimumBalance.toString(), reference_fee_quotes: references,
        miner_spendable_planck: (minerFree > minerReserve ? minerFree - minerReserve : 0n).toString(),
        fee_multiplier_raw: multiplier.toString() }));
      return;
    }
    assert(input.mode === "reconcile" && input.evidence.request_sha256 === req.request_sha256 &&
      HASH.test(input.evidence.channel), "wrong_evidence_request");
    const pointed = input.evidence;
    const start = await viewTransaction(api, pointed.open, height);
    const end = await viewTransaction(api, pointed.terminal, height);
    assert(start.height < end.height || (start.height === end.height && start.extrinsic_index < end.extrinsic_index),
      "terminal_precedes_open");
    const openCall = start.extrinsic.method;
    assert(start.extrinsic.isSigned && pubkey(start.extrinsic.signer) === pubkey(req.wallet) &&
      openCall.section === "computeChannel" && ["openChannelWithOffer", "openChannelWithProfiledOffer"].includes(openCall.method),
    "open_does_not_use_owner_and_offer_only_route");
    const offer = openCall.args[0];
    const model = offer.get("model_hash") ?? offer.get("modelHash");
    assert(model?.toHex() === req.model_hash && offer.get("precision").toNumber() === req.precision, "offer_model_mismatch");
    const [openedChannel, owner, miner, escrow] = findOne(start.events, "computeChannel", "ChannelOpened");
    const [acceptedChannel, acceptingMiner, nonce] = findOne(start.events, "computeChannel", "OfferAccepted");
    assert(openedChannel.toHex() === pointed.channel && acceptedChannel.toHex() === pointed.channel &&
      pubkey(owner) === pubkey(req.wallet) && pubkey(miner) === pubkey(req.miner) && pubkey(acceptingMiner) === pubkey(req.miner) &&
      nonce.toString() === offer.get("nonce").toString(), "channel_payer_miner_or_nonce_mismatch");
    const [openFeeSigner, openFee] = findOne(start.events, "transactionPayment", "TransactionFeePaid");
    const [endFeeSigner, endFee] = findOne(end.events, "transactionPayment", "TransactionFeePaid");
    assert(pubkey(openFeeSigner) === pubkey(req.wallet), "opening_fee_payer_mismatch");
    const outcomes = end.events.filter(event => event.section === "computeChannel" &&
      ["Settled", "TimedOutRefunded"].includes(event.method));
    assert(outcomes.length === 1 && outcomes[0].data[0].toHex() === pointed.channel, "wrong_terminal_event");
    const outcome = outcomes[0];
    const isSettlement = outcome.method === "Settled";
    assert(end.extrinsic.isSigned && end.extrinsic.method.section === "computeChannel" &&
      end.extrinsic.method.method === (isSettlement ? "settle" : "timeout") && pubkey(endFeeSigner) === pubkey(end.extrinsic.signer),
      "terminal_extrinsic_or_fee_payer_mismatch");
    const mints = end.events.filter(event => event.section === "assets" && event.method === "Issued" &&
      event.data[0].toHex() === ASSET_AGENT && pubkey(event.data[1]) === pubkey(req.wallet));
    assert(mints.length <= 1 && (isSettlement || mints.length === 0), "ambiguous_agent_voucher_evidence");
    console.log(JSON.stringify({ source: RPC, canonical_finalized: true, offer_only: true, genesis: GENESIS, runtime,
      kind: isSettlement ? "SETTLED" : "TIMED_OUT", open_tx: pointed.open.tx_hash, terminal_tx: pointed.terminal.tx_hash,
      channel: pointed.channel, model_hash: model.toHex(), offer_nonce: nonce.toString(),
      open_block: pointed.open.block_hash, terminal_block: pointed.terminal.block_hash, chain_finalized_head: top.toHex(),
      escrow_planck: escrow.toString(), owner_open_fee_planck: openFee.toString(), owner_terminal_fee_planck:
        pubkey(endFeeSigner) === pubkey(req.wallet) ? endFee.toString() : "0", terminal_fee_planck: endFee.toString(),
      miner_paid_planck: isSettlement ? outcome.data[1].toString() : null,
      timeout_refunded_principal_planck: isSettlement ? null : outcome.data[1].toString(),
      agent_voucher_issued_in_terminal_planck: mints[0]?.data[2].toString() ?? null }));
  } finally {
    await api.disconnect();
  }
}

main().catch(() => {
  // Provider and event errors may include private request or local configuration details.
  console.error("read_only_chain_verification_failed");
  process.exitCode = 1;
});
