# FLOP運転資金診断

Inventory Bridgeの読み取り専用実験版です。確定した過去取引と、現在のオファーからの参考見積りを分けます。金額は1 FLOP＝10^18 planckの整数文字列です。nullは資料から確認できない項目です。

## 確定済み取引を再現

Windows・Linuxともに、Python 3.12でリポジトリのルートから実行します。接続・ウォレットは不要です。

    python -m reliability_lab.capital_diagnostic historical --wallet-planck 250000000000000000000 --sessions 2

Windowsではpy -3.12、Linuxではpython3を使えます。高さ879317のextrinsic 2で、RPCの包含手数料見積りは344.967166065216874340 FLOPでした。内訳は基本費0.000522445、長さ費0.000000000930、倍率調整後weight費344.966643619286874340 FLOPです。RPCの明細からtip欄は取得できませんが、元の署名済み取引と手数料イベントでは0.674 FLOPでした。引落し345.641166065216874340、戻入344.955166065216874340、確定徴収0.686 FLOP。tipを除いた0.012 FLOPは、同じ親ブロックのRuntime metadataの上限と一致します。extrinsic 3でも長さ費以外は同じ構造です。 [Issue #2931](https://github.com/flop-labs/network/issues/2931)

250 FLOPを仮定した場合、この1件で観測された手数料の引落しだけを予約しても約95.641 FLOP不足します。2件を独立に同時予約する参考額は約691.282 FLOP。実際の開始に必要な最小残高、別の手数料、預託、残高へのholdは別途確認が必要です。free・reserved・frozenはブロック境界の値として表示します。取引開始前の厳密な利用可能残高とは扱いません。

別の確定取引は、標準fixtureと同じ形式で照合できた証拠を --input で渡します。同一dispatch・支払者に対応する固有の残高イベントが揃わない場合、必要運転資金の参考額は不明と表示します。オフライン診断は提供された証拠の算術と整合性を検査します。

公式アーカイブRPCから固定例を再取得する場合は、既存のロックファイルとNode.js 24を使います。この経路も読み取り専用です。

    npm ci --prefix flop-node-deps --ignore-scripts
    node reliability_lab/fixtures/reproduce-capital-879317.cjs flop-node-deps

出力JSONをファイルに保存すれば --input で使えます。Genesis、ブロックハッシュ、RPCの確定高、親metadata、署名済みtip、支払者とイベントの対応を検査します。確定済みの公開取引のバイト列を手数料照会にだけ用います。別の合意検証や状態証明は行いません。アーカイブRPCを利用できない場合も、同梱fixtureはオフラインで使えます。

## 現在のオファーの参考見積り

    python -m reliability_lab.capital_diagnostic offer --sessions 2

既存のSession Preflightの仮定デモを使います。既存のpreflight出力JSONを --input に渡すこともできます。正式オファーを最新の公開インターフェースで確認する場合は、既存ガイドのリクエスト・固定CLIから実行します。

    python -m reliability_lab.capital_diagnostic offer-live --request REQUEST.json --node NODE --node-project flop-node-deps/package.json --official-cli OFFICIAL_CLI --spend-planck 500000000000000000

成功経路とtimeout経路を別々に出し、両方揃う場合だけ参考必要額を算出します。両当事者の不足額を別に表示します。片側の費用やRuntimeを確認できなければ、その範囲は見積不能です。並行予約の計算は費用を再利用できない場合の参考値です。実際に引き落とされた額、戻入額、最終徴収額は将来の見積りに含まれません。強制的な全費用上限は未確認で、自動購入は無効です。Phase 13の統計予測は名目90%の検証目標を満たさなかったため、このツールによる支払許可には使いません。 [既存の接続手順](connector-ja.md)
