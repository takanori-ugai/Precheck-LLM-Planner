# VHを使わない人間評価パッケージ

**3人、各人12課題＋練習2課題**の構成を維持し、紙またはローカル端末で完結する方法を用意しました。VHの起動・接続、Unity、LLM API、ネット接続は不要です。実測の人間結果はまだありません。

初期状態表を読み、行動列全体を回答します。公開された状態更新規則により、前提条件と最終ゴールを機械採点します。測定するのは**記号的な計画成功率と回答行動長**です。VHの物理・到達可能性を含む実行成功率ではなく、既存のVH結果と同一条件とは記載しません。

## 使う資料

- [実施計画・手順書](Operator-Guide.md)：選定、配布、実施、採点、報告まで。
- [評価者向け説明書](participants/Instructions.md)と[共通の行動規則](participants/Rules.md)。
- 課題票：`participants/T01.md`〜`T12.md`、練習`W01.md`・`W02.md`。
- 3人分の順序票・回答票：`participants/P01_schedule.csv`・`P01_answer_sheet.md`等。
- 評価者に提示できるデータ：[participants/tasks.json](participants/tasks.json)。参照解・採点ゴールなし。
- 実施者専用データ：[operator/answer_key.json](operator/answer_key.json)。採点ゴール・元の参照列を含む。
- 空欄の42試行記録票：[operator/results_blank.csv](operator/results_blank.csv)。
- 元データからの来歴：[operator/source_manifest.json](operator/source_manifest.json)。

**紙方式を基本とします。** 説明書・規則・本人用回答票を渡し、指定順の課題票を1枚ずつ提示します。課題票に正解の行動列はありません。全パッケージを評価者へ渡さず、`operator/`の内容を分離してください。

## 紙方式の採点

Python 3.10以上の標準ライブラリのみで動きます。以下は `Paper/` からのコマンドです。オフライン版フォルダごと他のPCへコピーした場合は、そこで `python3 study.py ...` を実行できます。元のリポジトリや保存グラフは実施・採点には不要です。

```bash
python3 human-performance/offline/study.py check
# 紙の回答を、行番号を付けずに1行1行動で転記して保存する。
python3 human-performance/offline/study.py import-paper --participant P01 --task T01 --file /path/to/P01_T01.txt --seconds 120
python3 human-performance/offline/study.py summarize
```

回答時間が不明な場合は`--seconds`を省略します。例の120秒は入力方法の例であり、測定結果ではありません。中止票は`--status withdrawn`で登録します。転記後は紙と照合し、誤答を正答へ直さないでください。同じ回答を上書きする機能はありません。

## 端末方式（紙方式の代替）

```bash
python3 human-performance/offline/study.py collect --participant P01
# P02・P03もそれぞれ実行。
python3 human-performance/offline/study.py summarize
```

各人の順序に従って課題を提示し、提出前の編集を許可します。練習の後だけ採点結果と参照列を示します。本試行では途中状態や正誤を表示しません。3人で紙／端末方式を揃え、混在した場合は記録してください。

出力は`responses/`（元回答）、`scored/`（記号的な採点過程）、`summary/`（課題別・評価者別CSVと集計JSON）です。人間の記録は初期状態で含めていません。これらのフォルダはGitの追跡対象外です。

## データと採点の確認

14課題は、既に保存されているシーン1・4の物体グラフと元タスクJSONから作成しました。位置座標・物理状態を復元する処理はなく、表に記した物体状態・配置関係を使います。人物の手を空、近接対象なしとする新しい紙上条件を明示しています。

元の参照列14件はこの記号規則でゴールを達成することを確認済みです。これは採点器の自己整合性チェックであり、人間の成績やVHでの成功を意味しません。異なる有効な計画の受理、初期充足、開閉条件、両手の保持上限、無効操作、回答の上書き拒否、ネットワークなしでの点検など、15件のテストが成功しています。

```bash
python3 -m unittest discover -s human-performance/offline/tests -v
```

[以前のVH実行版](../README.md)は履歴として残しています。今回実施する場合はこのオフライン版の説明書・課題票・採点規則を一式で使用してください。
