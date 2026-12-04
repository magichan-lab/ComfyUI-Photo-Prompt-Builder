# Photo Prompt Builder for ComfyUI

[English README](README.md)

写真用プロンプトをラベル付きの9項目で組み立て、入力履歴をローカルに保存し、Photo IDで組み合わせを再利用できるComfyUIカスタムノードです。`prompt/photo`カテゴリに **Photo Prompt Builder**、**Photo Prompt Reference**、**Photo Image to Text Save** が追加されます。

## インストール

Comfy Registryで初回公開した後は、ComfyUI Managerで`photo-prompt-builder`を検索してインストールできます。手動で導入する場合は、このリポジトリを`ComfyUI/custom_nodes/comfyui-photo-prompt-builder/`に展開し、ComfyUIを再起動してブラウザーを更新してください。ノード用の追加pip依存はありません。

`CLIPTextEncode`の`text`入力ポートが表示されない場合は、`text`ウィジェットを右クリックして入力に変換します。ノードの`prompt`出力（STRING）を接続してください。

## プロンプトを作る

**Photo Prompt Builder**を追加し、必要な項目を入力します。

| 項目 | 入力する内容 |
| --- | --- |
| Subject | 人物、年齢、容姿、体格 |
| Clothing | 服装、アクセサリー |
| Hair & Makeup | 髪型、メーク |
| Posing | ポーズ、しぐさ |
| Expression | 表情、視線 |
| Environment | 場所、背景、小道具、時間帯 |
| Composition & Camera | 構図、カメラ位置、レンズ、被写界深度 |
| Lighting | 光源、方向、コントラスト、色温度 |
| Finishing | 質感、色調、雰囲気、写真スタイル |

空欄は出力されません。ほかのノードを接続した項目はローカルの編集欄が無効になり、このビルダーの結合プロンプトから除外されます。**Preview**を押すと、生成を実行せずに結果を確認・コピーできます。出力は通常のSTRINGです。モデル、テキストエンコーダー、サンプラーは別途用意してください。

```text
Subject:
A Japanese woman in her 30s

Clothing:
Casual white shirt

Composition & Camera:
Medium shot, eye-level, 50mm lens
```

## Photo IDで保存・再利用する

ビルダーの**Save**を押すと、有効な非空欄を1つのPhoto IDとして保存します。IDが空欄なら保存時刻（`yymmddHHMMSS`）を使います。手入力には英数字と`!#$%*()+-./:;=?@_~`が使用でき、最大32文字です。同じIDを保存すると組み合わせを更新し、既存項目の内容を置き換える場合は確認が表示されます。同じ秒に既定IDで保存すると同じIDになる場合があります。

Photo ID欄で検索して候補を選ぶと、保存した組み合わせを復元できます。検索入力だけでは選択中のIDは変わりません。**Rename**は選択中のIDを変更し、**Delete**は履歴の本文を残してIDだけを削除します。各入力欄の「履歴」ボタンから、履歴の適用・削除ができます。履歴は同じComfyUI環境のビルダーノード間で共有されます。`auto_save_history`はビルダーが実際に実行された際にローカルの非空欄を保存しますが、Photo IDは付けません。キャッシュされた実行では保存されません。

**Photo Prompt Reference**は選択したPhoto IDを読み取り、同じ形式のSTRINGプロンプトを出力します。候補または画像一覧からIDを選択してください。未選択・削除済みIDは実行時にエラーになります。追加プロンプト欄の文字列は指定した項目にその実行時だけ追記され、保存済み履歴は変わりません。画像のないIDも選択できます。

保存済みPhoto IDの内容と一致するプロンプトでビルダーに接続した画像を生成すると、最初の出力画像が`data/images/`にサムネイルとして保存されます。`data/images/photo-1.jpg`のように画像を手動で置くこともできます。対応形式はPNG、JPG、JPEG、WebP、GIFです。ローカル画像はGitと公開パッケージから除外されます。

## 画像や文章から9項目を作る

