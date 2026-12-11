# 論文と公開補足資料

[APPENDIX.md](APPENDIX.md) に旧付録の内容をまとめています。プロンプト・知識変換コード、実験条件、全30表、全618件のデータ網羅表、実入力例をMarkdownで閲覧できます。

査読者B-4-2に対応する、3人・各12課題＋練習2課題の[VH不要の人間評価パッケージ](human-performance/offline/README.md)を用意しています。紙・ローカル端末で行動列を作成し、明示した状態更新規則で採点する方法です。実施者・評価者向け説明、課題票・回答票、採点・集計スクリプトを含みます。記号的な計画成功率を測る評価で、人間による実測は未実施です。[以前のVH実行版](human-performance/README.md)も保存しています。

人間と同じ課題票・行動規則・40行動上限・採点器を使う[LLM追加比較実験](human-performance/llm-comparison/README.md)も用意しています。各モデル3セッション、各12課題＋練習2課題の設計、API実行・再開・人間との比較集計を含みます。2026-10-09に2モデル・計84課題分のAPI応答取得を完了し、[実測結果](human-performance/llm-comparison/Results.md)を保存しました。人間との比較は本試行の回答待ちです。

## 論文のビルド

pLaTeX、pBibTeX、dvipdfmx、latexmk と、本文で使用する LaTeX パッケージが必要です。
このディレクトリで次を実行してください。

```sh
latexmk main.tex
```

`latexmkrc` は pBibTeX による参考文献生成と、引用を解決するための pLaTeX の再実行を設定しています。
`fikes1971planex` と `fox2006stability` は `references.bib` に登録済みです。
これらの引用が未定義のまま残る場合は、古い補助ファイルと参考文献出力を再生成してください。

```sh
latexmk -gg main.tex
```

latexmk を使用しない場合は、次の順序で実行してください。

```sh
platex main.tex
pbibtex main
platex main.tex
platex main.tex
dvipdfmx main.dvi
```

Overleaf ではメイン文書を `main.tex` に設定し、`Recompile from scratch` を実行してください。
`JY1/hmc/b/n` などのフォント置換メッセージは、引用の未定義とは別の問題です。

## 論文の構成

`main.tex` は第1〜6章、謝辞、参考文献、著者紹介を組み立てます。付録は掲載しません。
本文の第4章には実装の要点、第5章には評価方法と主要な成績を掲載しています。プロンプト全文、詳細設定、全条件の集計、追加の事例分析は付録に掲載しています。
[公開補足資料](APPENDIX.md) のほか、`appendix.tex` から独立した付録PDFを組版できます。`Paper/` で `latexmk appendix.tex` を実行すると `appendix.pdf` が生成されます。
全データ一覧、コード全文、個別ログなどの所在と移動内容は [構成変更の記録](revision-completion/Appendix-Removal.md) にまとめています。
