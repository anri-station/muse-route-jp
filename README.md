# muse-route-jp

AIエージェント（Muse / Claude Code など）向けの、日本特化・経路検索スキル＋CLI。
ブラウザでGoogleマップや乗換案内を開いて画面を読む約3分の作業を、API直叩き約1〜2秒に置き換えます。

## なぜ2つのAPIなのか

- **Google Maps Platform**（Places / Geocoding / Routes）は場所解決・徒歩・車・海外の公共交通に強い一方、**日本の電車・バスは対象外**です（Google公式FAQ）。日本の乗換は引けません。
- **NAVITIME Route(totalnavi)**（RapidAPI経由）は日本の徒歩＋電車・バスのドアtoドア検索（運賃・乗換・所要時間）ができますが、場所名の解決は弱めです。

そこで、Googleで会場名・住所を座標化して、その座標をNAVITIMEに渡す二段構成にしています。

| 依頼 | 使うAPI |
|---|---|
| 日本国内で電車・バスを含む経路、運賃、乗換 | NAVITIME |
| 会場名・住所 → 座標・正式住所 | Google Places / Geocoding |
| 徒歩のみ、車、自転車 | Google Routes |
| 海外の公共交通 | Google Routes (TRANSIT) |
| 複数候補の所要時間一括比較 | Google Route Matrix |
| 終電・始発・指定列車など時刻表精度 | NAVITIMEを目安にブラウザで裏取り |

## 実測（2026-12-22）

- Places「豊洲PIT」→ 住所・座標、約1.0秒
- 徒歩 新豊洲→豊洲PIT：334m・4.9分
- 海外transit シカゴ O'Hare→ダウンタウン：CTA Blue Line 48.8分
- 通し 仙台駅→豊洲PIT（会場名から座標化→NAVITIME）：169分・乗換3回・11,797円、約1.6秒
- NAVITIME単体 仙台→東京：130分・11,430円（実額と一致）

## セットアップ

必要なキーは2つ。どちらも無料枠で個人利用は収まります。

### 1. Google Maps APIキー

1. [Google Cloud Console](https://console.cloud.google.com/) でプロジェクトを作成
2. 請求先アカウントを作成してカード登録し、プロジェクトにリンク（無料枠内でも必須）
3. 「APIとサービス」→「ライブラリ」で **Routes API**、**Places API (New)**、**Geocoding API** を有効化
4. 「認証情報」→「APIキー」を作成し、**APIの制限を上の3つだけ**に絞る（アプリケーションの制限は「なし」。サーバーから呼ぶため）
   - 有効化フローが自動作成する `Maps Platform API Key` は制限が緩い重複キーなので削除推奨
5. 暴走防止：「割り当て」で日次上限を Places 100回/日、Routes 300回/日、Geocoding 500回/日 に下げ、「予算とアラート」で月1,000円程度の予算アラートを設定
   - 注意：Geocoding API v4 は初期クォータが0でエラーになることがあります。v4側の項目も確認してください

無料枠はSKUごと月Essentials 10,000回 / Pro 5,000回。超過分は自動で従量課金されます（Routesは$5/1,000回〜）。

### 2. RapidAPIキー（NAVITIME）

1. [RapidAPI](https://rapidapi.com/) に登録
2. 「NAVITIME Route(totalnavi)」の **Basic（無料）プランを購読**
   - 月500回まで無料、超過はハードリミットで停止するだけ（課金されません）
   - 次のプランは月$200と崖なので、上げない前提で使ってください
3. ダッシュボードでAPIキーを確認

### 3. キーの渡し方

- **通常のCLI利用**：環境変数で渡します

```bash
export GOOGLE_MAPS_API_KEY="..."
export RAPIDAPI_KEY="..."
```

- **Muse利用**：Secure Vaultに `custom.google-maps`（`X-Goog-Api-Key`ヘッダ、hosts: routes/places/geocode.googleapis.com）と `custom.rapidapi-navitime`（`X-RapidAPI-Key`ヘッダ、host: navitime-route-totalnavi.p.rapidapi.com）として登録すれば、スクリプトが自動でそちらを使います。キーをチャットに貼らないでください。

## 使い方

```bash
# 場所解決（結果は30日キャッシュ）
python3 scripts/google_maps.py place-search "豊洲PIT" --limit 3
python3 scripts/google_maps.py geocode "宮城県仙台市青葉区中央1-1-1"
python3 scripts/google_maps.py reverse 38.260132,140.882436
python3 scripts/google_maps.py place-details <place_id> [--full]

# 徒歩・車・海外transit（--from/--to は座標でも住所でも可）
python3 scripts/google_maps.py route --from 35.6486,139.7877 --to 35.6496061,139.7883756 --mode WALK
python3 scripts/google_maps.py matrix --from <候補A> --from <候補B> --to <会場> --mode DRIVE

# 日本の電車・バス（時刻はタイムゾーンなしのローカルISO。+09:00を付けると400）
python3 scripts/navitime_route.py --start 38.260132,140.882436 --goal 35.6496061,139.7883756 --start-time 2026-12-22T15:00:00 --limit 3
```

出力は正規化済みJSON（`fare_yen` は支払総額、`legs[]` に手段・路線・発着時刻、`usage_this_month` に今月の利用回数）。

## 無料枠の守り方（組み込み済み）

- NAVITIME：同一条件の結果を6時間キャッシュ、月次カウンタが400回で警告。枠超過時はブラウザにフォールバックする運用を想定
- Google：場所・住所の結果を30日キャッシュ、FieldMask最小化で安いSKUを維持（営業時間・評価は `--full` 指定時のみ）
- 状態ファイルは `scripts/state/` に保存されます（gitignore済み）

## 注意

- RapidAPI版NAVITIMEは**平均所要時間ベースで、時刻表データではありません**。表示される列車名・時刻は目安です。終電判定や特定列車の確認は、ブラウザ（Googleマップ／Yahoo!乗換案内）で裏取りしてください。
- 回答では出典（NAVITIME目安 / Google / ブラウザ確認済み）を明示する運用を推奨します。エージェント向けの手順は [SKILL.md](SKILL.md) にあります。

## English summary

Fast route planning for AI agents in Japan: Google Maps Platform (Places / Geocoding / Routes) for place resolution, walking, driving and overseas transit, plus NAVITIME Route(totalnavi) via RapidAPI for Japanese trains and buses (which Google Routes does not cover). Venue name → coordinates via Google, then door-to-door transit via NAVITIME, in about 1–2 seconds instead of ~3 minutes of browser reading. Free tiers cover personal use (NAVITIME Basic: 500 requests/month hard limit; Google: 10,000 Essentials / 5,000 Pro per SKU per month). Set `GOOGLE_MAPS_API_KEY` and `RAPIDAPI_KEY`, or register both in Muse Secure Vault. Note: the RapidAPI NAVITIME edition is average-travel-time based, not timetable based, so verify last trains in a browser.

## License

MIT
