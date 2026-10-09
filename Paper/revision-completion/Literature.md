# 先行研究の原典確認

確認日：2026-09-07。原稿の共通軸比較に用いた原典と該当部分を記録する。性能値の直接比較や各方式の忠実な再実装は行っていない。

| 原典 | 確認箇所 | 原稿で区別した点 |
| --- | --- | --- |
| [Fikes, Technical Note 55 (1971)](https://www.researchgate.net/publication/23815496_Monitored_execution_of_robot_plans_produced_by_STRIPS) | 著者が公開した本文、Introduction、STRIPS Plans、Kernel Models | 計画・述語的状態と必要条件による監視、部分再実行・再計画。LLM以前の原理であり、本実装と同じ保証はない。SRIの旧PDFリンクは取得できず、著者公開全文を確認した。 |
| [Fox et al., ICAPS (2006)](https://cdn.aaai.org/ICAPS/2006/ICAPS06-022.pdf) | Sections 1, 4, 5.1 | 状態・ゴール変更下のLPGによる修復と再計画。評価軸は時間・品質・計画安定性。 |
| [Huang et al., ICML (2022)](https://proceedings.mlr.press/v162/huang22a/huang22a.pdf) | Sections 3.2–3.4, 4 | Translation LMで行動集合へ意味的に変換し、変換後履歴を利用する。Dynamic Exampleも埋め込み検索。行動形式への変換と現在状態での前提条件検証は異なる。 |
| [Raman et al., CAPE](https://arxiv.org/pdf/2211.09935) | Section III、Figure 2、実験節 | 環境側の前提条件エラーを修正プロンプトへ利用。C3はこの論文の忠実再現ではない。 |
| [Lin et al., AAAI (2023)](https://arxiv.org/pdf/2209.00465) | Sections 3.2, 3.3, 4.1 | 物体表は種・位置・姿勢・包含先を符号化。反復デコードと参照ベースKASを、オンラインの実行前検証・実行後修復と区別する。 |

対応先：第2章の記号的監視・修復節と6列比較表。表の本研究欄はローカルの実装・実験に基づく。原典にない優劣や安全性は補っていない。

## 査読者Aへの新規性回答の再整理（2026-10-09）

共著者の提案に沿って、主たる貢献を初期状態に依存するタスク設定とデータセット構築へ変更した。以下はこの変更に必要な関連研究の選択的な再調査であり、網羅的レビューや先取性の証明ではない。検索では `embodied planning benchmark same instruction different initial states`、`benchmark language models planning counterfactual initial state commonsense household 2025 2026` 等を使用した。

| 原典 | 確認箇所 | 今回の記述への反映 |
| --- | --- | --- |
| [Su et al., ActPlan-1K (EMNLP 2024)](https://aclanthology.org/2024.emnlp-main.833/)、[著者公開全文](https://arxiv.org/html/2410.03907v1) | §§3.3–3.4、4.1–4.2 | 通常活動からタスク記述・参照手順を変更した反実仮想活動を扱う。状況に応じて典型的手順を変更する発想を本研究だけの新規性とはしない。 |
| [Chen et al., ADAPT / DynAfford (ACL 2026)](https://aclanthology.org/2026.acl-long.1109/)、[原論文PDF](https://aclanthology.org/2026.acl-long.1109.pdf) | §3.2（冊子p.24191） | 指示・ゴールを固定した初期物体状態への制約導入が明記される。初期状態変更という設計の重複を回答書と本文で認め、操作要否・省略・初期充足時の終了を扱う本データの具体性を説明する。著者名はPDFの Yong-Ching Liang 表記を使用。 |
| [Li et al., Embodied Agent Interface (NeurIPS 2024), 著者公開全文](https://arxiv.org/html/2410.07166v2) | §2、Appendix D | 状態・ゴールを入力し、実行可能性とゴール達成を分けて評価する先行研究として確認。既存の関連研究記述を維持。 |

「既存データセットの多くでは常識的手順と正解が一致する」という頻度比較は未実施であり、主張しない。DynAffordとの関係から、指示固定・初期状態変更という性質だけでは独自性を主張できない。今回の修正は本データセットの評価対象を明確化するものであり、未発見の類似データセットが存在しないという結論ではない。

元データ `dataset/state_change_task/test.json` を直接照合した。シーン1・`Turn on all lightswitches` の `test_task1`–`test_task16` は4個（71、173、261、427）のON/OFF全16通りを含み、ゴールは共通。掲載表の参照列長は順に `test_task1`: 0、`test_task4`: 4、`test_task6`: 4、`test_task16`: 8。`test_task4` と `test_task6` はともに初期部屋kitchenで、OFFのIDのみがそれぞれ261・427と173・427に異なる。`test_task1` はlivingroomであり、全件を初期部屋固定の比較とは記述しない。新しいモデル実行やシミュレータ実験は行っていない。

変更対象：`P45_reply.tex` のA回答、`main.tex` の英文要旨、`sec1.tex` の問題意識・貢献、`sec2.tex` の位置付け、`sec3.tex` の要件、`sec5.tex` の具体例表と構築範囲、`sec6.tex` のまとめ・課題、`references.bib` のADAPT追加。従来の実験値は変更せず、失敗過程の診断はデータセット上で得られた知見として位置付けた。

検証：掲載4例と全16状態の元JSON照合、引用キー・相互参照・ラベル重複、編集箇所の括弧・環境対応、`git diff --check` を確認した。英文要旨は空白区切り400語。査読コメントの引用とBへの回答は編集前と一致する。略語の機械点検はTeXをテキストとして処理した部分的な確認であり、既存の操作名・書誌名・TeX命令等も検出された。今回追加したADAPTは引用論文の固有名として扱った。`latexmk`、`platex`、`pbibtex`、`dvipdfmx` が環境にないため、PDFの再生成と組版確認は未実施。
