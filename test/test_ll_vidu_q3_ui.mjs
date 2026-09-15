import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const python = spawnSync(process.env.LLAI_TEST_PYTHON || "python", [fileURLToPath(new URL("./test_ll_vidu_q3.py", import.meta.url)), "--profiles"], { encoding: "utf8" });
assert.equal(python.status, 0, python.stderr);
const profiles = JSON.parse(python.stdout);
assert.deepEqual(Object.keys(profiles), ["viduq3-mix", "viduq2-pro", "viduq3"]);
let extension;
const source = fs.readFileSync(new URL("../js/llai_vidu_q3.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "").replace("export function", "function");
vm.runInNewContext(source, { app: { registerExtension: value => { extension = value; } }, queueMicrotask });
class Node {
    constructor() {
        this.widgets = Object.entries({ model: "viduq3-mix", apikey: "test-key", prompt: "测试提示词", size: "16:9", resolution: "720p", duration: "5", seed: 123, control_after_generate: "fixed", audio: "平台默认", bgm: "关闭", watermark: false, poll_interval: 5, max_wait_time: 1200 })
            .map(([name, value]) => ({ name, value, options: {} }));
        this.inputs = Array.from({ length: 7 }, (_, i) => ({ name: `image${i + 1}`, type: "IMAGE", link: null }));
    }
    addInput(name, type) { this.inputs.push({ name, type, link: null }); }
    addWidget(type, name, value, callback, options) {
        const widget = { type, name, value, callback, options };
        this.widgets.push(widget);
        return widget;
    }
    removeInput(index) { this.inputs.splice(index, 1); }
    setDirtyCanvas() {}
    configure(data) {
        if (data.inputs) this.inputs = structuredClone(data.inputs);
        data.widgets_values?.forEach((value, index) => { this.widgets[index].value = value; });
        this.onConfigure?.(data);
    }
    serialize() {
        const data = { widgets_values: this.widgets.filter(w => w.serialize !== false).map(w => w.value), inputs: structuredClone(this.inputs) };
        this.onSerialize?.(data);
        return data;
    }
}
extension.beforeRegisterNodeDef(Node, { name: "LLViduQ3", input: { required: { model: [Object.keys(profiles), { llai_vidu_profiles: profiles }] } } });
const node = new Node();
const w = name => node.widgets.find(w => w.name === name);
const setModel = model => { w("model").value = model; w("model").callback(); };
const connect = async (name, link) => {
    node.inputs.find(i => i.name === name).link = link;
    node.onConnectionsChange();
    await new Promise(resolve => queueMicrotask(resolve));
};
node.onNodeCreated();
assert.equal(node.widgets.at(-1).name, "api_base");
assert.equal(node.widgets.at(-1).value, "https://cn.llai.xin/");
assert.equal(node.widgets.at(-1).options.serialize, false);
assert.deepEqual(node.widgets.slice(0, 3).map(w => w.name), ["prompt", "model", "apikey"]);
assert.equal(node.inputs.length, 7);
assert.equal(node.inputs[1].label, "image2");
assert.equal(w("size").value, "16:9");
await connect("image1", 0); // link=0 也是有效连接
assert.equal(w("size").value, "16:9");
assert.deepEqual(Array.from(w("audio").options.values), ["平台默认", "开启", "关闭"]);
await connect("image2", 12);
assert.deepEqual(Array.from(w("audio").options.values), ["平台默认", "开启", "关闭"]);
setModel("viduq3");
assert.equal(node.inputs.length, 7);
assert.equal(node.inputs[0].link, 0);
assert.equal(node.inputs[1].label, "image2");
assert.equal(w("duration").options.values[0], "3");
w("resolution").value = "540p";
setModel("viduq3-mix");
assert.equal(w("resolution").value, "720p");
assert.equal(w("duration").options.values[0], "1");
await connect("image7", 99);
setModel("viduq2-pro");
assert.equal(node.inputs.length, 7);
assert.equal(node.inputs.find(i => i.name === "image7").link, 99);
assert.equal(node.inputs.find(i => i.name === "image7").label, "image7");
assert.equal(w("duration").options.values.at(-1), "10");
assert.deepEqual(Array.from(w("audio").options.values), ["平台默认"]);
assert.deepEqual(Array.from(w("bgm").options.values), ["关闭", "开启"]);
await connect("image7", null);
w("bgm").value = "开启";
w("duration").value = "9";
w("duration").callback();
assert.equal(w("bgm").value, "关闭");
for (const model of Object.keys(profiles)) {
    setModel(model);
    node.onConfigure();
    assert.equal(node.inputs.length, profiles[model].max_images);
    assert.deepEqual(Array.from(w("resolution").options.values), profiles[model].resolutions);
    assert.deepEqual(Array.from(w("duration").options.values), profiles[model].durations);
    assert.equal(node.inputs[0].link, 0);
}
setModel("viduq2-pro");
await connect("image1", null);
await connect("image2", null);
assert.match(w("model").label, /需连接参考图/);
assert.equal(w("size").value, "16:9");

// 旧工作流仍按 model/apikey/prompt 排列；包含 seed 的附加控制，验证所有值不串位。
const legacy = new Node();
const names = legacy.widgets.map(w => w.name);
const expected = { model: "viduq3", apikey: "test-key-roundtrip", prompt: "viduq2\n提示词可以包含模型名", size: "4:3", resolution: "1080p", duration: "12", seed: 7654321, control_after_generate: "randomize", audio: "关闭", bgm: "关闭", watermark: true, poll_interval: 9, max_wait_time: 2400 };
const oldWorkflow = { widgets_values: names.map(name => expected[name]), inputs: structuredClone(legacy.inputs) };
oldWorkflow.inputs[6].link = 77;
const originalWorkflow = structuredClone(oldWorkflow);
const restored = new Node();
restored.onNodeCreated();
const promptWidget = restored.widgets.find(w => w.name === "prompt");
const promptCallback = () => {};
promptWidget.callback = promptCallback;
restored.configure(oldWorkflow);
assert.deepEqual(oldWorkflow, originalWorkflow);
assert.equal(restored.widgets[0], promptWidget);
assert.equal(promptWidget.callback, promptCallback);
const valuesByName = node => Object.fromEntries(node.widgets.filter(w => w.options?.serialize !== false).map(w => [w.name, w.value]));
assert.deepEqual(valuesByName(restored), expected);
for (let repeat = 0; repeat < 3; repeat++) {
    const saved = restored.serialize();
    assert.deepEqual(saved.widgets_values, originalWorkflow.widgets_values);
    assert.equal(restored.widgets[0], promptWidget);
    restored.configure(saved);
    assert.deepEqual(valuesByName(restored), expected);
    assert.equal(restored.inputs.find(i => i.name === "image7").link, 77);
}
const duplicate = new Node();
duplicate.onNodeCreated();
duplicate.configure(restored.serialize());
assert.deepEqual(valuesByName(duplicate), expected);
assert.equal(duplicate.widgets[0].name, "prompt");
assert.equal(duplicate.widgets.at(-1).name, "api_base");
assert.equal(duplicate.widgets.at(-1).value, "https://cn.llai.xin/");
console.log("Vidu UI: model switching, prompt placement, legacy loading, save/reload and clone parameter alignment passed");
