# 人間とLLMのオフライン比較

[実験計画](Protocol.md)に従い、人間用の固定済み課題票・規則・採点器をそのまま使う追加実験です。人間3名に対応する3つの提示順序で、各モデルが各12本試行＋2練習に回答します。既定モデルはGPT-4o miniとGPT-4oの固定スナップショットで、計84回のAPI呼出しです。**2026-10-09にAPI実験を完了しました。** [実測結果と失敗の内訳](Results.md)を参照してください。人間の本試行が未提出のため、人間との比較は未完了です。

Python 3.10以降の標準ライブラリだけで動きます。VH、Unity、追加pipパッケージは不要です。以下は`Paper`ディレクトリから実行します。

実行後に、[コード囲みだけを除く補助分析](Fence-Sensitivity.md)も追加しました。元の厳密採点を保持し、APIを再実行せずに表示形式の影響を調べています。

## 1. 実験条件を固定する（通信なし）

`runs/comparison-v1`は実行済みです。このrunの結果確認にはcheck・summarizeを使います。以下のprepareは新規実験の手順で、再実験する場合は別のrun名を指定してください。実行前に作成したProtocol.mdとValidation.mdの準備時点の記述は履歴として保持しています。

```sh
python3 human-performance/llm-comparison/llm_study.py prepare \
  --run-dir human-performance/llm-comparison/runs/comparison-v1
python3 human-performance/llm-comparison/llm_study.py check \
  --run-dir human-performance/llm-comparison/runs/comparison-v1
```

`run.json`にモデルと各種条件、`materials.json`に送信する課題票・規則、`preview_first_request.json`に最初のW01の実要求を保存します。キーや人間の回答は含みません。既存のrunにはprepareを再実行できません。1モデルだけならprepareに`--models gpt-4o-mini-2024-07-18`を付けます。

人間評価が始まっているため、`offline/build.py`で人間用パッケージを再生成しないでください。LLM側の追加によって既存の人間回答のハッシュは変わりません。

## 2. APIを実行する

まずW01の1要求を実行できます。これは本実験の練習1件として保存され、続行時に再利用されます。

```sh
python3 human-performance/llm-comparison/llm_study.py run \
  --run-dir human-performance/llm-comparison/runs/comparison-v1 \
  --execute --max-calls 1
```

続けて残りを実行します。

```sh
python3 human-performance/llm-comparison/llm_study.py run \
  --run-dir human-performance/llm-comparison/runs/comparison-v1 \
  --execute --max-calls 84
```

承認済みの既存キーを使います。環境変数`OPENAI_API_KEY`を優先し、未設定ならリポジトリルートの`.env.local`を安全に読み取ります。ファイルをshellでsourceしません。別の既存設定ファイルは`--env-file /path/to/file`で指定できます。キーの値は画面・記録・プロンプトに出しません。

`--max-calls`は今回新規に送る要求数の上限で、金額の上限ではありません。通常は全体84要求で終わり、正常応答を再生成しません。API使用料金は発生します。通信は1要求60秒でタイムアウトします。終了メッセージの呼出し数だけでは完了と判断せず、summaryのcoverageを確認してください。

モデルやセッションを限定するには`--model gpt-4o-mini-2024-07-18 --session P01`を付けます。3セッションとも実施して各モデル36本試行になります。

技術的なAPIエラーでは停止します。記録を確認して再送する場合だけ、同じrunコマンドに`--retry-errors '429解消後に再送'`などの理由を追加します。拒否・打切り・不正解は再試行の対象になりません。複数プロセスで同じrunを同時実行しないでください。

## 3. 人間とLLMを同じ採点器で集計する（通信なし）

```sh
python3 human-performance/llm-comparison/llm_study.py summarize \
  --run-dir human-performance/llm-comparison/runs/comparison-v1
```

人間の回答は`offline/responses/P01〜P03/`から読み、原記録には書き込みません。別の保存先なら`--human-responses /path/to/responses`を指定します。人間の回答をAPIへ送ることはありません。

| 出力 | 内容 |
| --- | --- |
| `trials/<model>/<P01〜P03>/<task>/attempt-*/` | 正確な要求、API生応答とメタデータ、エラー・再送理由 |
| `summary/metrics.csv` | 人間・モデル別、参加者／セッション別、課題別、種類別の成功率・行動長 |
| `summary/task_comparison.csv` | 各課題の人間対LLM。必要な提出が揃うまで差は空欄 |
| `summary/per_trial.csv` | 練習を含む試行ごとの成否・行動長。主集計は本試行のみ |
| `summary/coverage.csv` | 予定試行すべての提出・未開始・APIエラー状況 |
| `summary/llm_scoring_traces.json` | 同じ記号採点器の判定過程、終了理由 |
| `summary/summary.json` | 完了状況、集計値、原記録ハッシュ |

空欄・欠測を0%として埋めず、練習を本試行の分母に加えません。成功時行動長と失敗時行動長は分けます。人間の回答時間とAPI応答時間は同じ尺度の速さとして比較しません。

## ローカル検証

```sh
python3 -m unittest discover -s human-performance/llm-comparison/tests -v
python3 -m unittest discover -s human-performance/offline/tests -v
```

テストはAPI通信を禁止し、模擬応答を一時ディレクトリに保存します。模擬応答に参照解を使うテストは実装の検証であり、LLMの実測成績ではありません。
