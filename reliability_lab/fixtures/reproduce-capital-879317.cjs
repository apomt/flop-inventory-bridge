"use strict";

// Fixed-block witness reader. Requests contain only public block/account state
// selectors and bytes copied from already-finalized public extrinsics.
const { createRequire } = require("node:module");
const { resolve } = require("node:path");
const { createHash } = require("node:crypto");

const ENDPOINT = "https://testnet.flop.network/";
const GENESIS = "0x918abd58fb16306b30ef3886514cfaebffecb4de43e82b6f8ec4795c43cfd800";
const HEIGHT = 879317;
const BLOCK = "0xebbf84e9f4c3030e2ccba6d64dadcc039a0c67e3f1a449c9b98611f1abe85729";
const PARENT = "0x7faf71313fb88a2d7446cdddc245e5338df1c88b2cd88e67f4653a9249b2bfd1";
const EVENTS = "0x26aa394eea5630e07c48ae0c9558cef780d41e5e16056765bc8461851072c9d7";
const ACCOUNT = "0x26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9";
const MULTIPLIER = "0x3f1467a096bcd71a5b6a0c8155e208103f2edf3bdf381debe331ab7446addfdc";
const METADATA_SHA = "a796db3dac165c1096650c2f8f50021196eb46260febe00596123f15dc05ba33";
const TX = new Map([
  [2, "0xda1df74fbf9b53047aef770de3797a4c9b920bd0777447fa0857cd3ad3f9f279"],
  [3, "0x15ccc88b1a575381bdc00d840799127a5a10645b57ba2490f0c35f7ec9d87571"],
]);

let sequence = 0;
function check(condition, message) {
  if (!condition) throw new Error(message);
}

async function read(method, ...params) {
  const id = ++sequence;
  const response = await fetch(ENDPOINT, {
    method: "POST",
    headers: {"Content-Type": "application/json", "User-Agent": "flop-inventory-bridge/capital-witness"},
    body: JSON.stringify({jsonrpc:"2.0", id, method, params}),
    signal: AbortSignal.timeout(12000),
    redirect: "error",
  });
  check(response.ok, "archival RPC HTTP " + response.status);
  const packet = await response.json();
  check(packet.id === id && !packet.error && Object.hasOwn(packet, "result"),
    "archival method unavailable: " + method);
  return packet.result;
}

function fields(event) {
  return Object.fromEntries(event.meta.fields.map((field, index) =>
    [field.name.unwrap().toString(), event.data[index]]));
}

function one(events, section, method) {
  const hits = events.filter(({event}) => event.section === section && event.method === method);
  check(hits.length === 1, "expected exactly one event: " + section + "." + method);
  return fields(hits[0].event);
}

const decimal = value => value == null ? null : BigInt(value.toString()).toString();

function accountData(registry, accountType, wire) {
  if (wire == null) return null;
  const record = registry.createType(accountType, wire);
  check(record.toHex() === wire, "unreviewed AccountInfo encoding");
  return {free_planck:decimal(record.data.free),reserved_planck:decimal(record.data.reserved),
    frozen_planck:decimal(record.data.frozen)};
}

