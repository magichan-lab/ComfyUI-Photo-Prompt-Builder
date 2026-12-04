# 検証手順

コマンドはリポジトリのルートから実行します。PythonテストのPillowはuvの開発用依存です。

```sh
uv sync --dev
uv run --dev python -m unittest discover -s tests -v
node tests/test_frontend.mjs
node tests/test_image_to_text_frontend.mjs
```

ブラウザーレイアウトの検証には`python3 -m http.server 8000`を実行し、`http://localhost:8000/tests/test_frontend_layout.html`を開きます。ビルダーと参照ノードのPhoto ID欄の幅、候補とサムネイルの重なり順、ズーム時の位置、狭いノードでの追加プロンプト欄、選択・閉じる操作を確認します。

ComfyUIなしで追加UIを確認するには、同じサーバーで`http://localhost:8000/preview/`を開きます。このプレビューは実際のフロントエンドJavaScriptを読み込み、ノードと履歴APIをブラウザー内で模擬します。プレビューの履歴はブラウザーのローカルストレージに保存されます。ボタン配置やダイアログ操作の確認用であり、ComfyUIでの描画、ワークフローのシリアライズ、Pythonノード実行は検証しません。