画像解析または文章生成モデルのSTRING出力を、**Photo Image to Text Save**の`tags_json`に接続します。モデルには、`subject`、`appearance`、`hair_makeup`、`pose`、`expression`、`environment`、`composition`、`lighting`、`finishing`の9キーを文字列値で持つJSONオブジェクトを1つ返すよう指示してください。不明な項目は空文字にします。任意の`title`でPhoto IDを指定できます。不正なJSON、余分なキー、8000文字を超える値、全項目が空のデータは保存されません。JSONコードブロックや外側の波括弧が欠けた出力も、補正後に正しいJSONなら受け付けます。

[Image2Textワークフロー](workflows/Qwen3.5-9B-Image2Text.json)と[Text2Textワークフロー](workflows/Qwen3.5-9B-Text2Text.json)から始められます。どちらも[Comfy-OrgのQwen3.5-9Bモデル](https://huggingface.co/Comfy-Org/Qwen3.5/resolve/main/text_encoders/qwen3.5_9b_bf16.safetensors)を使います。モデルを`ComfyUI/models/text_encoders/`に配置してください。Image2Textでは**Load Image**で画像を選び、Text2Textでは**1. Source prompt (edit here)**に元の文章を入力します。初期設定の`Manual`では結果を確認してから**Save**を押します。`Auto`は実行時に保存します。JSON検証エラーが出たら**Converted JSON**を確認し、モデル設定を調整して再実行してください。

`photo_id`が空欄の場合はJSONの`title`からIDを作り、使用可能なタイトルがなければ実行時刻を使います。タイトル由来のIDはASCIIに正規化して32文字に制限し、重複時は連番を付けます。手入力IDにはビルダーと同じ文字・長さ制限があります。`overwrite`は初期値Offで、競合時に`Auto`はエラー、`Manual`は上書き確認を表示します。この保存ノードは画像一覧のサムネイルを作りません。サムネイル生成にはビルダーを使用します。

## 履歴のバックアップと更新

履歴はインストール先の`data/prompt_history.sqlite3`に保存されます。再インストール前にバックアップしてください。ComfyUI実行中は、次のJSON Export / Importを使用できます。

```sh
curl -fS http://127.0.0.1:8188/magichanlab_photo_prompt/history/export -o photo-prompt-history.json
curl -fS -X POST -H 'Content-Type: application/json' --data-binary @photo-prompt-history.json http://127.0.0.1:8188/magichanlab_photo_prompt/history/import
```

**Importは共有履歴全体を置き換えます。** 事前にExportし、Import後はComfyUIのブラウザー画面を更新してください。必要に応じてポート`8188`を変更します。DBファイルを直接コピーする場合は、ComfyUIとほかのDB利用プロセスを先に停止してください。Google Colabではランタイムのリセット前に永続ストレージへExportし、稼働中のSQLiteはローカルストレージに置きます。

旧版の`data/prompt_history.json`があれば、初回DBアクセス時に自動移行し、元ファイルは残します。ComfyUI起動前に移行するには`python migrate_history.py`を実行します。Photo IDの上限が24文字から32文字に変わった際、既存のSQLite DBに移行操作は不要です。古いGitチェックアウトで`data/prompt_history.json`が追跡対象の場合は、更新前にリポジトリ外へコピーし、更新後の初回DBアクセス前に`data/`へ戻してください。

ComfyUIを起動せずに履歴を編集する場合は、`python3 tools/prompt_history_editor.py`を実行します。Pythonの`tkinter`が必要です。別の既存DBは、パスを引数か`--database`で指定できます。テキストのドラッグ＆ドロップを使う場合だけ、エディターを起動するPython環境に`tools/requirements.txt`をインストールしてください。追加パッケージなしでもタグ付きテキストの貼り付けは使用できます。削除操作の前にはバックアップを取ってください。

旧版ワークフローでカスタムノードが見つからない場合は、JSONの`type`（API形式では`class_type`）を`MagichanLab_PhotoPromptBuilder`、`MagichanLab_PhotoPromptReference`、`MagichanLab_PhotoImageToTextSave`の該当IDに変更してください。`Node name for S&R`もあれば更新します。同梱ワークフローは更新済みです。

共有履歴はComfyUIのHTTP APIから読み書きできるため、信頼できる環境で使ってください。追加のブラウザー操作機能はComfyUIの従来型ノードUIを使っており、Nodes 2.0専用環境では動作が異なる可能性があります。

## ライセンス

MITライセンスです。詳しくは[LICENSE](LICENSE)を参照してください。
