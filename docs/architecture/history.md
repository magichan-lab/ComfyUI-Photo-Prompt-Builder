# 履歴データと移行

## SQLite

履歴DBは`data/prompt_history.sqlite3`です。Python標準のSQLiteを使い、追加のpip依存はありません。

| テーブル | 内容 |
| --- | --- |
| `fields` | 9項目の名前 |
| `texts` | 重複を除いた本文 |
| `history` | 項目ごとの本文と表示順 |
| `photo_fields` | Photo ID、項目、本文の関連付け |

一意キーは重複を防ぎ、外部キーは関連付けを保ちます。`history`の削除に連動して不要になった本文が削除されます。インデックスは新着順ページ取得、本文検索、Photo ID検索を支えます。自動保存は対象行だけを更新し、参照ノードは指定IDの組み合わせだけを読み取ります。`photo_fields.photo_id`は長さ制約のない`TEXT`列なので、Photo ID上限を24文字から32文字へ変更してもDB移行は不要です。

## 旧JSONからの初期化

DB未初期化時に`data/prompt_history.json`があれば、最初のアクセスで1つのトランザクションとして移行します。旧JSONのversion 1（文字列履歴）とversion 2（Photo ID関連付け付き）に対応し、順序と関連付けを保ちます。元のJSONは変更しません。旧JSONがなければ`data/prompt_history_template.json`を初期データに使います。SQLite初期化後は、履歴を全削除してもJSONを再取り込みしません。JSONが不正なら未完成のDBを確定せず、修正後に再試行できます。

ComfyUI起動前の初期化には、リポジトリのルートから次を実行します。

```sh
python migrate_history.py
python migrate_history.py --source /path/to/prompt_history.json --database /path/to/prompt_history.sqlite3
```

指定パスはそのスクリプト実行時だけに適用され、ノード本体は`data/prompt_history.sqlite3`を使用します。初期化済みDBを繰り返し上書きしません。旧`history_limit`設定による履歴の削除は行いません。

## Export / Import

Export形式はversion 2のJSONで、9項目それぞれに本文とPhoto ID一覧を含みます。Importは9項目のキー、文字列長、重複、Photo ID形式を検証してから既存の共有履歴全体を置き換えます。不正なデータでは既存DBを変更しません。利用者向けのコマンドとバックアップ時の注意は[README](../../README.ja.md#履歴のバックアップと更新)に記載しています。

SQLiteの`-wal`と`-shm`サイドカーを含むDBファイルはGitとRegistryアーカイブから除外します。ComfyUI稼働中の一貫したバックアップにはJSON Exportを使います。ファイルコピーはDB利用プロセスをすべて停止してから行います。
