# Photo Prompt Builder for ComfyUI

[日本語版 README](README.ja.md)

Build photography prompts from nine labeled fields, save local history, and reuse combinations by Photo ID. The package adds **Photo Prompt Builder**, **Photo Prompt Reference**, and **Photo Image to Text Save** under `prompt/photo`.

## Installation

After its first Comfy Registry release, search for `photo-prompt-builder` in ComfyUI Manager. To install manually, extract this repository into `ComfyUI/custom_nodes/comfyui-photo-prompt-builder/`, restart ComfyUI, and refresh the browser. The nodes need no additional pip packages.

To use `CLIPTextEncode`, right-click its `text` widget and convert it to an input if necessary. Connect a node's `prompt` output (STRING) to it.

## Build a prompt

Add **Photo Prompt Builder** and fill in any of these fields:

| Field | Content |
| --- | --- |
| Subject | People, age, appearance, build |
| Clothing | Clothes and accessories |
| Hair & Makeup | Hair and makeup |
| Posing | Pose and gesture |
| Expression | Expression and gaze |
| Environment | Location, background, props, time |
| Composition & Camera | Framing, camera position, lens, depth of field |
| Lighting | Light source, direction, contrast, color temperature |
| Finishing | Texture, color grade, mood, style |

Blank fields are omitted. Connecting another node to a field disables its local editor and omits it from this builder's combined prompt. Click **Preview** to copy the prompt without running generation. The output is plain STRING; supply your own model, text encoder, and sampler.

```text
Subject:
A Japanese woman in her 30s

Clothing:
Casual white shirt

Composition & Camera:
Medium shot, eye-level, 50mm lens
```

## Save and reuse Photo IDs

Click **Save** on the builder to save its enabled, nonempty fields under one Photo ID. Leave the ID blank to use the save time (`yymmddHHMMSS`), or enter up to 32 letters, digits, and `!#$%*()+-./:;=?@_~` characters. Saving an existing ID updates its combination; a confirmation appears when existing field text would be replaced. Two default saves in the same second can use the same ID.

Search the Photo ID box and select a saved combination to restore it. Searching alone does not change the selection. **Rename** changes the selected ID, **Delete** removes the ID while retaining its text history, and **Preview** shows the resulting prompt. The `履歴` button beside each field opens its history to apply or delete entries. History is shared by builder nodes in one ComfyUI installation. `auto_save_history` saves nonempty local fields when the builder actually executes; it does not assign a Photo ID. Cached runs do not save history.

**Photo Prompt Reference** reads a saved ID and outputs the same labeled STRING prompt. Select an ID from suggestions or its image gallery. An empty or deleted ID causes an execution error. Its additional prompt input appends text to the selected field for that run without changing saved history. IDs without images remain selectable.

After generating an image connected to a builder with a saved, matching Photo ID, the first output image becomes a thumbnail in `data/images/`. You can also place an image there, such as `data/images/photo-1.jpg`. PNG, JPG, JPEG, WebP, and GIF are supported. Local thumbnails are excluded from Git and Registry packages.

## Create fields from an image or text

Connect a vision or text model's STRING output to **Photo Image to Text Save** → `tags_json`. Ask the model for one JSON object with string values for all nine keys: `subject`, `appearance`, `hair_makeup`, `pose`, `expression`, `environment`, `composition`, `lighting`, and `finishing`. Use an empty string for unknown details. An optional `title` supplies the Photo ID. Invalid JSON, extra keys, values over 8000 characters, or nine empty values are rejected. A complete JSON code fence or a missing outer brace is accepted if the result is valid JSON.

Start with the [Image2Text workflow](workflows/Qwen3.5-9B-Image2Text.json) or [Text2Text workflow](workflows/Qwen3.5-9B-Text2Text.json). Both use [Comfy-Org's Qwen3.5-9B model](https://huggingface.co/Comfy-Org/Qwen3.5/resolve/main/text_encoders/qwen3.5_9b_bf16.safetensors), which you must put in `ComfyUI/models/text_encoders/`. For Image2Text, select an image in **Load Image**. For Text2Text, enter the source prompt in **1. Source prompt (edit here)**. The default `Manual` mode lets you review the result before clicking **Save**; `Auto` saves during execution. If validation fails, inspect **Converted JSON** and adjust the model settings.

With a blank `photo_id`, the node derives an ID from `title`, or from the execution time if no usable title exists. Title IDs are normalized to ASCII, limited to 32 characters, and suffixed when already used. Explicit IDs follow the builder's character and length rules. `overwrite` defaults to Off: `Auto` rejects conflicts, while `Manual` asks before replacing an ID. This save node does not create gallery thumbnails; use the builder for that.

## History, backup, and upgrades

History is stored in `data/prompt_history.sqlite3` inside the installed node folder. Back it up before reinstalling. While ComfyUI runs, export a consistent JSON backup and import it with:

```sh
curl -fS http://127.0.0.1:8188/magichanlab_photo_prompt/history/export -o photo-prompt-history.json
curl -fS -X POST -H 'Content-Type: application/json' --data-binary @photo-prompt-history.json http://127.0.0.1:8188/magichanlab_photo_prompt/history/import
```

**Import replaces all shared history.** Export first, then refresh the ComfyUI browser page after importing. Change port `8188` if needed. To copy the database files directly, stop ComfyUI and other database users first. In Google Colab, export to persistent storage before a runtime reset; keep the live SQLite database on local storage.

An existing `data/prompt_history.json` is imported automatically on first database access and retained unchanged. To initialize it before starting ComfyUI, run `python migrate_history.py`. An existing SQLite database needs no migration for the change from 24 to 32 character Photo IDs. If updating an older Git checkout that tracks `data/prompt_history.json`, copy it outside the repository before pulling, then restore it to `data/` before first SQLite access.

To edit history without ComfyUI, run `python3 tools/prompt_history_editor.py`. It uses Python's `tkinter`. To open another existing database, pass its path or use `--database`. For text drag and drop, install `tools/requirements.txt` into the editor's Python environment. Pasting tagged prompts works without that optional package. Back up before deleting history or IDs.

Older saved workflows may need custom node `type` (or API `class_type`) changed to `MagichanLab_PhotoPromptBuilder`, `MagichanLab_PhotoPromptReference`, or `MagichanLab_PhotoImageToTextSave`. Update `Node name for S&R` too if present. The included workflows already use these IDs.

Use this node on a trusted ComfyUI instance: anyone with access to its HTTP API can read or change shared history. The extra browser controls use ComfyUI's classic node interface and may behave differently in Nodes 2.0-only builds.

## License

MIT. See [LICENSE](LICENSE).
