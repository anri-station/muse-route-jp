---
name: muse-route-jp
description: 経路・所要時間・運賃・場所の座標をAPI直叩きで数秒で調べる。日本国内の電車・バスはNAVITIME、場所解決・徒歩・車・海外公共交通はGoogle Maps。会場までの行き方、終演後に帰れるか、ホテル候補の距離比較、駅からの徒歩時間などに使う。ブラウザでGoogleマップや乗換案内を開く前にまずこれ。
---

# muse-route-jp（経路検索高速化）

ブラウザ画面読み約3分を、API直叩き約1〜2秒に置き換える二段構成。
セットアップ（キー取得）は README.md を参照。

## 振り分け（最初にここで決める）

| 依頼 | 使うもの |
|---|---|
| 日本国内で電車・バスを含む経路、運賃、乗換 | NAVITIME |
| 会場名・住所 → 座標・正式住所 | Google Places / Geocoding |
| 徒歩のみ、車、自転車 | Google Routes |
| 海外の公共交通 | Google Routes TRANSIT |
| 複数候補の所要時間一括比較（ホテル等） | Google Route Matrix |
| 終電・始発・指定列車・番線など時刻表精度 | NAVITIMEを目安に、ブラウザで裏取り |

理由: Google Routes APIの公共交通は日本の事業者が対象外。日本でTRANSITを投げると空が返る（エラーではない）。

## 手順

スクリプトのパスは、このSKILL.mdと同じディレクトリの `scripts/` 配下。

1. **場所解決**: 出発・到着が名前や住所なら、まずGoogleで座標化する（キャッシュされるので2回目以降は無料）。

```bash
python3 scripts/google_maps.py place-search "豊洲PIT" --limit 3
python3 scripts/google_maps.py geocode "宮城県仙台市青葉区中央1-1-1"
```

2. **日本国内の公共交通**: 座標をNAVITIMEに渡す。時刻はタイムゾーンなしのローカルISO（`2026-12-22T15:00:00`）。`+09:00`を付けると400になる。

```bash
python3 scripts/navitime_route.py --start 38.260132,140.882436 --goal 35.6496061,139.7883756 --start-time 2026-12-22T15:00:00 --limit 3
```

   - 到着指定は `--goal-time`。運賃順は `--order fare`、乗換少なめは `--order transit`。
   - 出力の `fare_yen` は支払総額（IC）。`legs[]` に手段・路線・発着時刻が入る。

3. **徒歩・車・海外**: Google Routes。`--from`/`--to` は座標でも住所文字列でも可。`--departure` はオフセット付きRFC3339。

```bash
python3 scripts/google_maps.py route --from 35.6486,139.7877 --to 35.6496061,139.7883756 --mode WALK
python3 scripts/google_maps.py matrix --from <候補A> --from <候補B> --to <会場> --mode DRIVE
```

4. **場所の詳細**（営業時間・評価が要る時だけ `--full`。上位SKU課金になる）:

```bash
python3 scripts/google_maps.py place-details <place_id> [--full]
```

## 回答の約束

- **出典を明示する**: 「NAVITIME目安」「Google Routes」「ブラウザ確認済み」のどれか分かる形で答える。
- NAVITIME（RapidAPI版）は**平均所要時間ベースで時刻表データではない**。表示される列車名・時刻は目安。終電判定や「何時何分の何号に乗る」レベルの話は、ブラウザ（Googleマップ／Yahoo!乗換案内）で裏取りしてから断定する。
- 運賃はNAVITIMEの `fare_yen`（支払総額）を使う。基本運賃だけの値を総額として言わない。

## 無料枠と上限

- NAVITIME: 月500回無料、超過はハードリミットで停止（課金なし）。次のプランは月$200と崖なので**絶対に上げない**。出力の `usage_this_month` を見て、400回を超えたらユーザーに知らせ、キャッシュ命中を優先し、枠超過時はブラウザにフォールバックする。
- Google: SKUごと月Essentials 10,000回／Pro 5,000回無料、超過は自動従量課金。日次クォータ（Places100／Routes300／Geocoding500）と予算アラートで暴走防止する。場所・住所の結果は30日キャッシュされる。
- 同じOD・同じ時間帯の再検索は、NAVITIME側6時間キャッシュ、Google側30日キャッシュ（場所系）で吸収される。無駄打ちしない。

## 失敗時

- Google 403: API未有効化・キー制限・請求先未リンク・日次クォータ超過のどれか。同じリクエストを無変更で再送せず、コンソール状態をユーザーと確認する。Geocoding v4は初期クォータ0の罠あり。
- NAVITIME 400: 時刻フォーマット（タイムゾーンなし）が最頻。直して1回だけ再送。
- どちらも使えない時はブラウザにフォールバックし、その旨を明示する。
