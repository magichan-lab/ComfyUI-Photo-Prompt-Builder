# Comfy Registry公開手順

`pyproject.toml`に公開用メタデータとRegistryパッケージ名`photo-prompt-builder`を定義しています。内部ノードIDとは別です。現在のバージョンは公開前に必ず`pyproject.toml`で確認してください。

1. [Comfy Registry](https://registry.comfy.org/)のPublisher ID `magichan`を使用します。`pyproject.toml`の`[tool.comfy].PublisherId`と一致させます。
2. `pyproject.toml`のバージョンとメタデータを確認します。公開済みバージョンは変更できないため、次の公開時には`version`を更新します。
3. [テスト手順](../tests/README.md)を実施します。
4. [Comfy CLI](https://docs.comfy.org/comfy-cli/getting-started)をインストールし、リポジトリのルートで`comfy node publish`を実行します。Registry用APIキーはリポジトリに保存しません。アカウントとキーの準備は[公式公開ガイド](https://docs.comfy.org/registry/publishing)を参照してください。

`.comfyignore`はローカルの履歴DB、画像、テスト、プレビュー、開発資料、Pythonバイトコードを公開アーカイブから除外します。`data/prompt_history_template.json`は、旧JSONがない環境のDB初期データとしてパッケージに残します。
