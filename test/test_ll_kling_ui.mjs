import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { execFileSync } from "node:child_process";

const root = new URL("../", import.meta.url);
const profiles = JSON.parse(execFileSync("python", ["-c", "import json,kling_config; print(json.dumps(kling_config.CN_KLING_PROFILES))"], { cwd: root, encoding: "utf8" }));
let extension;
const source = fs.readFileSync(new URL("../js/llai_kling.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "").replace("export function", "function");
vm.runInNewContext(source, { app: { registerExtension: e => { extension = e; } } });
class Node {
    constructor() {
        this.widgets = ["model", "model_version", "mode", "size", "resolution", "duration", "prompt", "apikey",
            "sound", "negative_prompt", "cfg_scale", "reference_video_url", "character_orientation", "keep_original_sound",
            "sound_file", "audio_id", "session_id", "face_id", "sound_start_time", "sound_end_time", "sound_insert_time", "sound_volume", "original_audio_volume"]
            .map(name => ({ name, type: "text", value: "", options: {}, computeSize: () => [200, 20] }));
        this.inputs = [1, 2, 3, 4].map(i => ({ name: `image${i}`, type: "IMAGE", link: i === 1 ? 42 : null }));
        this.size = [400, 500];
    }
    setDirtyCanvas() {}
    computeSize() { return [400, 500]; }
    setSize(value) { this.size = value; }
    addWidget(type, name, value, callback, options) {
        const widget = { type, name, value, callback, options };
        this.widgets.push(widget);
        return widget;
    }
    configure(data) {
        this.widgets.forEach((w, i) => { w.value = data.widgets_values[i]; });
        this.onConfigure?.(data);
    }
    serialize() {
        const data = { widgets_values: this.widgets.map(w => w.value) };
        this.onSerialize?.(data);
        return data;
    }
}
extension.beforeRegisterNodeDef(Node, { name: "LLKling", input: { required: { model: [Object.keys(profiles), { llai_kling_profiles: profiles }] } } });
const node = new Node();
const widget = name => node.widgets.find(w => w.name === name);
widget("model").value = "kling-video";
node.onNodeCreated();
assert.equal(node.widgets[0].name, "prompt");
assert.equal(node.widgets.at(-1).name, "api_base");
assert.equal(node.widgets.at(-1).value, "https://cn.llai.xin/");
assert.equal(node.onConnectInput(0), true);
assert.equal(node.onConnectInput(2), false);
widget("model_version").value = "kling-v2-6";
widget("model_version").callback();
assert.deepEqual([...widget("duration").options.values], ["5", "10"]);
assert.ok(!widget("mode").options.values.includes("4k"));
widget("model").value = "kling-advanced-lip-sync";
widget("model").callback();
assert.equal(node.inputs[0].color_on, "#666666");
assert.equal(node.onConnectInput(0), false);
assert.equal(node.inputs[0].link, 42);
assert.equal(widget("session_id").hidden, false);
assert.equal(widget("negative_prompt").hidden, true);
assert.equal(widget("size").value, "跟随素材");
assert.notEqual(widget("prompt").hidden, true);
assert.notEqual(widget("apikey").hidden, true);
widget("model").value = "kling-omni-video";
node.onConfigure();
assert.equal(node.onConnectInput(3), true);
assert.equal(node.inputs[0].color_on, "#64b5f6");
assert.equal(node.inputs[0].link, 42);
assert.equal(widget("session_id").hidden, true);
assert.equal(widget("duration").options.values.length, 13);
widget("model").value = "kling-motion-control";
widget("model").callback();
assert.equal(widget("reference_video_url").hidden, false);
assert.equal(widget("sound_file").hidden, true);
widget("model").value = "kling-avatar-image2video";
widget("model").callback();
assert.equal(widget("reference_video_url").hidden, true);
assert.equal(widget("sound_file").hidden, false);
console.log("Kling UI: model/version changes, disabled ports, restored links and workflow configuration passed.");

// Old workflows have no order metadata; new workflows carry their visual order.
const originalOrder = [...node._llaiOriginalWidgetOrder];
const expected = Object.fromEntries(node.widgets.map(w => [w.name, w.value]));
Object.assign(expected, { prompt: "distinct prompt", apikey: "dummy-test-key", audio_id: "audio-123" });
const legacy = { widgets_values: originalOrder.map(name => expected[name]) };
const before = JSON.stringify(legacy);
node.configure(legacy);
assert.equal(JSON.stringify(legacy), before);
assert.deepEqual(Object.fromEntries(node.widgets.map(w => [w.name, w.value])), expected);
assert.equal(node.widgets[0].name, "prompt");
const saved = node.serialize();
assert.equal(saved.llai_widget_order[0], "prompt");
const restored = new Node();
restored.onNodeCreated();
restored.configure(saved);
assert.deepEqual(Object.fromEntries(restored.widgets.map(w => [w.name, w.value])), expected);
restored.configure(saved);
assert.deepEqual(Object.fromEntries(restored.widgets.map(w => [w.name, w.value])), expected);
assert.equal(restored.inputs[0].link, 42);
console.log("Prompt layout: old/new workflow values and repeated loading retain all parameter assignments.");
