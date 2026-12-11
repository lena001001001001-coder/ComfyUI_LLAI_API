import { app } from "../../scripts/app.js";

const KEY_NAMES = new Set(["apikey", "api_key", "access_key", "secret_key", "api_token"]);
const protectedWidgets = new WeakSet();
const protectedInputs = new WeakSet();

export function maskApiKey(value) {
    const key = String(value ?? "");
    return key.slice(0, 6) + "*".repeat(Math.max(0, key.length - 6));
}

// Keep the real value outside the DOM. Editing the mask changes the corresponding
// characters of the real key, including selection replacement and paste.
export function bindMaskedInput(input, getValue, setValue) {
    if (!input || protectedInputs.has(input)) return;
    protectedInputs.add(input);
    input.type = "text";
    input.autocomplete = "off";
    input.spellcheck = false;
    let before;
    let history = [String(getValue() ?? "")];
    let historyIndex = 0;
    const refresh = () => { input.value = maskApiKey(getValue()); };
    const commit = value => {
        const current = String(getValue() ?? "");
        // A workflow reload or external assignment starts a fresh edit history.
        if (history[historyIndex] !== current) { history = [current]; historyIndex = 0; }
        if (value !== current) {
            history.splice(historyIndex + 1);
            history.push(value); historyIndex++;
        }
        setValue(value);
    };
    refresh();
    input.addEventListener("beforeinput", event => {
        if (event.inputType === "historyUndo" || event.inputType === "historyRedo") {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (history[historyIndex] === String(getValue() ?? "")) {
                historyIndex = Math.max(0, Math.min(history.length - 1,
                    historyIndex + (event.inputType === "historyUndo" ? -1 : 1)));
                setValue(history[historyIndex]);
                refresh();
            }
            before = undefined;
            return;
        }
        before = { start: input.selectionStart, end: input.selectionEnd,
            type: event.inputType, data: event.data };
    }, true);
    input.addEventListener("input", event => {
        event.stopImmediatePropagation();
        const real = String(getValue() ?? "");
        const previous = maskApiKey(real);
        const edited = input.value;
        let start = before?.start;
        let end = before?.end;
        let inserted;
        if (start != null && end != null && before.type?.startsWith("delete")) {
            if (start === end) {
                if (before.type === "deleteContentBackward") start = Math.max(0, start - 1);
                else if (before.type === "deleteContentForward") end = Math.min(real.length, end + 1);
                else if (before.type.endsWith("Backward")) start = Math.max(0, start - (previous.length - edited.length));
                else if (before.type.endsWith("Forward")) end = Math.min(real.length, end + previous.length - edited.length);
                else start = undefined;
            }
            inserted = "";
        } else if (start != null && before?.data != null && before.type?.startsWith("insert")) {
            inserted = before.data;
        } else {
            start = undefined;
        }
        if (start == null) {
            // Fallback for autofill or browsers without beforeinput metadata.
            start = 0;
            while (start < previous.length && start < edited.length && previous[start] === edited[start]) start++;
            let suffix = 0;
            while (suffix < previous.length - start && suffix < edited.length - start
                && previous[previous.length - 1 - suffix] === edited[edited.length - 1 - suffix]) suffix++;
            end = previous.length - suffix;
            inserted = edited.slice(start, edited.length - suffix);
        }
        const caret = input.selectionStart;
        commit(real.slice(0, start) + inserted + real.slice(end));
        before = undefined;
        refresh();
        if (caret != null) input.setSelectionRange?.(caret, caret);
    }, true);
    // Some DOM widgets commit on change as well as input; never let that handler
    // copy the displayed stars back into the actual key.
    input.addEventListener("change", event => event.stopImmediatePropagation(), true);
    input.addEventListener("paste", event => {
        const text = event.clipboardData?.getData("text/plain");
        if (text == null) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        const real = String(getValue() ?? "");
        const start = input.selectionStart ?? 0;
        const end = input.selectionEnd ?? real.length;
        commit(real.slice(0, start) + text + real.slice(end));
        before = undefined;
        refresh();
        input.setSelectionRange?.(start + text.length, start + text.length);
    }, true);
}

