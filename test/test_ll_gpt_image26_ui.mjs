import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

let extension;
const source = fs.readFileSync(new URL("../js/llai_gpt_image26.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "").replace("export function", "function");
vm.runInNewContext(source, { app: { registerExtension: e => { extension = e; } }, queueMicrotask });
class Node {
    constructor() {
        this.widgets = Object.entries({ model: "gpt-image-2.6-sunburst", apikey: "test", prompt: "猫",
            generation_mode: "原图", ratio: "16:9", size: "2K", quality: "max", complexity: "low",
            transparent: true, frame_count: 9, frame_duration_ms: 200, svg_model: "gpt-6-luna",
            svg_reasoning: "low", seed: 123, control_after_generate: "fixed", timeout: 1800 })
            .map(([name, value]) => ({ name, value, type: "combo", options: {}, computeSize: () => [120,20],
                inputEl: { style: {} } }));
        this.inputs = Array.from({ length: 16 }, (_, i) => ({ name: `image${i+1}`, type: "IMAGE", link: i === 0 ? 0 : null }));
        this.disconnected = [];
        this.size = [400, 700];
    }
    addWidget(type, name, value, callback, options) {
        const w = { type, name, value, callback, options }; this.widgets.push(w); return w;
    }
    addOutput(name, type) { this.outputs.push({name, type}); }
    computeSize() { return [350, 650]; }
    setSize(size) { this.size = size; this.onResize?.(size); }
    onResize(size) { this.lastResize = [...size]; return "original-resize"; }
    setDirtyCanvas() {}
    disconnectInput(index) {
        this.disconnected.push(index);
        this.inputs[index].link = null;
        this.inputs[index]._floatingLinks?.clear();
        this.onConnectionsChange?.(1, index, false);
    }
    onConnectInput(slot) { return this.inputs[slot]?.name !== "blocked_by_original"; }
    configure(info) {
        if (info.inputs) this.inputs = structuredClone(info.inputs);
        info.widgets_values.forEach((value, i) => { this.widgets[i].value = value; });
        this.onConfigure?.(info);
    }
    serialize() { return { widgets_values: this.widgets.filter(w => w.serialize !== false).map(w => w.value), inputs: structuredClone(this.inputs) }; }
}
extension.beforeRegisterNodeDef(Node, { name: "LLGPTImage26Generator" });
const node = new Node();
node.onNodeCreated();
node.outputs = ["image", "response", "image_url", "file_path", "svg_text"].map(name => ({name}));
node.onConfigure();
assert.equal(node.outputs[5].type, "SVG");
assert.equal(node.outputs[6].type, "LLAI_MEDIA");
node.onConfigure();
assert.equal(node.outputs.length, 7);
const widget = name => node.widgets.find(w => w.name === name);
const names = node.widgets.map(w => w.name);
assert.equal(widget("frame_count").hidden, true);
assert.equal(widget("svg_model").hidden, true);
assert.equal(widget("transparent").hidden, false);
assert.equal(widget("complexity").hidden, true);
assert.equal(widget("apikey").inputEl.type, "password");
assert.deepEqual(Array.from(widget("api_base").options.values), ["https://cn.llai.xin/"]);
assert.equal(widget("api_base").serialize, false);
for (const model of ["gpt-image-2.6-sunburst", "gpt-image-2.6-sunburst-c", "gpt-image-2.6-flare", "gpt-image-2.6-flare-c"]) {
    widget("model").value = model;
    for (let i = 0; i < node.inputs.length; i++) node.inputs[i].link = i;
    for (const mode of ["GIF", "SVG", "原图"]) {
        widget("generation_mode").value = mode; widget("generation_mode").callback();
        await new Promise(resolve => queueMicrotask(resolve));
        assert.equal(widget("frame_count").hidden, mode !== "GIF");
        assert.equal(widget("svg_model").hidden, mode !== "SVG");
        assert.equal(widget("transparent").hidden, mode !== "原图");
        assert.equal(widget("model").value, model);
        for (const [index, input] of node.inputs.entries()) {
            assert.equal(input.type, "IMAGE");
            assert.equal(input.disabled, mode === "SVG");
            assert.equal(input.link, mode === "GIF" ? index : null);
            assert.equal(input.color_on, mode === "SVG" ? "#555555" : undefined);
            assert.equal(input.color_off, mode === "SVG" ? "#555555" : undefined);
            assert.equal(input.label, mode === "SVG" ? `${input.name}（仅支持文生svg）` : input.name);
            assert.equal(node.onConnectInput(index), mode !== "SVG");
        }
        assert.equal(widget("complexity").hidden, true);
        assert.equal(widget("complexity").value, "low");
        assert.equal(node.inputs.length, 16);
        assert.deepEqual(node.widgets.map(w => w.name), names);
        const saved = node.serialize();
        const copy = new Node(); copy.onNodeCreated(); copy.configure(saved);
        await new Promise(resolve => queueMicrotask(resolve));
        assert.deepEqual(copy.serialize(), saved);
        assert.equal(copy.widgets.find(w => w.name === "svg_model").hidden, mode !== "SVG");
    }
}
assert.equal(node.disconnected.length, 16 * 4);
// SVG workflow reloads must clear old links, including links restored after onConfigure.
widget("generation_mode").value = "SVG"; widget("generation_mode").callback();
const oldSvg = node.serialize();
oldSvg.inputs[0].link = 0;
oldSvg.inputs[15].link = 99;
const reloadedSvg = new Node(); reloadedSvg.onNodeCreated(); reloadedSvg.configure(oldSvg);
assert.equal(reloadedSvg.inputs[0].link, null);
assert.equal(reloadedSvg.inputs[15].link, null);
reloadedSvg.inputs[3].link = 123;
await new Promise(resolve => queueMicrotask(resolve));
assert.equal(reloadedSvg.inputs[3].link, null);
// A late connection notification must also clean up programmatic/wildcard links.
reloadedSvg.inputs[2].link = 7;
reloadedSvg.inputs[4]._floatingLinks = new Set([42]);
reloadedSvg.onConnectionsChange(1, 2, true);
await new Promise(resolve => queueMicrotask(resolve));
assert.equal(reloadedSvg.inputs[2].link, null);
assert.equal(reloadedSvg.inputs[4]._floatingLinks.size, 0);
reloadedSvg.inputs.push({ name: "other", type: "STRING", link: 888 });
reloadedSvg.inputs.push({ name: "blocked_by_original", type: "STRING", link: null });
assert.equal(reloadedSvg.onConnectInput(16), true);
assert.equal(reloadedSvg.onConnectInput(17), false);
reloadedSvg.onConnectionsChange(1, 16, true);
await new Promise(resolve => queueMicrotask(resolve));
assert.equal(reloadedSvg.inputs[16].link, 888);
widget("size").value = "4K";
widget("generation_mode").value = "GIF"; widget("generation_mode").callback();
assert.equal(widget("size").value, "1K");
widget("size").value = "2K"; // preserve deliberate GIF size on reload
const restored = new Node(); restored.onNodeCreated(); restored.configure(node.serialize());
assert.equal(restored.widgets.find(w => w.name === "size").value, "2K");
assert.equal(node.size[0], 400);
assert.equal(node.size[1], 700);
// Reproduce cached widths on hidden widgets, shrink, then reveal each mode.
const responsive = ["transparent", "frame_count", "frame_duration_ms", "svg_model", "svg_reasoning"];
widget("size").value = "1K"; // Avoid the existing automatic 2K -> 1K GIF mode adjustment.
const valuesBeforeResize = node.serialize().widgets_values;
const untouched = widget("quality"); untouched.width = 123;
for (const width of [620, 350, 480, 360]) {
    for (const name of responsive) widget(name).width = 800;
    node.setSize([width, 700]);
    assert.deepEqual(node.lastResize, [width, 700]);
    for (const mode of ["原图", "SVG", "GIF", "SVG", "原图"]) {
        widget("generation_mode").value = mode; widget("generation_mode").callback();
        for (const name of responsive) {
            assert.equal(widget(name).width, width, `${mode}/${name} must follow node width`);
        }
        assert.equal(untouched.width, 123, "unrelated widgets remain unchanged");
    }
}
assert.equal(node.onResize(node.size), "original-resize");
widget("generation_mode").value = valuesBeforeResize[3];
assert.deepEqual(node.serialize().widgets_values, valuesBeforeResize);
const noCompute = new Node();
delete noCompute.widgets.find(w => w.name === "svg_model").computeSize;
noCompute.onNodeCreated();
noCompute.widgets.find(w => w.name === "generation_mode").value = "SVG";
noCompute.widgets.find(w => w.name === "generation_mode").callback();
assert.equal(Object.hasOwn(noCompute.widgets.find(w => w.name === "svg_model"), "computeSize"), false);
class Unrelated {}
extension.beforeRegisterNodeDef(Unrelated, { name: "LLGPTImage25Generator" });
assert.equal(Unrelated.prototype.onNodeCreated, undefined);
await new Promise(resolve => queueMicrotask(resolve));
console.log("GPT Image 2.6 UI: mode widget resizing, four models, SVG disconnection/rejection/reload, restored sockets and hidden complexity passed.");
