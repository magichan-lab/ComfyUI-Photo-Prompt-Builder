// Exercise the actual extension with a minimal DOM/ComfyUI adapter.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';

class Element {
  constructor(tag) {
    this.tag = tag;
    this.style = { setProperty(name, value) { this[name] = value; } };
    this.value = '';
    this.children = [];
    this.listeners = {};
    this.dataset = {};
  }
  append(...children) {
    children.forEach(child => { child.parent = this; });
    this.children.push(...children);
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  setAttribute() {}
  addEventListener(name, callback) { this.listeners[name] = callback; }
  querySelectorAll(tag) { return this.children.filter(child => child.tag === tag); }
  contains(target) { return this === target || this.children.some(child => child.contains?.(target)); }
  focus() { documentMock.activeElement = this; this.listeners.focus?.(); }
}
class TextAreaElement extends Element {}
const body = new Element('body');
const calls = [];
const events = new Map();
let thumbnailAttempts = 0;
const entries = Array.from({ length: 205 }, (_, i) => `Entry ${i}`);
let extension;
const documentMock = { body, activeElement: null,
  createElement: tag => tag === 'textarea' ? new TextAreaElement(tag) : new Element(tag) };
const context = vm.createContext({
  URLSearchParams,
  setTimeout,
  HTMLTextAreaElement: TextAreaElement,
  queueMicrotask,
  document: documentMock,
  window: { confirm: () => true, addEventListener() {} },
  app: { registerExtension(value) { extension = value; } },
  api: { addEventListener(name, callback) { events.set(name, callback); }, async fetchApi(path, options) {
    calls.push({ path, options });
    if (path.endsWith('/generation_thumbnail')) {
      thumbnailAttempts++;
      return thumbnailAttempts === 1
        ? { status: 202, ok: true }
        : { status: 200, ok: true, json: async () => ({ saved_photo_ids: ['photo-1'] }) };
    }
    const query = new URL(path, 'http://localhost').searchParams;
    if (query.has('field')) {
      const start = Number(query.get('before') || 0);
      return { ok: true, json: async () => ({
        items: entries.slice(start, start + 100),
        has_photo_id: entries.slice(start, start + 100).map((_, i) => (start + i) % 2 === 0),
        next_cursor: start + 100 < entries.length ? start + 100 : null,
      }) };
    }
    if (path.endsWith('/history') && options?.body) {
      const payload = JSON.parse(options.body);
      const savedPhotoId = payload.photo_id || 'photo-1';
      const saved = Object.fromEntries(Object.entries(payload.entries)
        .filter(([field, value]) => payload.enabled[field] && value));
      return { ok: true, json: async () => ({
        photo_ids: { [savedPhotoId]: saved }, saved_photo_id: savedPhotoId,
      }) };
    }
    return { ok: true, json: async () => ({ photo_ids: {}, saved_photo_id: 'photo-1' }) };
  } },
});
const source = await readFile(new URL('../web/photo_prompt_builder.js', import.meta.url), 'utf8');
vm.runInContext(source.replace(/^import .*;\r?\n/gm, ''), context);
extension.setup();
const { openHistory, saveCurrent, compose, fields } = vm.runInContext('({openHistory, saveCurrent, compose, fields: FIELDS})', context);
class Builder {
  constructor() {
    this.widgets = fields.map(([name]) => ({ name, value: '', element: new TextAreaElement('textarea') }));
    this.widgets.push({ name: 'auto_save_history', value: true }, { name: 'photo_id', value: '' });
    this.size = [430, 760];
    this.inputs = fields.map(([name]) => ({ name, link: null }));
  }
  addDOMWidget(name, type, element, options) {
    const widget = { name, type, element, options };
    this.widgets.push(widget);
    return widget;
  }
  computeSize() {
    const labelHeight = this.widgets.slice(0, fields.length).reduce((height, widget) =>
      height + Math.max(0, (widget.options?.getMinHeight?.() ?? 80) - 80), 0);
    return [430, 760 + labelHeight + this.inputs.filter(input => input.link != null).length * 30];
  }
  setSize(size) { this.size = size; }
}
await extension.beforeRegisterNodeDef(Builder, { name: 'MagichanLab_Krea2PhotoPromptBuilder' });
const node = new Builder();
node.onNodeCreated();
const photoWidget = node.widgets.find(widget => widget.name === 'photo_id');
const oldValues = fields.flatMap(() => ['', true]);
oldValues.push(true, 100, 'legacy-photo');
photoWidget.value = 100; // Value assigned by the old positional serialization.
node.onConfigure({ widgets_values: oldValues });
assert.equal(photoWidget.value, 'legacy-photo');
assert.equal(node.photoControls.input.value, 'legacy-photo');
assert.equal(oldValues[10], 'legacy-photo');
assert.equal(oldValues.length, 11);
const currentValues = fields.map(() => '');
currentValues.push(true, '123');
photoWidget.value = '123';
node.onConfigure({ widgets_values: currentValues });
assert.equal(photoWidget.value, '123');
assert.equal(currentValues.length, 11);
assert.ok(calls[0].path.endsWith('?include_history=0'));
console.log('PASS: legacy workflow Photo ID restoration and current serialization');

const subjectControl = node.connectionControls.subject;
for (const [index, [, label]] of fields.entries()) {
  const fieldWidget = node.widgets[index];
  assert.equal(fieldWidget.element.children[0].textContent, label);
  assert.equal(fieldWidget.element.children[1].children[0], node.connectionControls[fields[index][0]].textarea);
  assert.equal(fieldWidget.element.style['--comfy-widget-min-height'], '124px');
  assert.equal(fieldWidget.options.getMinHeight(), 124);
  assert.ok(fieldWidget.options.getMinHeight() >=
    parseInt(fieldWidget.element.style.minHeight, 10) + 20);
}
assert.equal(node.size[1], 1156);
assert.equal(subjectControl.textarea.disabled, false);
node.inputs[0].link = 42;
node.onConnectionsChange();
await new Promise(resolve => setImmediate(resolve));
assert.equal(subjectControl.textarea.disabled, true);
assert.equal(subjectControl.button.disabled, true);
assert.match(subjectControl.status.textContent, /外部ノード接続中/);
assert.equal(subjectControl.status.style.display, 'block');
assert.equal(node.size[1], 1186);
node.widgets[0].value = 'Stale local value';
assert.equal(compose(node), '');
await saveCurrent(node);
const connectedSave = calls.findLast(call => call.path.endsWith('/history') && call.options);
assert.equal(JSON.parse(connectedSave.options.body).enabled.subject, false);
assert.equal(JSON.parse(connectedSave.options.body).entries.subject, '');
node.inputs[0].link = null;
node.onConnectionsChange();
await new Promise(resolve => setImmediate(resolve));
assert.equal(subjectControl.textarea.disabled, false);
assert.equal(subjectControl.status.style.display, 'none');
console.log('PASS: connection controls field editing and node size');

function actions() { return body.children.at(-1).children[0].children[2].children; }
async function click(label) {
  const button = actions().find(child => child.textContent === label);
  assert.ok(button, `Missing ${label}`);
  await button.listeners.click();
  await new Promise(resolve => setImmediate(resolve));
}
await openHistory(node, 'subject', 'Subject');
const historyContent = body.children.at(-1).children[0].children[1];
assert.ok(historyContent.children[0].children[0].textContent.includes('With Photo ID'));
const historyRows = historyContent.children[1].children;
assert.notEqual(historyRows[0].style.color, historyRows[1].style.color);
assert.ok(historyRows[0].title.startsWith('Photo IDあり'));
assert.ok(historyRows[1].title.startsWith('Photo IDなし'));
const assignedColor = historyRows[0].style.color;
const assignedBorder = historyRows[0].style.borderLeft;
await historyRows[1].listeners.click();
assert.equal(historyRows[0].style.color, assignedColor);
assert.equal(historyRows[0].style.borderLeft, assignedBorder);
assert.notEqual(historyRows[0].style.background, historyRows[1].style.background);
assert.equal(historyContent.children[2].textContent, 'Entry 1');
console.log('PASS: Photo ID status colors, legend and selection preview');
assert.ok(!actions().some(child => child.textContent === 'Previous page'));
await click('Next page');
assert.ok(calls.at(-1).path.includes('before=100'));
await click('Next page');
assert.ok(calls.at(-1).path.includes('before=200'));
assert.ok(!actions().some(child => child.textContent === 'Next page'));
await click('Use selected');
assert.equal(node.widgets[0].value, 'Entry 200');
await openHistory(node, 'subject', 'Subject');
await click('Next page');
await click('Previous page');
assert.ok(!calls.at(-1).path.includes('before='));
await click('Delete selected');
const deletion = calls.find(call => call.path.endsWith('/delete'));
assert.deepEqual(JSON.parse(deletion.options.body), { field: 'subject', value: 'Entry 0' });
console.log('PASS: history page navigation, selection and deletion');

photoWidget.value = 'photo-1';
await saveCurrent(node);
const save = calls.findLast(call => call.path.endsWith('/history') && call.options);
assert.ok(save);
assert.ok(!Object.hasOwn(JSON.parse(save.options.body), 'limit'));
assert.equal(JSON.parse(save.options.body).entries.subject, 'Entry 200');
console.log('PASS: save payload omits the removed retention limit');

photoWidget.value = 'photo(1)';
await saveCurrent(node);
const parenthesizedSave = calls.findLast(call => call.path.endsWith('/history') && call.options);
assert.equal(JSON.parse(parenthesizedSave.options.body).photo_id, 'photo(1)');
console.log('PASS: Photo ID accepts parentheses when saving');

photoWidget.value = 'a'.repeat(32);
await saveCurrent(node);
const longIdSave = calls.findLast(call => call.path.endsWith('/history') && call.options);
assert.equal(JSON.parse(longIdSave.options.body).photo_id, 'a'.repeat(32));
photoWidget.value = 'a'.repeat(33);
const beforeInvalidSave = calls.length;
await saveCurrent(node);
assert.equal(calls.length, beforeInvalidSave);
console.log('PASS: Photo ID accepts 32 characters and rejects 33');

photoWidget.value = '';
await saveCurrent(node);
assert.equal(photoWidget.value, 'photo-1');
events.get('execution_success')({ detail: { prompt_id: 'completed-prompt' } });
await new Promise(resolve => setTimeout(resolve, 300));
const thumbnail = calls.find(call => call.path.endsWith('/generation_thumbnail'));
assert.deepEqual(JSON.parse(thumbnail.options.body), { prompt_id: 'completed-prompt' });
assert.equal(thumbnailAttempts, 2);
console.log('PASS: completed prompt triggers thumbnail save with its prompt ID');

const { syncPhotoIds } = vm.runInContext('({syncPhotoIds})', context);
syncPhotoIds({ 'photo-1': { subject: 'Original' }, 'photo-2': { subject: 'Other' } });
const builderAutocomplete = node.photoControls.autocomplete;
assert.equal(builderAutocomplete.root.children[0], builderAutocomplete.input);
assert.equal(node.widgets.find(item => item.name === 'Photo ID selection').options.getHeight(), 56);
builderAutocomplete.input.focus();
assert.equal(builderAutocomplete.list.style.display, 'block');
builderAutocomplete.list.children.find(item => item.textContent.startsWith('photo-1')).listeners.click();
assert.equal(builderAutocomplete.input.value, 'photo-1');
assert.equal(builderAutocomplete.input.style.color, '#8fd4ff');
assert.equal(builderAutocomplete.list.style.display, 'none');
const selectedOption = () => {
  builderAutocomplete.input.focus();
  return builderAutocomplete.list.children.find(option => option.textContent.startsWith('photo-1'));
};
assert.equal(node.widgets[0].value, 'Original');
assert.equal(selectedOption().textContent, 'photo-1');
node.widgets[0].value = 'Changed';
subjectControl.textarea.listeners.input();
assert.equal(selectedOption().textContent, 'photo-1 [Edited]');
assert.equal(node.photoControls.selectedId, 'photo-1');
assert.equal(photoWidget.value, 'photo-1');
assert.equal(builderAutocomplete.input.style.color, '#ffd58a');
assert.equal(builderAutocomplete.input.value, 'photo-1 [Edited]');
node.widgets[0].value = 'Original';
node.widgets[0].callback('Original');
assert.equal(selectedOption().textContent, 'photo-1');
assert.equal(builderAutocomplete.input.value, 'photo-1');
assert.equal(builderAutocomplete.input.style.color, '#8fd4ff');
builderAutocomplete.list.children.find(item => item.textContent === 'photo-2').listeners.click();
assert.equal(node.widgets[0].value, 'Other');
assert.equal(builderAutocomplete.input.value, 'photo-2');
selectedOption().listeners.click();
node.widgets[0].value = 'Changed again';
subjectControl.textarea.listeners.input();
await saveCurrent(node);
assert.equal(selectedOption().textContent, 'photo-1');
assert.equal(builderAutocomplete.input.style.color, '#8fd4ff');
assert.equal(builderAutocomplete.input.value, 'photo-1');
console.log('PASS: selected Photo ID marks edits and clears after revert, save, or selection');
syncPhotoIds({ 'photo-1': { subject: 'Original' }, 'photo-2': { subject: 'Other' } });
builderAutocomplete.input.value = 'PHOTO-2';
builderAutocomplete.input.listeners.input();
assert.equal(builderAutocomplete.list.children.length, 1);
assert.equal(node.photoControls.selectedId, 'photo-1');
assert.equal(builderAutocomplete.input.style.color, '#b9c3d0');
builderAutocomplete.input.listeners.keydown({ key: 'ArrowDown', preventDefault() {} });
builderAutocomplete.input.listeners.keydown({ key: 'Enter', preventDefault() {} });
assert.equal(node.photoControls.selectedId, 'photo-2');
assert.equal(builderAutocomplete.input.value, 'photo-2');
assert.equal(builderAutocomplete.input.style.color, '#8fd4ff');
assert.equal(builderAutocomplete.list.style.display, 'none');
builderAutocomplete.input.focus();
builderAutocomplete.input.listeners.keydown({ key: 'Escape' });
assert.equal(builderAutocomplete.list.style.display, 'none');
console.log('PASS: autocomplete keyboard selection and dismissal');

class Reference {
  constructor() {
    this.widgets = [
      { name: 'photo_id', value: '(Select Photo ID)' },
      { name: 'additional_tag', value: 'Subject' },
      { name: 'additional_prompt', value: '' },
    ];
    this.size = [320, 100];
  }
  addDOMWidget(name, type, element, options) {
    const widget = { name, type, element, options };
    this.widgets.push(widget);
    return widget;
  }
  computeSize() {
    return [320, 60 + this.widgets.reduce((height, item) =>
      height + (item.options?.getHeight?.() ?? 0), 0)];
  }
  setSize(size) { this.size = size; }
}
await extension.beforeRegisterNodeDef(Reference, { name: 'MagichanLab_Krea2PhotoPromptReference' });
const reference = new Reference();
reference.onNodeCreated();
syncPhotoIds({ 'photo-1': { subject: 'Original' }, 'photo-2': { subject: 'Other' } });
assert.equal(reference.widgets[0].type, 'hidden');
assert.equal(reference.referenceAutocomplete.root.children[0], reference.referenceAutocomplete.input);
assert.ok(reference.size[1] >= reference.computeSize()[1]);
assert.equal(reference.referenceAutocomplete.input.style.color, '#b9c3d0');
reference.referenceAutocomplete.input.focus();
reference.referenceAutocomplete.list.children.find(item => item.textContent === 'photo-2').listeners.click();
assert.equal(reference.widgets[0].value, 'photo-2');
assert.equal(reference.referenceAutocomplete.input.value, 'photo-2');
assert.equal(reference.referenceAutocomplete.input.style.color, '#8fd4ff');
reference.referenceAutocomplete.input.value = 'PHOTO-1';
reference.referenceAutocomplete.input.listeners.input();
assert.equal(reference.widgets[0].value, 'photo-2');
assert.equal(reference.referenceAutocomplete.input.style.color, '#b9c3d0');
assert.equal(reference.referenceAutocomplete.list.children.length, 1);
console.log('PASS: reference Photo ID selection, search, and node height');
