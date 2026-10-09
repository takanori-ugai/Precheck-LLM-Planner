# 3人による家庭内タスク逐次計画評価

査読者B・不明点B-4-2への追加実験を準備するパッケージです。**各人12課題＋練習2課題、3人で本試行36件＋練習6件**。実験結果はまだありません。

## 読む順序

1. 実施者は [評価計画](Protocol.md) と [実施手順書](Operator-Guide.md) を読む。
2. 評価者には [説明書](participants/Instructions.md) と本人用の順序票だけを渡す。
3. 実施者は `operator/tasks.json` と実行プログラムを用いて、VirtualHome（VH）の状態を各行動後に更新する。
4. 終了後は [集計・報告手順](Analysis-Guide.md) に従って成功率・行動長を集計する。

| ファイル | 用途・配布先 |
| --- | --- |
| `participants/Instructions.md` | 評価者向け説明書。正解なし |
| `participants/P01_schedule.csv`〜`P03_schedule.csv` | 各人の提示順序・課題指示のみ |
| `operator/tasks.json` | 元データから抽出した14課題、初期設定、採点ゴール、参照行動列、提示事例、抽出名詞。実施者限定 |
| `operator/selection.csv` | 元ID・選定理由・参照長。実施者限定 |
| `operator/session_results_blank.csv` | 42試行分の空欄記録票。成功・長さを事前記入していない |
| `operator/participant_registry_blank.csv` | 匿名ID、参加確認、事前知識等の管理票 |
| `operator/reference_replay_blank.csv` | 14課題のVH事前確認記録票 |
| `operator/historical_llm_context.csv` | 同じ12課題の既存18条件の該当記録（各課題9条件、108行）。同一初期位置を保証する対照ではない |
| `operator/source_manifest.json`, `manifest.json` | 原データ・コード・配布ファイルのSHA-256 |
| `run_study.py` | オフライン点検、VH事前確認、人間による逐次実行、集計 |
| `build_packet.py` | 配布物の再生成。参加開始後やVH校正後は再生成を拒否 |
| `tests/test_study.py` | 終了・上限・失敗・集計・配布データのオフライン検証 |

## 実行入口

リポジトリの `Paper/` ディレクトリで実行します。

```bash
python3 human-performance/run_study.py check
python3 -m unittest discover -s human-performance/tests -v
```

VHへの接続は `prepare` と `run` を明示した場合だけ行います。LLM API、APIキー、外部評価サービスは使いません。元データ・過去の実験結果・論文本体・回答書はこのパッケージの実行では書き換えません。

```bash
# VHを起動した実施環境のホストとビルド識別子を指定する。
/home/ugai/venv/bin/python human-performance/run_study.py prepare --host VH_HOST --simulator-version VH_BUILD_ID
/home/ugai/venv/bin/python human-performance/run_study.py run --host VH_HOST --simulator-version VH_BUILD_ID --participant P01
# P02、P03も個別に実行する。
python3 human-performance/run_study.py summarize
```

`VH_HOST` と `VH_BUILD_ID` は実施者が置き換える値です。ローカルのVH Pythonクライアントは既存リポジトリの `.vh-deps` を利用します。準備済みデータだけで環境グラフを再現したとみなさず、実際のVHから取得した記述を評価者に提示します。

## 作成時の検証範囲

2026-10-09に、原JSONとの一致、分割・課題数・提示順序、ゴール／参照解の配布分離、終了・上限・失敗の分岐、空欄・欠測の扱いについて12件のオフラインテストが成功しました。14課題の抽出名詞も、元の `extract_nouns` と `en_core_web_sm 3.7.1` による出力に一致することを確認しました。空の結果を集計すると0/36件・incompleteとなり、成功率は未定義として保存されます。**VHへの接続、14課題の実機能確認、人間の参加・評価は未実施**です。`check` の成功は実験実施可能性の確認ではありません。所要時間は1人60〜90分を見込む計画値で、実施者の予備運転で確認します。
