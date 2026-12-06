# 日本語中古ECの商品説明を確認するFLOP Testnetコネクター

公開可能な中古商品の説明から、型番・状態・傷や汚れを抜き出す作業を対象とします。ローカルの依頼JSONを承認用に固定し、署名済みオファーと手数料参考値を確認し、正式なウォレット取引の結果を公開RPCで照合します。最終結果は人による確認用の下書きです。連携先はローカルファイルを扱う在庫業務で、セルフホストのn8nから結果を手動で取り込めます。

## 既存機能との関係

- FLOP CLI 0.11.0とSDK 0.15.0に、署名付きオファー確認とウォレットによる正式な発注経路があります。`session run --via offer --max-flop` の上限は預託額です。開始・決済・タイムアウト回収のネットワーク手数料は別です。公式の全費用上限を確認できないため、このコネクターの自動発注は無効です。 [指名Minerへの公式手順](https://docs.flop.network/docs/send-to-specific-miner) · [CLI](https://www.npmjs.com/package/@flop-labs/cli/v/0.11.0) · [SDK](https://www.npmjs.com/package/@flop-labs/sdk/v/0.15.0)
- 公式のホスト型MCPはDevnetの読み取り用です。Claude Code/Codex用の公式ランチャーと、CLI配布物のHermes連携も既存です。OpenClaw・LiteLLMはOpenAI互換の設定に対応しています。FLOPの仲介経路は独立した認証と予算を必要とし、互換設定だけでは本人ウォレットでの支出や決済終了を確認できません。 [公式SDK・MCP](https://docs.flop.network/docs/sdk-references) · [コーディングエージェント連携](https://flop.finance/coding-agents/) · [OpenClaw](https://docs.openclaw.ai/gateway/config-tools/custom-providers) · [LiteLLM](https://docs.litellm.ai/docs/providers/) · [ウォレットと仲介経路](https://docs.flop.network/docs/agent-integration)
- 公式FAQは、実用的な需要を運ぶ連携を裁量評価の対象として述べています。ここで用意した成果物に対し、利用・評価・Voucher・報酬は確認されていません。 [公式FAQ](https://docs.flop.network/docs/technology-and-chain)

## オフラインで試す

作業ツリーのルートでPython 3.12を利用します。`camera-b` は既存のローカルEC評価素材です。

```powershell
python -m reliability_lab.phase8_connector demo --item camera-b --task listing-structure --operation local-demo --journal ./phase8-demo.sqlite
python -m pytest -q tests/test_phase8_connector.py
```

`SIMULATED_FINAL_NO_LIVE_EXECUTION` はローカルの模擬終了です。実際の支出・Voucherはゼロ。通信切断を模擬すると同じ支払い経路の再実行を保留します。Phase 8の保存形式と出力内容は独立したテストで確認できます。

## 事前確認と人による操作

1. `reliability_lab/fixtures/phase8-connector-item.json` を参考に、公開済み・外部送信承認済みの説明だけを入力します。商品番号はローカルに留まります。電話・メール・URLらしき文字列がある入力は要確認で止めます。住所や固有名詞すべてを自動検出できるわけではないため、素材を送る前に原文を確認してください。
2. 英語手順にある `prepare` で、依頼、モデルハッシュ、Miner、本人ウォレット、預託、要求する全費用上限を固定します。Node.js 22以上と公式CLI/SDKを別ディレクトリへバージョン固定でインストールし、`preflight` を実行します。CLIのSHAとTestnetの差し替え、未検証Runtime、古いオファー、未確定取引で停止します。
3. `--quote-reference-fees` は公開済みの3取引の形式を使用し、現在の確定高から開始・決済・回収の参考手数料を読み取ります。価格は開始＋決済・回収の大きい方＋預託で比較します。対象取引の正確な見積りと手数料上限は取得していません。モデルの有料適格性とMinerが許可したエンドポイントは公式手順で別に確認します。全費用を公式に上限化できない場合は自動実行されず、`MANUAL_REVIEW_WITHOUT_ENFORCEABLE_ALL_IN_CAP` が返ります。 [公式事前確認](https://docs.flop.network/docs/send-to-specific-miner) · [英語版とコマンド](connector-en.md)
4. 人間が正規のCLIで `session run --via offer` を実行できる条件が揃った場合は、依頼ハッシュと送信内容を確認し、暗号化ウォレットを公式CLIで扱います。パスワード・秘密鍵をn8nや依頼ファイルに入れないでください。CLIの `--prompt` 引数はOS上のプロセス情報に見える可能性があるため、承認済みの公開情報に限定します。受領結果が曖昧なら既存のトランザクションを照会します。自動再試行はありません。
5. `reconcile` で開始・終端の確定高、ブロック・取引ハッシュと取引序数を照合します。支払者・Miner・モデル・預託・成功イベント、決済額または返金と当人の手数料を確認します。Agent Voucherは終端ディスパッチに発行イベントがある場合だけ記録します。正確な入出力の暗号学的な対応、全ウォレット履歴、採点資格はこの照合の対象外です。CLI結果のJSONは `model_number`, `condition`, `defects` の3項目を必須とし、欠損は `null`、値は原文の引用に限定します。原文にあっても正しい欄かは人間が確認します。

## 実測とn8n連携

2026年12月6日の高さ899,760、Runtime 1014047では、0.5 FLOPの署名済みオファーを2件確認しました。参考の開始手数料は3.8125 FLOP、決済は8.7180 FLOP、回収は5.1720 FLOP（各丸め）。預託と最も高い終端を組み合わせた参考所要額は **13.030429459949665063 FLOP** でした。これは直近確定状態で公開済み取引の形式を見積もった結果です。対象ウォレット・対象取引の確定手数料ではありません。

既存の公開取引を別に再照合し、高さ850,025→851,034で0.5 FLOPの預託、本人の開始手数料5.730027183758965126 FLOP、本人の終端手数料0 FLOP、0.5 Agent Voucherを確認しました。履歴の再照合であり、テスト商品の推論・支出・Voucherは発生していません。

セルフホストn8nへ `connector-n8n-review.workflow.json` をインポートし、1件の出力JSONを読み込めるマウント内の固定パスに変更します。手動起動で結果を最後のノードに表示します。n8nへの取り込みはワークフローの構造まで確認し、実環境での実行は未確認です。主な確認項目は確定状態、予算超過、下書きの有無です。購入・署名・シェル実行・商品登録を行うノードはありません。 [n8nのローカルファイル](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.readwritefile/) · [ワークフローJSON](connector-n8n-review.workflow.json)