function notifyChange(node, widget, value) {
    const previous = widget.value;
    widget.value = value;
    widget.callback?.(value, app.canvas, node);
    node.onWidgetChanged?.(widget.name, value, previous, widget);
    node.graph?.incrementVersion?.();
    node.setDirtyCanvas?.(true, true);
}

function editKey(node, widget, canvas, event) {
    if (!canvas?.prompt) return;
    let real = String(widget.value ?? "");
    const dialog = canvas.prompt("API 密钥", maskApiKey(real), () => {
        notifyChange(node, widget, real);
    }, event, false);
    const input = (dialog || canvas.prompt_box)?.querySelector?.(".value");
    bindMaskedInput(input, () => real, value => { real = value; });
}

function bindWidgetInput(node, widget) {
    const input = widget.inputEl;
    if (!input || protectedInputs.has(input)) return;
    let real = String(widget.value ?? "");
    // DOM-backed ComfyUI widgets may read .value directly from inputEl. Preserve
    // their setter side effects while keeping the submitted value unmasked.
    let owner = widget;
    let descriptor;
    while (owner && !descriptor) {
        descriptor = Object.getOwnPropertyDescriptor(owner, "value");
        owner = Object.getPrototypeOf(owner);
    }
    Object.defineProperty(widget, "value", {
        configurable: true, enumerable: true,
        get: () => real,
        set(value) {
            real = String(value ?? "");
            descriptor?.set?.call(widget, real);
            input.value = maskApiKey(real);
        },
    });
    bindMaskedInput(input, () => real, value => notifyChange(node, widget, value));
}

export function protectApiKeys(node) {
    for (const widget of node.widgets || []) {
        if (!KEY_NAMES.has(widget.name)) continue;
        bindWidgetInput(node, widget);
        if (protectedWidgets.has(widget)) continue;
        protectedWidgets.add(widget);
        // Modern LiteGraph renders this display property and serializes .value.
        Object.defineProperty(widget, "_displayValue", {
            configurable: true, get: () => maskApiKey(widget.value),
        });
        widget.onClick = ({ e, canvas }) => editKey(node, widget, canvas, e);
        if (typeof widget.drawWidget !== "function") {
            // Older LiteGraph uses a plain widget with custom draw/mouse hooks.
            widget.draw = function (ctx, owner, width, y, height) {
                ctx.save();
                ctx.fillStyle = this.options?.background_color || "#222";
                ctx.strokeStyle = this.options?.outline_color || "#666";
                ctx.beginPath();
                ctx.roundRect(15, y, width - 30, height, height / 2);
                ctx.fill(); ctx.stroke();
                ctx.beginPath(); ctx.rect(25, y, width - 50, height); ctx.clip();
                ctx.fillStyle = this.options?.text_color || "#ddd";
                ctx.textAlign = "left";
                ctx.fillText(maskApiKey(this.value), 25, y + height * 0.7);
                ctx.restore();
            };
            widget.mouse = function (event, position, owner) {
                if (event.type === "pointerdown" || event.type === "mousedown") {
                    editKey(owner, this, app.canvas, event);
                }
                return true;
            };
        }
    }
}

app.registerExtension({
    name: "LLAI.ApiKeyMask",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (!/ComfyUI_LLAI_API/i.test(nodeData.python_module || "")
            && !/LLAI/.test(nodeData.category || "")) return;
        for (const name of ["onNodeCreated", "onConfigure"]) {
            const original = nodeType.prototype[name];
            nodeType.prototype[name] = function () {
                const result = original?.apply(this, arguments);
                protectApiKeys(this);
                return result;
            };
        }
    },
});
