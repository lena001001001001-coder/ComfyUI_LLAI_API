// 无需启动浏览器：验证实际扩展回调的模型切换与工作流恢复。
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

let extension;
const source = fs.readFileSync(new URL("../js/llai_veo_3_1.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/, "").replace("export function", "function");
vm.runInNewContext(source, { app: { registerExtension: value => { extension = value; } }, queueMicrotask });
const profiles = {
    "veo_3_1-fast": { max_images: 2, image_mode: "frames", sizes: ["1280x720", "720x1280"], resolutions: ["720p"], durations: ["8"] },
    "veo_3_1": { max_images: 2, image_mode: "frames", sizes: ["1280x720", "720x1280"], resolutions: ["720p"], durations: ["8"] },
    "veo_3_1-components": { max_images: 3, image_mode: "references", sizes: ["1280x720", "720x1280"], resolutions: ["720p"], durations: ["8"] },
};
class Node {
    constructor() {
        this.widgets = ["model", "size", "resolution", "duration"].map((name, i) => ({ name, value: ["veo_3_1-fast", "720x1280", "4K", "6"][i], options: {} }));
        this.inputs = [1, 2, 3].map(i => ({ name: `image${i}`, type: "IMAGE", link: null }));
        this.size = [400, 500];
    }
    addInput(name, type) { this.inputs.push({ name, type, link: null }); }
    removeInput(index) { this.inputs.splice(index, 1); }
    computeSize() { return [350, 400]; }
    setSize(size) { this.size = size; }
    setDirtyCanvas() {}
}
extension.beforeRegisterNodeDef(Node, { name: "LLVeo31", input: { required: { model: [Object.keys(profiles), { llai_veo_profiles: profiles }] } } });
const node = new Node();
node.onNodeCreated();
assert.equal(node.inputs.length, 2);
assert.match(node.inputs[1].label, /尾帧/);
assert.equal(node.widgets[1].value, "720x1280");
assert.equal(node.widgets[2].value, "720p");
assert.equal(node.widgets[3].value, "8");
node.inputs[0].link = 12;
node.widgets[0].value = "veo_3_1-components";
node.widgets[0].callback();
assert.equal(node.inputs.length, 3);
assert.match(node.inputs[1].label, /参考图 2/);
assert.equal(node.inputs[0].link, 12);
node.inputs[2].link = 0;
node.widgets[0].value = "veo_3_1";
node.widgets[0].callback();
assert.equal(node.inputs.length, 3);
assert.equal(node.inputs[2].link, 0);
assert.match(node.inputs[2].label, /不支持/);
node.inputs[2].link = null;
node.onConnectionsChange();
await new Promise(resolve => queueMicrotask(resolve));
assert.equal(node.inputs.length, 2);
node.widgets[0].value = "veo_3_1-components";
node.onConfigure();
assert.equal(node.inputs.length, 3);
assert.equal(node.inputs[0].link, 12);
assert.deepEqual(Array.from(node.size), [400, 500]);
console.log("LL-veo-3-1-video frontend switching, connections and workflow restore passed");

// 使用真实的完整参数顺序验证旧工作流迁移及新工作流保存/加载。
const originalNames = ["model", "apikey", "prompt", "size", "resolution", "duration", "watermark", "poll_interval", "max_wait_time"];
const originalValues = ["veo_3_1-components", "dummy-test-key", "A bird above a lake", "720x1280", "720p", "8", true, 9, 1800];
class LayoutNode {
    constructor() {
        this.inputs = [1, 2, 3].map(i => ({ name: `image${i}`, type: "IMAGE", link: null }));
        this.size = [400, 500];
        this.widgets = originalNames.map((name, index) => ({ name, value: originalValues[index], options: {} }));
    }
    addInput(name, type) { this.inputs.push({ name, type, link: null }); }
    removeInput(index) { this.inputs.splice(index, 1); }
    computeSize() { return [350, 400]; }
    setSize(size) { this.size = size; }
    setDirtyCanvas() {}
    configure(info) {
        info.widgets_values.forEach((value, index) => { this.widgets[index].value = value; });
        this.onConfigure?.(info);
    }
    serialize() {
        const info = { widgets_values: this.widgets.map(widget => widget.value) };
        this.onSerialize?.(info);
        return info;
    }
}
extension.beforeRegisterNodeDef(LayoutNode, { name: "LLVeo31", input: { required: { model: [Object.keys(profiles), { llai_veo_profiles: profiles }] } } });
const layout = new LayoutNode();
layout.onNodeCreated();
assert.equal(layout.widgets[0].name, "prompt");
const oldWorkflow = { widgets_values: [...originalValues] };
layout.configure(oldWorkflow);
assert.deepEqual(oldWorkflow.widgets_values, originalValues);
for (const [index, name] of originalNames.entries()) {
    assert.equal(layout.widgets.find(widget => widget.name === name).value, originalValues[index]);
}
layout.widgets[0].value = "Changed prompt";
const saved = JSON.parse(JSON.stringify(layout.serialize()));
assert.equal(saved.llai_veo_widget_order[0], "prompt");
assert.equal(saved.widgets_values[0], "Changed prompt");
const restored = new LayoutNode();
restored.onNodeCreated();
restored.configure(saved);
assert.equal(restored.widgets[0].name, "prompt");
for (const widget of layout.widgets) {
    assert.equal(restored.widgets.find(item => item.name === widget.name).value, widget.value);
}
assert.equal(restored.inputs.length, 3);
// ComfyUI 按 widget 名称构建 API 输入，排列改变后参数值仍与名称对应。
const apiInputs = Object.fromEntries(restored.widgets.map((widget, index) => [widget.name, saved.widgets_values[index]]));
assert.equal(apiInputs.prompt, "Changed prompt");
assert.equal(apiInputs.model, "veo_3_1-components");
assert.equal(apiInputs.apikey, "dummy-test-key");
assert.equal(apiInputs.poll_interval, 9);
console.log("Prompt-first layout, legacy workflow migration and new workflow round-trip passed");
