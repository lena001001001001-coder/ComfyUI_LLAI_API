import { app } from "../../scripts/app.js";

app.registerExtension({
    name: "LLAI.QuerenGrok.PromptHeight",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LLQuerenGrok") return;
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = created?.apply(this, arguments);
            const prompt = this.widgets?.find(widget => widget.name === "prompt");
            if (!prompt || prompt._llaiHeightExpanded) return result;
            prompt._llaiHeightExpanded = true;
            // 多行输入默认最小高度为 100px，增加 50px 并给节点预留空间。
            if (prompt.inputEl) {
                const minimum = parseFloat(getComputedStyle(prompt.inputEl).minHeight) || 100;
                prompt.inputEl.style.minHeight = `${minimum + 50}px`;
            }
            if (this.size) this.setSize([this.size[0], this.size[1] + 50]);
            this.setDirtyCanvas?.(true, true);
            return result;
        };
    },
});
