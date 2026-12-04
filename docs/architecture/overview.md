# 実装の構成

## 主なファイル

| ファイル | 役割 |
| --- | --- |
| [`nodes.py`](../../nodes.py) | 3ノードの定義、入力検証、ラベル付きプロンプトの結合 |
| [`history.py`](../../history.py) | SQLite履歴、Photo ID、旧JSON移行、Export / Import |
| [`api.py`](../../api.py) | ComfyUI HTTP APIと履歴操作 |
| [`images.py`](../../images.py) | Photo IDに対応する画像の保存・取得 |
| [`web/photo_prompt_builder.js`](../../web/photo_prompt_builder.js) | ビルダー・参照ノードの追加UI |
| [`web/image_to_text_save.js`](../../web/image_to_text_save.js) | Image to Text保存ノードの追加UI |
| [`tools/prompt_history_editor.py`](../../tools/prompt_history_editor.py) | ComfyUIなしでSQLite履歴を編集するローカルGUI |

Pythonノードはプロンプトの生成と保存済みPhoto IDの参照を担当します。ブラウザー側の追加UIは履歴ダイアログ、Photo IDの検索・選択、手動保存、プレビューなどを提供します。追加UIは従来のLiteGraph `addWidget`連携を使用するため、ComfyUIのフロントエンド更新時には[レイアウト検証](../tests/README.md)が必要です。

## データの流れ

1. ビルダーは9項目のローカル入力から、空欄と外部ノード接続中の項目を除き、固定の見出しと段落間隔でSTRINGを出力します。
2. `auto_save_history`が有効なら、ビルダーのPython実行時に有効な非空欄を履歴へ保存します。Photo IDを付ける操作はUIの手動保存です。キャッシュでPythonが実行されない場合、履歴も更新されません。
3. Image to Text保存ノードは`tags_json`を検証し、`Manual`なら確認後、`Auto`なら実行時に履歴へ保存します。9項目はすべて文字列、最大8000文字です。`title`は任意で、タイトル由来のPhoto IDはASCII正規化・重複時の連番付与を行います。
4. 参照ノードは実行時に選択されたPhoto IDの組み合わせだけをDBから読み出します。追加プロンプトは出力にのみ適用し、DBには書き込みません。
5. ビルダーに接続された画像生成が完了すると、有効なプロンプト項目が保存済みIDと一致する場合に最初の出力画像を最大256×256ピクセルのPNGサムネイルとして`data/images/`へ保存します。Image to Text保存ノードはこの処理の対象外です。

Photo ID選択欄は保存済みの全組み合わせを取得します。ID数が非常に多い環境では初回読み込みに時間がかかる可能性があります。履歴ダイアログは100件ずつカーソル方式で取得します。DB操作はComfyUIのイベントループ外で実行します。

## 互換性

ComfyUI内部のノードIDは`MagichanLab_PhotoPromptBuilder`、`MagichanLab_PhotoPromptReference`、`MagichanLab_PhotoImageToTextSave`です。旧版のIDからワークフローを移す場合、JSONの`type`またはAPIプロンプトの`class_type`を更新します。`Node name for S&R`もある場合は更新します。`appearance`と`pose`の入力キーは既存ワークフローとの互換性のため維持しています。