async function main() {
  const dependencies = resolve(process.argv[2] || "flop-node-deps", "package.json");
  const dep = createRequire(dependencies);
  const { TypeRegistry, Metadata } = dep("@polkadot/types");
  const { blake2AsHex, decodeAddress } = dep("@polkadot/util-crypto");
  check(await read("chain_getBlockHash",0) === GENESIS, "wrong chain genesis");
  const final = await read("chain_getFinalizedHead");
  check(BigInt((await read("chain_getHeader",final)).number) >= HEIGHT, "witness is beyond reported finality");
  check(await read("chain_getBlockHash",HEIGHT) === BLOCK, "wrong canonical block");
  const {block} = await read("chain_getBlock",BLOCK);
  check(block.header.parentHash === PARENT, "wrong parent");
  check((await read("state_getRuntimeVersion",PARENT)).specVersion === 1014047, "unreviewed execution Runtime");
  const encoded = await read("state_getMetadata",PARENT);
  check(createHash("sha256").update(Buffer.from(encoded.slice(2),"hex")).digest("hex") === METADATA_SHA,
    "unreviewed SCALE metadata");
  const registry = new TypeRegistry();
  registry.setMetadata(new Metadata(registry,encoded));
  const cap = registry.metadata.pallets.find(p => p.name.toString() === "ComputeChannel")
    ?.constants.find(c => c.name.toString() === "SessionEvidenceInclusionFeeCap");
  const inclusionCap = cap ? registry.createType(registry.createLookupType(cap.type),cap.value.toU8a(true)).toString() : null;
  const system = registry.metadata.pallets.find(p => p.name.toString() === "System");
  const blockWeights = system.constants.find(c => c.name.toString() === "BlockWeights");
  const accountType = registry.createLookupType(system.storage.unwrap().items.find(i => i.name.toString() === "Account")
    .type.asMap.value);
  const weightLimits = registry.createType(registry.createLookupType(blockWeights.type),blockWeights.value.toU8a(true));
  const baseWeight = weightLimits.toJSON().perClass.normal.baseExtrinsic;
  const multiplierWire = await read("state_getStorage",MULTIPLIER,PARENT);
  const parentMultiplier = multiplierWire ? registry.createType("u128",Buffer.from(multiplierWire.slice(2),"hex")).toString() : null;
  const wire = await read("state_getStorage",EVENTS,BLOCK);
  const blockEvents = registry.createType("Vec<EventRecord>",wire);
  check(blockEvents.toHex() === wire, "event SCALE round trip failed");

  const rows = [];
  for (const [index,hash] of TX) {
    const raw = block.extrinsics[index];
    const tx = registry.createType("Extrinsic",raw);
    check(tx.toHex() === raw && tx.hash.toHex() === hash && tx.isSigned
      && tx.method.section === "computeChannel" && tx.method.method === "registerSessionEvidence",
      "unexpected extrinsic bytes");
    const related = blockEvents.map((row,position) => ({position,phase:row.phase,event:row.event}))
      .filter(({phase}) => phase.isApplyExtrinsic && phase.asApplyExtrinsic.toNumber() === index);
    const payment = one(related,"transactionPayment","TransactionFeePaid");
    const signer = Buffer.from(decodeAddress(tx.signer.toString()));
    check(signer.equals(Buffer.from(decodeAddress(payment.who.toString()))), "payer differs from signer");
    check(tx.tip && decimal(tx.tip) === decimal(payment.tip), "signed tip and fee event tip differ");
    const outcome = one(related,"system","ExtrinsicSuccess");
    const payer = payment.who.toHex();
    const accountKey = ACCOUNT + blake2AsHex(payment.who.toU8a(),128).slice(2) + payer.slice(2);
    const rpc = await read("payment_queryFeeDetails",raw,PARENT);
    const info = await read("payment_queryInfo",raw,PARENT);
    const {baseFee,lenFee,adjustedWeightFee} = rpc.inclusionFee;
    rows.push({
      height:HEIGHT, index, block_hash:BLOCK, parent_hash:PARENT, extrinsic_hash:hash, runtime:1014047,
      call:"computeChannel.registerSessionEvidence",parent_multiplier_raw:parentMultiplier,
      runtime_metadata_inclusion_cap_planck:inclusionCap,
      runtime_metadata_normal_base_weight:baseWeight,
      parent_rpc_quote:{base_fee_planck:decimal(baseFee),length_fee_planck:decimal(lenFee),
        adjusted_weight_fee_planck:decimal(adjustedWeightFee),rpc_tip_planck:decimal(rpc.tip)},
      rpc_reported_total_planck:decimal(info.partialFee),declared_weight:info.weight,
      system_dispatch_event_weight:outcome.dispatch_info.weight.toJSON(),
      decoded_signed_tip_planck:decimal(tx.tip),
      fee_event:{actual_fee_planck:decimal(payment.actual_fee),tip_planck:decimal(payment.tip)},
      payer_balance_events:related.filter(({event}) =>
        event.section === "balances" && ["Withdraw","Deposit"].includes(event.method))
        .map(({event,position}) => ({method:event.method,position,...fields(event)}))
        .filter(row => row.who.toHex() === payer)
        .map(row => ({method:row.method,event_index:row.position,amount_planck:decimal(row.amount)})),
      observed_principal_deposit_planck:null,
      parent_account:accountData(registry,accountType,await read("state_getStorage",accountKey,PARENT)),
      post_block_account:accountData(registry,accountType,await read("state_getStorage",accountKey,BLOCK)),
    });
  }

  console.log(JSON.stringify({schema:"flop-capital-history-v1",genesis:GENESIS,
    anchor:{height:HEIGHT,block_hash:BLOCK,metadata_sha256:METADATA_SHA,source:"fixed official Testnet RPC"},
    extrinsics:rows}, null, 2));
}

main().catch(error => {
  console.error("The read-only witness could not be reproduced: " + error.message);
  process.exitCode=1;
});
