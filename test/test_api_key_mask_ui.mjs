import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

let extension;
const context = { app: { registerExtension: value => { extension = value; } } };
vm.createContext(context);
vm.runInContext(fs.readFileSync(new URL("../js/llai_api_key_mask.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "").replaceAll("export function", "function"), context);
const { maskApiKey, protectApiKeys, bindMaskedInput } = context;
const key = "sk-abcdef0123456789";
for (const value of ["", "a", "123456", "1234567", key, "x".repeat(128)]) {
    assert.equal(maskApiKey(value), value.slice(0, 6) + "*".repeat(Math.max(0, value.length - 6)));
    assert.equal(maskApiKey(value).length, value.length);
}

class Input {
    value = "";
    selectionStart = 0;
    selectionEnd = 0;
    listeners = new Map();
    addEventListener(type, listener) {
        const listeners = this.listeners.get(type) || [];
        listeners.push(listener); this.listeners.set(type, listeners);
    }
    setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
    fire(type, detail = {}) {
        const event = { ...detail, preventDefault() { this.prevented = true; },
            stopImmediatePropagation() { this.stopped = true; } };
        for (const listener of this.listeners.get(type) || []) {
            listener(event); if (event.stopped) break;
        }
        return event;
    }
    edit(start, end, text, inputType = "insertText") {
        this.setSelectionRange(start, end);
        this.fire("beforeinput", { inputType, data: inputType.startsWith("delete") ? null : text });
        let from = start, to = end;
        if (start === end && inputType === "deleteContentBackward") from--;
        if (start === end && inputType === "deleteContentForward") to++;
        this.value = this.value.slice(0, from) + text + this.value.slice(to);
        this.setSelectionRange(from + text.length, from + text.length);
        this.fire("input", { inputType });
    }
}

// Use the same .value getter/setter shape as DOM-backed ComfyUI widgets.
const input = new Input(); input.value = key;
let callbackKey;
const domWidget = { name: "apikey", inputEl: input,
    get value() { return input.value; }, set value(value) { input.value = value; },
    callback(value) { callbackKey = value; } };
const node = { widgets: [domWidget, { name: "prompt", value: key }], setDirtyCanvas() {} };
protectApiKeys(node);
assert.equal(input.value, maskApiKey(key));
assert.equal(domWidget.value, key);
assert.equal(node.widgets[1].value, key, "prompt text must be untouched");
// Existing input/change handlers must never submit the displayed stars.
input.addEventListener("input", () => { domWidget.value = input.value; });
input.addEventListener("change", () => { domWidget.value = input.value; });
input.edit(8, 10, "XY");
let expected = key.slice(0, 8) + "XY" + key.slice(10);
assert.equal(domWidget.value, expected);
assert.equal(callbackKey, expected);
assert.equal(input.value, maskApiKey(expected));
const undo = input.fire("beforeinput", { inputType: "historyUndo" });
assert.equal(undo.prevented, true);
assert.equal(domWidget.value, key);
assert.equal(input.value, maskApiKey(key));
input.fire("beforeinput", { inputType: "historyRedo" });
assert.equal(domWidget.value, expected);
assert.equal(input.value, maskApiKey(expected));
input.edit(10, 10, "", "deleteContentBackward");
expected = expected.slice(0, 9) + expected.slice(10);
assert.equal(domWidget.value, expected, "backspace in the masked tail removes the selected real character");
input.edit(7, 7, "", "deleteContentForward");
expected = expected.slice(0, 7) + expected.slice(8);
assert.equal(domWidget.value, expected);
input.fire("change");
assert.equal(domWidget.value, expected);
input.setSelectionRange(6, 9);
const paste = input.fire("paste", { clipboardData: { getData: () => "PASTED" } });
expected = expected.slice(0, 6) + "PASTED" + expected.slice(9);
assert.equal(paste.prevented, true);
assert.equal(domWidget.value, expected);
assert.equal(input.value, maskApiKey(expected));
input.edit(0, input.value.length, "", "deleteContentBackward");
assert.equal(domWidget.value, "");
assert.equal(input.value, "");
input.setSelectionRange(0, 0);
input.fire("paste", { clipboardData: { getData: () => key } });
assert.equal(domWidget.value, key);
assert.equal(input.value, maskApiKey(key));
// Loading another workflow/programmatically replacing the key updates both layers.
domWidget.value = "new-key-0123456789";
protectApiKeys(node);
assert.equal(input.value, "new-ke************");
assert.equal(domWidget.value, "new-key-0123456789");
assert.equal(JSON.parse(JSON.stringify(node.widgets.map(w => w.value)))[0], domWidget.value);

// Single-line canvas widgets render a mask and edit through LiteGraph's prompt.
const modern = { name: "api_key", value: key, drawWidget() {},
    drawTruncatingText(ctx) { ctx.fillText(this._displayValue); } };
const modernNode = { widgets: [modern] };
protectApiKeys(modernNode);
let drawn;
modern.drawTruncatingText({ fillText: value => { drawn = value; } });
assert.equal(drawn, maskApiKey(key));
assert.equal(modern.value, key);
let commit;
const promptInput = new Input();
const canvas = { prompt(label, value, callback) {
    assert.equal(value, maskApiKey(key));
    promptInput.value = value; commit = callback;
    return { querySelector: () => promptInput };
} };
modern.onClick({ e: {}, canvas });
promptInput.edit(6, 8, "ZZ");
assert.equal(modern.value, key, "editing a prompt does not commit before OK");
commit(promptInput.value);
assert.equal(modern.value, key.slice(0, 6) + "ZZ" + key.slice(8));
assert.equal(promptInput.value, maskApiKey(modern.value));

// Plain widgets on older LiteGraph use the same masking rule on the canvas.
let legacyText;
const legacy = { name: "api_key", value: key };
protectApiKeys({ widgets: [legacy] });
legacy.draw({ save() {}, restore() {}, beginPath() {}, roundRect() {}, fill() {}, stroke() {},
    rect() {}, clip() {}, fillText: text => { legacyText = text; } }, {}, 400, 10, 20);
assert.equal(legacyText, maskApiKey(key));
assert.equal(legacy.value, key);

// Scope protection to this plugin and cover creation, reload and short keys.
class PluginNode {
    constructor() { this.widgets = [{ name: "apikey", value: key, drawWidget() {} }]; }
    onNodeCreated() { return "created"; }
    onConfigure() { return "configured"; }
}
extension.beforeRegisterNodeDef(PluginNode, { category: "ComfyUI_LLAI_API" });
const created = new PluginNode();
assert.equal(created.onNodeCreated(), "created");
assert.equal(created.widgets[0]._displayValue, maskApiKey(key));
created.widgets[0].value = "short";
assert.equal(created.onConfigure(), "configured");
assert.equal(created.widgets[0]._displayValue, "short");
class OtherNode {}
extension.beforeRegisterNodeDef(OtherNode, { category: "third_party" });
assert.equal(OtherNode.prototype.onNodeCreated, undefined);
class CategoryNode extends OtherNode {}
extension.beforeRegisterNodeDef(CategoryNode, { category: "🍐LLAI/Grok" });
assert.equal(typeof CategoryNode.prototype.onNodeCreated, "function");

// Autofill can arrive without beforeinput; still mask it and submit the real key.
const autofill = new Input(); let autoKey = "";
bindMaskedInput(autofill, () => autoKey, value => { autoKey = value; });
autofill.value = key; autofill.fire("input");
assert.equal(autoKey, key);
assert.equal(autofill.value, maskApiKey(key));
console.log("API key masking UI tests passed");
