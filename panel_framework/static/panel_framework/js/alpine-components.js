/**
 * Alpine.js CSP-compatible component registrations for panel_framework.
 *
 * Load this script AFTER shell-components.js and BEFORE the Alpine CSP
 * script. `panel_framework/shell/scripts.html` loads all of them in order.
 */

// The loading text of a form's submit buttons says what the request is
// doing. It is set on every request, back to the button's own text when no
// file is going up, so a failed upload never leaves "Uploading…" behind.
const UPLOADING_LABEL = "Uploading…";

// Rows and columns an arrow key moves in a position picker.
const GRID_ARROW_STEPS = {
    ArrowUp: [-1, 0],
    ArrowDown: [1, 0],
    ArrowLeft: [0, -1],
    ArrowRight: [0, 1],
};

// The characters Python's str.strip drops. String.trim differs: it drops U+FEFF
// and keeps U+0085 and U+001C to U+001F.
const PYTHON_SPACE =
    "[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
const PYTHON_STRIP = new RegExp(`^${PYTHON_SPACE}+|${PYTHON_SPACE}+$`, "g");

// The words widgets.py counts a text with: by code point, as Python does.
function countedWords(text, limit) {
    const count = Array.from(text.replace(PYTHON_STRIP, "")).length;
    const over = count - limit;
    if (over <= 0) return { over: false, words: `${count} of ${limit} characters` };
    const noun = over === 1 ? "character" : "characters";
    return { over: true, words: `${over} ${noun} over the limit of ${limit}` };
}

// Where focus goes in a group: its picked control, else the first one on show.
function groupFocusTarget(group) {
    const controls = Array.from(group.querySelectorAll("input, select, textarea, button")).filter(
        (control) => !control.disabled && control.getClientRects().length > 0,
    );
    return controls.find((control) =>
        control.checked || control.getAttribute("aria-pressed") === "true",
    ) || controls[0] || null;
}

// Focuses the first field in error under `root`, through its group when it is
// in one, and returns what took focus, or null.
function focusFirstInvalid(root) {
    const field = root.querySelector('[aria-invalid="true"]');
    const group = field?.closest("[data-field-group]");
    const target = group ? groupFocusTarget(group) : field;
    target?.focus();
    return target;
}

// Takes the error off a field in error. Returns whether its message was on
// show: the controls of a group share one, which goes with the first of them.
function clearFieldError(field) {
    // A group's error is named after the group, and described on its fieldset
    // rather than on each control.
    const group = field.closest("[data-field-group]");
    const errorId = `${group ? group.dataset.fieldGroup : field.id}_error`;
    const holder = group || field;
    const error = document.getElementById(errorId);
    error?.remove();
    field.removeAttribute("aria-invalid");
    const described = (holder.getAttribute("aria-describedby") || "")
        .split(" ")
        .filter((id) => id && id !== errorId);
    if (described.length) {
        holder.setAttribute("aria-describedby", described.join(" "));
    } else {
        holder.removeAttribute("aria-describedby");
    }
    return Boolean(error);
}

// Takes one field off the count in a form's error summary, and the summary
// away once it has nothing left to say.
function countOneErrorLess(form) {
    const count = form.querySelector("[data-error-summary] [data-field-error-count]");
    if (!count) return;
    const left = Number(count.dataset.fieldErrorCount) - 1;
    if (left > 0) {
        count.dataset.fieldErrorCount = left;
        count.textContent = `${left} ${left === 1 ? "field" : "fields"} to fix.`;
        return;
    }
    const summary = count.closest("[data-error-summary]");
    count.remove();
    if (!summary.textContent.trim()) summary.remove();
}

// A field's error goes as soon as a field named in its data-clear-error-on
// changes (`clear_errors_on_change`), so it never stands beside an answer
// about the new value.
for (const type of ["input", "change"]) {
    document.addEventListener(type, ({ target }) => {
        const form = target.form;
        if (!form || !target.name) return;
        form.querySelectorAll('[data-clear-error-on][aria-invalid="true"]').forEach((field) => {
            if (!field.dataset.clearErrorOn.split(" ").includes(target.name)) return;
            if (clearFieldError(field)) countOneErrorLess(form);
        });
    });
}

// Setting a value from a script fires nothing, so what listens for `change`,
// such as a live form, is told.
function sendChange(input) {
    input.dispatchEvent(new Event("change", { bubbles: true }));
}

// A press on the picked radio under `root` unchecks it. A native radio reports
// no `change` for that press, so which one was picked is remembered. Returns a
// function that removes the listeners.
function clearOnRepeatPress(root) {
    const pickedRadio = () => root.querySelector('input[type="radio"]:checked');
    let picked = pickedRadio();
    const clear = (radio) => {
        radio.checked = false;
        sendChange(radio);
    };
    const onClick = ({ target }) => {
        if (target === picked) clear(target);
    };
    // Some browsers click nothing for Space on a picked radio, so the key is
    // read too. Cancelled, or a browser that does click would pick the radio
    // that was just unchecked.
    const onKeyUp = (event) => {
        if (event.key !== " " || event.target !== picked) return;
        event.preventDefault();
        clear(event.target);
    };
    // A click fires before its change, so a new pick is not yet `picked` there.
    const onChange = () => { picked = pickedRadio(); };
    root.addEventListener("click", onClick);
    root.addEventListener("keyup", onKeyUp);
    root.addEventListener("change", onChange);
    return () => {
        root.removeEventListener("click", onClick);
        root.removeEventListener("keyup", onKeyUp);
        root.removeEventListener("change", onChange);
    };
}

// A form's request-error holder. A bulk confirm's holder sits in the dialog
// body, outside the footer's button row, so a footer form with none finds it
// through the dialog. Another form's holder is never borrowed: a bulk
// picker's failed refresh must not show the confirm's message.
function requestErrorHolder(form) {
    const own = form.querySelector("[data-request-error]");
    if (own || !form.closest("[data-modal-footer]")) return own;
    const dialog = form.closest("dialog");
    if (!dialog) return null;
    return (
        Array.from(dialog.querySelectorAll("[data-request-error]")).find(
            (holder) => !holder.closest("form"),
        ) || null
    );
}

// The holder is an error callout (partials/request_error.html), hidden until
// a request fails. Only its text is set here: the callout owns its look and
// its alert role.
function requestErrorText(holder) {
    return holder.querySelector("[data-request-error-text]");
}

// Says that a move was not saved, in the holder of the region now on the page.
// Focus stays where it is; the message is scrolled to, as the list below it can
// be longer than the window.
function showReorderError(regionId) {
    const holder = document
        .getElementById(regionId)
        ?.querySelector("[data-request-error]");
    if (!holder) return;
    requestErrorText(holder).textContent = holder.dataset.requestErrorMessage;
    holder.hidden = false;
    holder.scrollIntoView({ block: "nearest" });
}

// Where a form's messages show: the dialog body, or the form itself. A dialog
// form wraps its body and a footer form sits outside it, so the search starts
// at the form's request-error holder.
function messageArea(form) {
    const start = requestErrorHolder(form) || form;
    return start.closest("[data-modal-scroll]") || form;
}

// Takes down the area's request errors and brings back the messages one of
// them replaced. Those stay in the page while hidden, so that a script can
// still read them.
function clearRequestError(area) {
    area.querySelectorAll("[data-request-error]").forEach((holder) => {
        requestErrorText(holder).textContent = "";
        holder.hidden = true;
    });
    area.querySelectorAll("[data-hidden-by-request-error]").forEach((message) => {
        message.hidden = false;
        message.removeAttribute("data-hidden-by-request-error");
    });
}

// A panel that refreshes itself on an event asks for its bare URL. The header
// tells the server the request is such a refresh, so a table keeps the state
// in the address bar instead of falling back to page 1 in default order, and
// the answer leaves the address alone. Only the section's own request is
// marked, not a link inside it. eventRefresh and tableReorder send the header
// themselves, because their requests come from <body>.
const EVENT_REFRESH_HEADERS = { "X-Panel-Event-Refresh": "true" };

document.addEventListener("htmx:configRequest", (event) => {
    const { elt, headers } = event.detail;
    if (elt.hasAttribute("data-panel-event-refresh")) {
        Object.assign(headers, EVENT_REFRESH_HEADERS);
    }
});

// A poll, an event refresh and "Load older" continue the view an entry stream
// is showing, so each tells the server how far back that view reaches. A
// filter change starts a new view and sends nothing. The listener is on the
// document because a poll's source is the panel's section, which is outside
// the entryStream element.
document.addEventListener("htmx:configRequest", (event) => {
    const { elt, headers, target } = event.detail;
    if (!target?.hasAttribute("data-entry-stream")) return;
    if (
        "X-Panel-Poll-Marker" in headers ||
        elt.hasAttribute("data-panel-event-refresh") ||
        elt.hasAttribute("data-entry-stream-older")
    ) {
        headers["X-Panel-Oldest-Entry"] = target.dataset.oldestEntry;
    }
});

document.addEventListener("htmx:beforeRequest", (event) => {
    const form = event.detail.elt;
    if (!(form instanceof HTMLFormElement)) return;
    clearRequestError(messageArea(form));
    const uploading = Array.from(form.querySelectorAll("input[type=file]")).some(
        (input) => input.files.length > 0,
    );
    // form.elements includes a submit outside the form that names it with
    // form=, as a panel's footer Save does.
    Array.from(form.elements)
        .filter((element) => element.type === "submit")
        .forEach((button) => {
            button.querySelectorAll("[data-loading-label]").forEach((span) => {
                // The span holds the spinner and then the text; only the text changes.
                span.lastChild.textContent =
                    " " + (uploading ? UPLOADING_LABEL : span.dataset.loadingLabel);
            });
        });
});

const REQUEST_ERROR_TOO_LARGE =
    "The file may be too large to upload. Choose a smaller file.";
const REQUEST_ERROR_GENERIC = "Your changes could not be saved. Try again.";
// Long enough that a typist mid-word is not saved on every keystroke.
const LIVE_SAVE_DELAY_MS = 500;
const LIVE_SAVING_TEXT = "Saving…";
const LIVE_SAVED_TEXT = "Saved";
const LIVE_INVALID_TEXT = "Not saved. Fix the highlighted field.";
const LIVE_FAILED_TEXT = "Not saved. Check your connection.";
const LIVE_LEAVE_TEXT = "Your last change was not saved. Leave anyway?";
// How long a success or info toast stays, longer when it offers Undo, and how
// often its time is counted down. A warning or an error stays until it is closed.
const TOAST_SHOWN_MS = 6000;
const TOAST_UNDO_SHOWN_MS = 10000;
const TOAST_TICK_MS = 250;
const PASSING_TOASTS =
    '[data-toast-level="success"], [data-toast-level="info"]';
// True while the cards Alpine is starting in this task, one arrival, have
// already replaced the earlier ones.
let toastArrivalStarted = false;

// The units and wording of panel_framework/time_since.py, which renders the
// first text: a change to either is made in both.
const TIME_SINCE_UNITS = [
    [365 * 86400, "year", "years"],
    [30 * 86400, "month", "months"],
    [7 * 86400, "week", "weeks"],
    [86400, "day", "days"],
    [3600, "hour", "hours"],
    [60, "minute", "minutes"],
];
const TIME_SINCE_DEPTH = 2;
// The text counts in minutes, so a check every half minute is never more than
// half a minute behind.
const TIME_SINCE_TICK_MS = 30000;

function timeSinceText(seconds) {
    let remaining = seconds;
    const counts = TIME_SINCE_UNITS.map(([unitSeconds]) => {
        const count = Math.floor(remaining / unitSeconds);
        remaining -= count * unitSeconds;
        return count;
    });
    const first = counts.findIndex((count) => count > 0);
    if (first === -1) return "0\u00a0minutes";
    const parts = [];
    const last = Math.min(first + TIME_SINCE_DEPTH, TIME_SINCE_UNITS.length);
    for (let index = first; index < last && counts[index] > 0; index += 1) {
        const [, singular, plural] = TIME_SINCE_UNITS[index];
        parts.push(`${counts[index]}\u00a0${counts[index] === 1 ? singular : plural}`);
    }
    return parts.join(", ");
}

// The input types whose edits save after a pause; every other control saves
// on its change event.
const LIVE_TEXT_INPUT_TYPES = new Set([
    "text", "email", "url", "number", "search", "tel", "password",
]);

// A panel form whose request failed with nothing to swap in says so inside
// the form: the response body is a server error page, never form markup.
// Only a request the form itself issued counts, so a field's own refresh
// request and the quick view keep their handling.
function showRequestError(event) {
    const config = event.detail.requestConfig;
    const form = config && config.elt;
    if (!(form instanceof HTMLFormElement)) return;
    const holder = requestErrorHolder(form);
    if (!holder) return;
    const xhr = event.detail.xhr;
    const status = xhr ? xhr.status : 0;
    // Set by the beforeSwap handler below when the page reloads or the
    // response opens its own dialog, and by a host that shows a failed
    // response its own way. htmx fires responseError after beforeSwap.
    if (config.panelErrorShown) return;
    // The response's out-of-band toast is its message.
    if (xhr && (xhr.responseText || "").includes(TOAST_MARKER)) return;
    // Two requests that fail while both are in flight get no beforeRequest
    // between them, so the earlier message is taken down here.
    clearRequestError(messageArea(form));
    // A holder's own message wins: it knows what the failed request was.
    requestErrorText(holder).textContent =
        holder.dataset.requestErrorMessage ||
        (status === 413 ? REQUEST_ERROR_TOO_LARGE : REQUEST_ERROR_GENERIC);
    // The request error is the one message while it shows.
    messageArea(form)
        .querySelectorAll("[data-panel-callout-form]:not([hidden]):not([data-request-error])")
        .forEach((message) => {
            message.hidden = true;
            message.setAttribute("data-hidden-by-request-error", "");
        });
    holder.hidden = false;
    if (form.closest("dialog")) {
        holder.focus();
    } else {
        // An inline form's Save can be a screen below its message. "nearest"
        // leaves a message that is already on screen where it is.
        holder.scrollIntoView({ block: "nearest" });
    }
}
document.addEventListener("htmx:responseError", showRequestError);
document.addEventListener("htmx:sendError", showRequestError);
document.addEventListener("htmx:timeout", showRequestError);

// Leaving a refresh field by pressing a button fires the field's change on
// the press, and the refreshed region can change height before the release,
// moving the button out from under the pointer so the click is lost. A
// refresh asked for while the pointer is down waits until the click has
// happened, and is dropped when that click replaced or closed the form.
let pointerIsDown = false;
document.addEventListener(
    "pointerdown",
    (event) => {
        pointerIsDown = event.button === 0;
    },
    true,
);
for (const type of ["pointerup", "pointercancel"]) {
    document.addEventListener(type, () => (pointerIsDown = false), true);
}
// The form's last refresh, which a newer refresh or a submit cancels: its
// answer is stale, and would replace a form whose save is still out. hx-sync
// alone misses a refresh sent before the dialog settled, because htmx then
// forgets the form's request.
const refreshRequests = new WeakMap();
document.addEventListener("htmx:beforeSend", (event) => {
    const field = event.detail.elt;
    if (!field.matches("[data-refresh-field]")) return;
    refreshRequests.set(field.form, event.detail.xhr);
    refreshSentValues.set(event.detail.xhr, readFormValues(field.form));
});

// A refresh that replaces the whole dialog body renders the values it was
// sent, so anything typed while it was out would be lost, along with the
// field holding the caret. The values each refresh sent are kept here; when
// its answer is about to land, the fields edited since and the focused field
// go on the request as `panelRefreshKept`, and the dialog puts them back on
// the new form (keepRefreshInput).
const refreshSentValues = new WeakMap();

// Each named control's value as a JSON array, so a checkbox group or a
// multiple select compares as one value. A file can't be set from a script
// and the CSRF token is the server's, so neither is read.
function readFormValues(form) {
    const values = new Map();
    for (const el of form.elements) {
        if (!el.name || el.name === "csrfmiddlewaretoken") continue;
        if (["file", "submit", "button", "reset"].includes(el.type)) continue;
        const list = values.get(el.name) || [];
        if (el.type === "checkbox" || el.type === "radio") {
            if (el.checked) list.push(el.value);
        } else if (el.tagName === "SELECT") {
            for (const option of el.selectedOptions) list.push(option.value);
        } else {
            list.push(el.value);
        }
        values.set(el.name, list);
    }
    return new Map([...values].map(([name, list]) => [name, JSON.stringify(list)]));
}

document.addEventListener("htmx:beforeSwap", (event) => {
    const field = event.detail.requestConfig?.elt;
    if (!event.detail.shouldSwap || !field?.matches?.("[data-refresh-field]")) return;
    const sent = refreshSentValues.get(event.detail.xhr);
    const form = field.form;
    if (!sent || !form || !event.detail.target.contains(form)) return;
    const edited = new Map();
    for (const [name, value] of readFormValues(form)) {
        if (sent.get(name) !== value) edited.set(name, JSON.parse(value));
    }
    const active = document.activeElement;
    const focus =
        active && active.form === form && active.name
            ? {
                  name: active.name,
                  value: active.value,
                  start: active.selectionStart,
                  end: active.selectionEnd,
              }
            : null;
    event.detail.requestConfig.panelRefreshKept = { edited, focus };
});

// Puts a refresh's kept input on the form now in `container`: each edited
// field's values, where the new form still has the field and, for a choice,
// the option. Returns an object whose focus() puts the focus and the caret
// back on the field the refresh replaced, or null when there is none.
function keepRefreshInput(container, kept) {
    const form = container.querySelector("form");
    if (!form) return null;
    const named = (name) =>
        Array.from(form.elements).filter((el) => el.name === name && el.type !== "file");
    for (const [name, values] of kept.edited) {
        named(name).forEach((el, index) => {
            if (el.type === "checkbox" || el.type === "radio") {
                el.checked = values.includes(el.value);
            } else if (el.tagName === "SELECT") {
                for (const option of el.options) option.selected = values.includes(option.value);
            } else if (index < values.length) {
                el.value = values[index];
            }
        });
    }
    const focus = kept.focus;
    if (!focus) return null;
    // The new form may carry the field as a hidden input, which takes no
    // focus: the field is gone, and the dialog focuses the nearest control.
    const controls = named(focus.name).filter((el) => el.type !== "hidden");
    const target =
        controls.find((el) => (el.type === "checkbox" || el.type === "radio") && el.value === focus.value) ||
        controls.find((el) => el.type !== "checkbox" && el.type !== "radio") ||
        null;
    if (!target) return null;
    return {
        focus() {
            target.focus();
            // Only text-like inputs have a caret; a number input or a select
            // throws on setSelectionRange. A select reports no selectionStart at all.
            if (typeof focus.start !== "number") return;
            try {
                target.setSelectionRange(focus.start, focus.end);
            } catch (error) {
                if (!(error instanceof DOMException)) throw error;
            }
        },
    };
}
document.addEventListener("htmx:confirm", (event) => {
    const field = event.detail.elt;
    if (!field.matches) return;
    if (field.matches("form")) refreshRequests.get(field)?.abort();
    if (!field.matches("[data-refresh-field]")) return;
    refreshRequests.get(field.form)?.abort();
    if (!pointerIsDown) return;
    event.preventDefault();
    document.addEventListener(
        "pointerup",
        () =>
            setTimeout(() => {
                if (field.isConnected) event.detail.issueRequest(true);
            }, 0),
        { once: true, capture: true },
    );
});

// A button that posts on click is disabled while its request runs, which drops
// focus to <body>. It takes focus back once htmx has enabled it again, unless
// something else holds focus by then, so a refresh that follows finds focus
// where the reader left it.
document.addEventListener("htmx:beforeRequest", (event) => {
    const { elt, requestConfig } = event.detail;
    requestConfig.postButtonHeldFocus =
        elt === document.activeElement && elt.matches("[data-post-on-click]");
});
document.addEventListener("htmx:afterRequest", (event) => {
    const { elt, requestConfig } = event.detail;
    if (!requestConfig?.postButtonHeldFocus) return;
    if (document.activeElement === document.body) elt.focus({ preventScroll: true });
});

// Every toast card a component drives, oldest first.
const toastCards = new Set();
// The element focus was on before it entered a card, by card.
const toastOrigins = new WeakMap();
// The id of the refreshed region or panel around such an element, noted while
// it is still in the page.
const returnRegions = new WeakMap();

// The cards float over the foot of the page. While any is up, the page ends in
// empty space as tall as their stack, so what is at its end can be scrolled
// clear of them. Watching the stack's size follows every card that comes, goes
// or wraps onto more lines.
const toastStackSize = new ResizeObserver(() => {
    const shown = Array.from(toastCards).find((card) => card.isConnected);
    const stack = shown?.closest("[data-toast-stack]");
    document.body.style.paddingBottom = stack ? `${stack.offsetHeight}px` : "";
});

// Marks the control F8 reaches: the Undo of the newest card that has one, else
// the Close of the newest card.
function markToastKeyTarget() {
    document
        .querySelectorAll("[data-toast-key-target]")
        .forEach((control) => control.removeAttribute("data-toast-key-target"));
    const newestFirst = Array.from(toastCards).filter((card) => card.isConnected).reverse();
    const control =
        newestFirst.map((card) => card.querySelector("[data-post-on-click]")).find(Boolean) ||
        newestFirst[0]?.querySelector("[data-toast-close] button");
    control?.setAttribute("data-toast-key-target", "");
}

document.addEventListener("keydown", (event) => {
    // A card behind a modal dialog cannot take focus.
    if (event.key !== "F8" || document.querySelector("dialog:modal")) return;
    const control = document.querySelector("[data-toast-key-target]");
    if (!control) return;
    event.preventDefault();
    control.focus();
});

// Keeps the element focus came from as it enters `card`. Coming from another
// card, it is the element that card was entered from.
function noteToastOrigin(card, from) {
    if (!from || card.contains(from)) return;
    const otherCard = from.closest("[data-toast-level]");
    const origin = otherCard ? toastOrigins.get(otherCard) : from;
    if (!origin) return;
    toastOrigins.set(card, origin);
    const region = origin.closest("[data-table-region][id], [data-panel][id]");
    if (region) returnRegions.set(origin, region.id);
}

// Takes a card off the page. A card that held focus gives it back to where it
// came from, or to the dialog that has opened meanwhile, to give back as it
// closes. `heldFocus` says it held focus before its button was disabled.
function removeToast(card, heldFocus = false) {
    const active = document.activeElement;
    const inCard = card.contains(active);
    card.remove();
    if (!inCard && !heldFocus) return;
    const origin = toastOrigins.get(card) ?? null;
    const modal = document.getElementById("app-modal");
    if (modal?.open) {
        Alpine.$data(modal)._trigger = origin;
    } else if (inCard || active === document.body) {
        focusTriggerOrMain(origin);
    }
}

// Appends a copy of a toast <template> to the assertive region and returns the
// copy's elements. Alpine starts any component on them once they are in the page.
function showTemplateToast(template) {
    const region = document.getElementById("toast-region-assertive");
    if (!region || !template) return [];
    const card = template.content.cloneNode(true);
    const elements = Array.from(card.children);
    region.append(card);
    return elements;
}

// A post-on-click or Undo request that got a server error, timed out or reached
// no server says so in a toast, one at a time, until a later post succeeds.
let postFailedToast = [];
function removePostFailedToast() {
    postFailedToast.forEach((card) => removeToast(card));
    postFailedToast = [];
}
function showPostFailedToast(event) {
    const { xhr, requestConfig: config } = event.detail;
    if (!config?.elt.matches("[data-post-on-click]")) return;
    if (event.type === "htmx:responseError" && xhr.status < 500) return;
    // The host, or the response's own toast, already says what happened.
    if (config.panelErrorShown || (xhr?.responseText || "").includes(TOAST_MARKER)) return;
    removePostFailedToast();
    postFailedToast = showTemplateToast(
        document.querySelector("template[data-post-failed]"));
}
for (const type of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
    document.addEventListener(type, showPostFailedToast);
}
document.addEventListener("htmx:afterRequest", (event) => {
    const { xhr, requestConfig } = event.detail;
    // The status, not event.detail.successful: a refusal's 422 counts as that.
    if (requestConfig?.verb === "post" && xhr.status >= 200 && xhr.status < 300) {
        removePostFailedToast();
    }
});

// htmx swaps no 4xx response by default. The panels answer a validation
// error with a 422 form, and a role change or a vanished object with a 403 or
// 404 fragment marked data-htmx-swap-error, and all three have to land in the
// page. A response of any error status that carries an out-of-band toast is
// swapped too, so the toast reaches its region. Registered before the
// listener below, which narrows what happens to a 403 or 404.
document.addEventListener("htmx:beforeSwap", (event) => {
    const status = event.detail.xhr.status;
    const body = event.detail.xhr.responseText || "";
    // A live form marks a 422 stale when a newer edit is already on its way;
    // swapping the stale form in would overwrite that edit.
    if (status === 422 && event.detail.requestConfig?.liveStale) return;
    if (
        status === 422 ||
        ((status === 403 || status === 404) &&
            body.includes("data-htmx-swap-error"))
    ) {
        event.detail.shouldSwap = true;
        event.detail.isError = false;
        return;
    }
    if (status >= 400 && body.includes(TOAST_MARKER)) {
        event.detail.shouldSwap = true;
    }
});

// An unmarked 403 or 404 on an htmx request is a full page: the user has lost
// access to what they are looking at, so the page reloads onto the page a
// fresh visit shows instead of a click that does nothing. Only a real user
// action reloads, so polling and scripted refreshes can never loop.
// #interface-main has its own fallback, and a container that draws its own
// error state (data-htmx-owns-errors) keeps doing so. A page whose forms must
// keep what the user typed carries data-htmx-no-reload, and inside it the
// page stays as it is and the form's request-error callout says what failed.
//
// A 404 marked data-htmx-swap-error is the action-unavailable dialog. Inside
// #app-modal it swaps in place (a run poll stops polling once it lands).
// Elsewhere (a table region, the quick view) it opens in #app-modal instead
// of replacing the thing that asked, and like the reload it needs a real user
// action: a table that refetched on a domain event stays as it is, rather
// than a dialog opening with nothing to explain it.
document.addEventListener("htmx:beforeSwap", (event) => {
    const status = event.detail.xhr.status;
    if (status !== 403 && status !== 404) return;
    const body = event.detail.xhr.responseText || "";
    const config = event.detail.requestConfig;
    const trigger = config && config.triggeringEvent;
    const userAction = Boolean(trigger && trigger.isTrusted);
    const target = event.detail.target;
    if (body.includes("data-htmx-swap-error")) {
        if (config) config.panelErrorShown = true;
        if (status === 404 && target && !target.closest("#app-modal")) {
            if (userAction) showUnavailableInModal(event);
            else event.detail.shouldSwap = false;
        }
        return;
    }
    if (
        userAction &&
        target &&
        target.id !== "interface-main" &&
        !target.closest("[data-htmx-owns-errors], [data-htmx-no-reload]")
    ) {
        event.detail.shouldSwap = false;
        if (config) config.panelErrorShown = true;
        window.location.reload();
    }
});

function showUnavailableInModal(event) {
    const target = event.detail.target;
    const modal = document.getElementById("app-modal");
    const modalBody = document.getElementById("app-modal-body");
    if (!modal || !modalBody) return;
    // appModal records its trigger only for requests aimed at its body, so
    // the element to return focus to on close is handed over here: the
    // control that asked (a sort link, a filter), or the row link that opened
    // the quick view.
    const modalData = Alpine.$data(modal);
    modalData._trigger = event.detail.elt;
    if (target.id === "quick-view-body") {
        // The drawer holds only its skeleton here: close it, and mark it stale
        // so the next open refetches instead of reusing the skeleton.
        const drawer = document.getElementById("quick-view");
        if (drawer) {
            const drawerData = Alpine.$data(drawer);
            modalData._trigger = drawerData._qvTrigger;
            drawerData._stale = true;
            drawer.close();
        }
    }
    event.detail.target = modalBody;
    event.detail.swapOverride = "innerHTML";
}

// The link that opened the dialog a saved change has just closed, by its
// address, for the refresh that follows. That refresh swaps the link out with
// its row, and focus goes back to the row's own link in the new region, not to
// the top of the table. Good for a few seconds only, so a later swap never
// claims it.
const RETURN_TRIGGER_WINDOW_MS = 3000;
let returnTrigger = null;

function rememberReturnTrigger(trigger) {
    const href = trigger && trigger.getAttribute ? trigger.getAttribute("href") : null;
    returnTrigger = href ? { href, at: Date.now() } : null;
}

// `href` without the address a dialog returns to, which differs between two
// triggers of one action.
function withoutReturnUrl(href) {
    const url = new URL(href, window.location.href);
    url.searchParams.delete("next");
    return url.href;
}

// The shown link in `root` to `href`: the same address first, else one that
// only returns somewhere else.
function shownLinkTo(href, root) {
    const links = Array.from(root.querySelectorAll("a[href]")).filter(
        (link) => link.offsetParent !== null,
    );
    const wanted = withoutReturnUrl(href);
    return (
        links.find((link) => link.getAttribute("href") === href) ||
        links.find((link) => withoutReturnUrl(link.getAttribute("href")) === wanted) ||
        null
    );
}

// The shown link in `region` with the remembered address, once.
function takeReturnTrigger(region) {
    const wanted = returnTrigger;
    returnTrigger = null;
    if (!wanted || Date.now() - wanted.at > RETURN_TRIGGER_WINDOW_MS) return null;
    return shownLinkTo(wanted.href, region);
}

// The shown button of the action menu named `menuKey` within `root`. The table
// and its cards each hold a copy, and only one of them is on screen. Alpine has
// not started on a swapped region yet, so the cloak around a new button is
// lifted first: a cloaked button has no box and cannot take focus.
function actionMenuButton(menuKey, root) {
    const buttons = Array.from(
        root.querySelectorAll(
            `[data-action-menu="${CSS.escape(menuKey)}"] [aria-haspopup="menu"]`,
        ),
    );
    buttons.forEach((button) => button.closest("[x-cloak]")?.removeAttribute("x-cloak"));
    return buttons.find((button) => button.getClientRects().length > 0) || null;
}

// What took the place of `trigger` when its region was refreshed, looked for
// within `root`: a dialog's trigger, or a link or menu button that held focus.
// Anything in an action menu is replaced by that menu's button, for as long as
// the menu is still there. A link is otherwise matched by its address. In a
// table that fetches rows on opening, a link with no such match is replaced by
// the toggle of the row it was in. Else null.
function replacedTrigger(trigger, root = document) {
    if (!trigger || trigger.isConnected) return null;
    const menu = trigger.closest("[data-action-menu]");
    const button = menu && actionMenuButton(menu.dataset.actionMenu, root);
    if (button) return button;
    const href = trigger.getAttribute("href");
    if (!href) return null;
    return shownLinkTo(href, root) || rowToggle(trigger);
}

// The shown toggle of the row `trigger` was in. The trigger still sits in its
// row in the detached region, which gives the row's id.
function rowToggle(trigger) {
    if (!trigger.closest("[data-child-rows-on-open]")) return null;
    const row = trigger.closest("tr[id], li[id]");
    if (!row) return null;
    const rowId = row.id.replace(/-card$/, "");
    return (
        Array.from(document.querySelectorAll(`[data-row="${CSS.escape(rowId)}"]`)).find(
            (toggle) => toggle.offsetParent !== null,
        ) || null
    );
}

// The row a table has just tried to move, for the refresh that follows. That
// swaps the row's handle out, and focus goes to its new one. Set when the save
// is answered, so a slow save does not use up the window.
let returnHandle = null;

function rememberReturnHandle(regionId, rowId) {
    returnHandle = { regionId, rowId, at: Date.now() };
}

// The shown handle of the remembered row in `region`, once. Alpine has not yet
// started on a region htmx has just swapped in, so x-cloak is lifted here: a
// cloaked handle cannot take focus.
function takeReturnHandle(region) {
    const wanted = returnHandle;
    returnHandle = null;
    if (!wanted || wanted.regionId !== region.id) return null;
    if (Date.now() - wanted.at > RETURN_TRIGGER_WINDOW_MS) return null;
    const handles = Array.from(
        region.querySelectorAll(
            `[data-sortable-item="${CSS.escape(wanted.rowId)}"] [data-sortable-handle]`,
        ),
    );
    handles.forEach((handle) => handle.removeAttribute("x-cloak"));
    return handles.find((handle) => handle.getClientRects().length > 0) || null;
}

// How close to an edge of the scroller a dragged item's pointer starts it
// scrolling, and the most it scrolls in one frame.
const EDGE_SCROLL_ZONE_PX = 48;
const EDGE_SCROLL_MAX_PX = 16;

// What scrolls `element` up and down: its nearest ancestor that can and has
// more than it shows, else the page. A wrapper that only scrolls sideways
// computes to overflow-y auto too, so the heights are compared.
function scrollerOf(element) {
    const page = document.scrollingElement;
    for (let node = element.parentElement; node && node !== page; node = node.parentElement) {
        const { overflowY } = getComputedStyle(node);
        if (/^(auto|scroll)$/.test(overflowY) && node.scrollHeight > node.clientHeight) {
            return node;
        }
    }
    return page;
}

// How far to scroll `scroller` in a frame with the pointer at `y`, further the
// nearer the edge. Zero away from both edges.
function edgeScrollStep(scroller, y) {
    // The page's box is the window, not its document element's rectangle.
    const box =
        scroller === document.scrollingElement
            ? { top: 0, bottom: window.innerHeight }
            : scroller.getBoundingClientRect();
    const above = Math.max(box.top, 0) + EDGE_SCROLL_ZONE_PX - y;
    const below = y - (Math.min(box.bottom, window.innerHeight) - EDGE_SCROLL_ZONE_PX);
    const depth = Math.min(Math.max(above, below, 0), EDGE_SCROLL_ZONE_PX);
    const step = Math.ceil((depth / EDGE_SCROLL_ZONE_PX) * EDGE_SCROLL_MAX_PX);
    return above > below ? -step : step;
}

// Adds a listener and records it alongside its target, type and options, so
// a component's destroy() can remove every listener it registered without
// hand-listing them a second time. options is passed through to both calls
// unchanged (e.g. `true` for a capture-phase listener), since
// removeEventListener only matches a listener registered with the same
// capture flag. Shared by appModal, quickView and liveForm.
function trackListener(handlers, target, type, handler, options) {
    target.addEventListener(type, handler, options);
    handlers.push([target, type, handler, options]);
}

// The row-detail toggles open in a region, by the data-row-key that names them
// across a swap, which the positional detail ids do not survive. Shared by
// panelPoller and eventRefresh, with reopenRows.
function openRowKeys(region) {
    if (region === null) return [];
    return Array.from(
        region.querySelectorAll('button[data-row-key][aria-expanded="true"]'),
    ).map((button) => button.dataset.rowKey);
}

function reopenRows(region, keys) {
    if (region === null || keys.length === 0) return;
    Array.from(region.querySelectorAll("button[data-row-key]"))
        .filter((button) => keys.includes(button.dataset.rowKey))
        .forEach((button) => {
            document.getElementById(button.getAttribute("aria-controls")).hidden =
                false;
            button.setAttribute("aria-expanded", "true");
        });
}

// The button that opens the `role="menu"` holding `trigger`, or null when
// `trigger` is not in a menu. The button is found by the markup every dropdown
// menu shares, so a host's own dropdown works too: the nearest ancestor of the
// menu that has an `aria-haspopup="menu"` button as a direct child.
function menuButtonOf(trigger) {
    const menu = trigger.closest('[role="menu"]');
    for (let node = menu ? menu.parentElement : null; node; node = node.parentElement) {
        const button = Array.from(node.children).find((child) =>
            child.matches('[aria-haspopup="menu"]')
        );
        if (button) return button;
    }
    return null;
}

// The element focus goes back to for a dialog opened by `trigger`: the
// trigger itself while it can take focus, else null. A menu item whose menu
// has closed counts as hidden even while the menu's leave transition is still
// running, so focus goes to the menu's own button instead: the item request
// that opened the dialog closed the menu.
function focusableReturnTarget(trigger) {
    if (!trigger || !document.body.contains(trigger)) return null;
    const isShown = (element) => element.getClientRects().length > 0;
    const menuButton = menuButtonOf(trigger);
    const inClosedMenu =
        menuButton !== null &&
        trigger !== menuButton &&
        menuButton.getAttribute("aria-expanded") !== "true";
    if (!inClosedMenu && isShown(trigger)) return trigger;
    return menuButton && inClosedMenu && isShown(menuButton) ? menuButton : null;
}

// Where focus goes when the element it was on has left `region`: the region's
// table anchor, else its first heading (or its panel card's), else the page
// content, which is also where it goes with no region.
function focusRegionFallback(region, options) {
    let fallback = region?.querySelector("[data-table-anchor]");
    if (!fallback && region) {
        const headings = "h1, h2, h3, h4, h5, h6";
        // A region inside a panel card has no heading of its own: the
        // card's heading names it.
        fallback =
            region.querySelector(headings) ||
            (region.closest("[data-panel]") || region).querySelector(headings);
        if (fallback) fallback.setAttribute("tabindex", "-1");
    }
    const focusTo = fallback || document.getElementById("main-content");
    if (focusTo) focusTo.focus(options);
}

// Returns focus to the element that opened a dialog, or that was left for a
// toast card. When that element is no longer in the DOM (an htmx navigation
// that followed the same close can remove it) or cannot take focus, focus goes
// to the fallback of the region noted for it, else to #main-content. Focus
// never scrolls the page: a close that precedes a navigation would otherwise
// leave the new page scrolled by the focused element's offset. Shared by
// appModal, quickView and the toast cards.
function focusTriggerOrMain(trigger) {
    const target = focusableReturnTarget(trigger);
    if (target) {
        target.focus({ preventScroll: true });
        return;
    }
    const regionId = trigger && returnRegions.get(trigger);
    focusRegionFallback(regionId ? document.getElementById(regionId) : null, {
        preventScroll: true,
    });
}

// Writes the dirty form's own discard wording into a host's discard prompt,
// as text and never HTML, and puts the prompt's defaults back when the form
// names none: the prompt outlives each form, so the last form's wording would
// otherwise stay. Shared by appModal and quickView.
function fillDiscardPrompt(prompt, form) {
    const wording = form ? form.dataset : {};
    const parts = [
        [prompt.querySelector("[data-discard-title]"), wording.discardTitle],
        [prompt.querySelector("[data-discard-body]"), wording.discardBody],
    ];
    parts.forEach(([element, text]) => {
        if (!element) return;
        if (element.dataset.discardDefault === undefined) {
            element.dataset.discardDefault = element.textContent;
        }
        element.textContent = text || element.dataset.discardDefault;
    });
}

// Tracks whether the forms inside a container differ from what they held at
// the last snapshot(), so a field edited and then changed back reads clean.
// A form's entries() order is stable, so the joined pairs are safe to compare
// as strings. The order of the forms themselves is not an edit: a script may
// move them about after the snapshot.
// `ignore` is a selector for fields that never count as an edit (hidden
// inputs a script rewrites on its own). snapshot() takes the names of fields
// to record as empty: used when the server hands back text the user has not
// sent, so that text still reads as an edit.
function dirtyTracker(container, ignore = "") {
    let baseline = [];

    function read(form) {
        const data = new FormData(form);
        if (ignore) {
            form.querySelectorAll(ignore).forEach((field) => data.delete(field.name));
        }
        return data;
    }

    function serialiseValue(value) {
        if (!(value instanceof File)) return value;
        // An input with nothing chosen yields a nameless, empty File whose
        // lastModified is the moment it was read, so it would never match the
        // baseline.
        if (!value.name && value.size === 0) return "";
        return `${value.name}:${value.size}:${value.lastModified}`;
    }

    function serialise(formData) {
        if (!formData) return "";
        return Array.from(formData.entries())
            .map(([name, value]) => `${name}=${serialiseValue(value)}`)
            .join("&");
    }

    // Every form counts, so a fragment with several is guarded as a whole.
    function readAll() {
        return Array.from(container.querySelectorAll("form"), read);
    }

    // One entry per form, so of two identical forms each still counts. JSON
    // keeps the entries apart, whatever a value contains.
    function fingerprint(formDataList) {
        return JSON.stringify(formDataList.map(serialise).sort());
    }

    return {
        snapshot(blankFields = []) {
            baseline = readAll();
            baseline.forEach((data) =>
                blankFields.filter((name) => data.has(name)).forEach((name) => data.set(name, "")),
            );
        },
        isDirty() {
            const forms = readAll();
            return forms.length > 0 && fingerprint(forms) !== fingerprint(baseline);
        },
        // Whether any form but `skipped` differs from every form recorded.
        isDirtyApartFrom(skipped) {
            const unmatched = baseline.map(serialise);
            return Array.from(container.querySelectorAll("form")).some((form) => {
                const match = unmatched.indexOf(serialise(read(form)));
                if (match === -1) return form !== skipped;
                unmatched.splice(match, 1);
                return false;
            });
        },
    };
}

// Whether an htmx response about to swap is a successful save that leaves no
// typed text behind: the form that sent it is the only one `tracker` finds
// edited. Asked before the swap, while the forms still hold what was typed.
function savesEverythingTyped(event, tracker) {
    const { xhr, requestConfig } = event.detail;
    return (
        xhr.status >= 200 &&
        xhr.status < 300 &&
        requestConfig.verb !== "get" &&
        !tracker.isDirtyApartFrom(requestConfig.elt.closest("form"))
    );
}

// The fields of a bulk picker the user can change: what a refresh must not
// overwrite. Hidden inputs, buttons and file inputs are the server's or
// cannot be set back.
function pickerFields(form) {
    return Array.from(form.elements).filter(
        (field) =>
            field.name &&
            !["hidden", "submit", "button", "reset", "file"].includes(field.type),
    );
}

// The picker fields whose value now differs from what a request carried,
// each with its value now: the edits made while the request was on its way.
function pickerEditsSince(form, sent) {
    const now = new FormData(form);
    const edits = new Map();
    new Set(pickerFields(form).map((field) => field.name)).forEach((name) => {
        const was = sent.getAll(name).map(String);
        const is = now.getAll(name).map(String);
        if (was.join("\u0000") !== is.join("\u0000")) edits.set(name, is);
    });
    return edits;
}

function applyPickerEdits(form, edits) {
    pickerFields(form).forEach((field) => {
        if (!edits.has(field.name)) return;
        const values = edits.get(field.name);
        if (field.type === "checkbox" || field.type === "radio") {
            field.checked = values.includes(field.value);
        } else if (field instanceof HTMLSelectElement) {
            Array.from(field.options).forEach((option) => {
                option.selected = values.includes(option.value);
            });
        } else {
            field.value = values[0] ?? "";
        }
    });
}

// The shown controls in `root` by a key that still names each one after `root` is
// rendered again: its id, else its name, else its label, since a dialog's own
// buttons have neither id nor name. Repeats of a key are numbered. The buttons
// in a <noscript> are elements too in a fragment htmx has parsed, never shown.
function controlsByKey(root) {
    const controls = new Map();
    const repeats = new Map();
    root.querySelectorAll(
        "a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex]",
    ).forEach((el) => {
        if (el.getClientRects().length === 0) return;
        const isChoice = ["checkbox", "radio", "submit"].includes(el.type);
        const own = el.name
            ? [el.name, isChoice ? el.value : ""]
            : [el.getAttribute("aria-label") || el.textContent.trim()];
        const key = JSON.stringify(el.id ? [el.id] : [el.tagName, el.type || "", ...own]);
        const count = repeats.get(key) || 0;
        repeats.set(key, count + 1);
        controls.set(`${count} ${key}`, el);
    });
    return controls;
}

// The keys of the controls in `root`, the focused one first and then the
// nearest to it, for focusNearest once `root` is rendered again. Of two as
// near, the one before comes first. Null when focus is not in `root`.
function focusPlace(root) {
    const controls = [...controlsByKey(root)];
    const at = controls.findIndex(([, el]) => el === document.activeElement);
    if (at === -1) return null;
    return controls
        .map(([key], index) => ({ key, distance: Math.abs(index - at) }))
        .sort((a, b) => a.distance - b.distance)
        .map(({ key }) => key);
}

// Focuses the first control of `place` that `root` still has and that can take
// focus. Returns whether there was one.
function focusNearest(root, place) {
    const controls = controlsByKey(root);
    return place.some((key) => {
        const control = controls.get(key);
        if (!control) return false;
        control.focus();
        return control === document.activeElement;
    });
}

document.addEventListener("alpine:init", () => {
    // A toast card (partials/toast_card.html). `running` and `requestClose`
    // are the names its close button binds. Every property is declared: one that
    // is not lands on a component around the regions, shared by all the cards.
    Alpine.data("panelToast", () => ({
        // True while the Undo request is out. Closing the card then would lose
        // the answer: htmx reports it on the button.
        running: false,
        _left: 0,
        _timer: null,
        _handlers: [],
        init() {
            const card = this.$root;
            toastCards.add(card);
            const stack = card.closest("[data-toast-stack]");
            if (stack) toastStackSize.observe(stack);
            trackListener(this._handlers, card, "focusin", (event) =>
                noteToastOrigin(card, event.relatedTarget));
            // Escape closes the card, and no dialog or sheet hears it.
            trackListener(this._handlers, card, "keydown", (event) => {
                if (event.key !== "Escape") return;
                event.preventDefault();
                event.stopPropagation();
                this.requestClose();
            });
            const offersUndo = card.hasAttribute("data-toast-undo");
            if (offersUndo) this.watchUndo();
            if (card.matches(PASSING_TOASTS)) {
                this.replaceEarlier();
                card.dataset.toastShown = "";
                this._left = offersUndo ? TOAST_UNDO_SHOWN_MS : TOAST_SHOWN_MS;
                this._timer = setInterval(() => this.tick(), TOAST_TICK_MS);
            }
            markToastKeyTarget();
        },
        destroy() {
            toastCards.delete(this.$root);
            markToastKeyTarget();
            clearInterval(this._timer);
            this._handlers.forEach(([target, type, handler, options]) => {
                target.removeEventListener(type, handler, options);
            });
        },
        // Marks the card while its Undo request is out. A request that was
        // answered, with the undo done or refused, takes the card with it; one
        // that failed leaves it, so Undo can be pressed again.
        watchUndo() {
            // Noted as the request leaves: disabling the button blurs it.
            let heldFocus = false;
            trackListener(this._handlers, this.$root, "htmx:beforeRequest", () => {
                heldFocus = this.$root.contains(document.activeElement);
                this.$root.dataset.toastUndoing = "";
                this.running = true;
            });
            trackListener(this._handlers, this.$root, "htmx:afterRequest", (event) => {
                delete this.$root.dataset.toastUndoing;
                this.running = false;
                if (event.detail.successful) removeToast(this.$root, heldFocus);
            });
        },
        // Removes the success and info cards of earlier arrivals. A card is
        // marked as it starts, so the others of this arrival are left alone, and
        // one whose Undo is out waits for its answer.
        replaceEarlier() {
            if (toastArrivalStarted) return;
            toastArrivalStarted = true;
            queueMicrotask(() => {
                toastArrivalStarted = false;
            });
            for (const card of document.querySelectorAll(PASSING_TOASTS)) {
                if (card.matches("[data-toast-shown]:not([data-toast-undoing])")) {
                    removeToast(card);
                }
            }
        },
        tick() {
            if (this.isPaused()) return;
            this._left -= TOAST_TICK_MS;
            if (this._left <= 0) this.requestClose();
        },
        // The time stands still while the reader is on the card, is away from
        // the window, cannot reach the card behind a modal dialog, or waits for
        // its Undo request. A tap leaves a touch screen hovering, so only a
        // pointer that hovers counts.
        isPaused() {
            return (
                (window.matchMedia("(hover: hover)").matches &&
                    this.$root.matches(":hover")) ||
                this.$root.contains(document.activeElement) ||
                !document.hasFocus() ||
                document.querySelector("dialog:modal") !== null ||
                this.$root.hasAttribute("data-toast-undoing")
            );
        },
        requestClose() {
            if (this.running) return;
            removeToast(this.$root);
        },
    }));

    // The one shared modal <dialog> (partials/modal_host.html) every panel
    // action's fragment loads into. It sits inside sidePanel's x-data scope
    // (both modal_host and quick_view_host are nested in the wrapper
    // _base_interface.html opens for the sidebar), so every property here
    // is prefixed to avoid a name a nested Alpine scope falls through to:
    // assigning a property an ancestor scope already owns (e.g. a bare
    // "dialog" or "body", which sidePanel and other components also use)
    // overwrites the ancestor's own property instead of shadowing it
    // locally, silently corrupting that component's state.
    Alpine.data("appModal", () => ({
        _trigger: null,
        _handlers: [],
        dirty: false,
        // True while a confirm that runs in the request is under way: the
        // dialog cannot be closed, because closing would not stop the run.
        running: false,
        _runXhr: null,
        runningMessage() {
            // Filled only while a run is under way, so a screen reader announces it then.
            return this.running ? "This is running and can't be stopped. Wait for it to finish." : "";
        },
        // Only the confirm of a run that happens in the request locks the dialog;
        // the picker's refresh requests and the page's polls come from other elements.
        _isInRequestRun(elt) {
            return Boolean(elt.matches?.("form[data-runs-in-request]")) && this._body.contains(elt);
        },
        // After the swap htmx still reports the old, detached form as the
        // requester, so match on the attribute, not on the element.
        _isPickerRefresh(event) {
            const elt = event.detail.requestConfig?.elt;
            return elt instanceof HTMLFormElement && elt.hasAttribute("data-bulk-picker");
        },
        // A request that only renders the dialog again for a changed field.
        _isRefresh(event) {
            return (
                this._isPickerRefresh(event) ||
                Boolean(event.detail.requestConfig?.elt?.matches?.("[data-refresh-field]"))
            );
        },
        _pickerEdits: null,
        // Where focus is as a refresh is about to replace the body.
        _focusPlace: null,
        // The bulk confirm under way, if any: a picker refresh that answers
        // while it is must not put a confirm back over the run.
        _confirmXhr: null,
        // Set as each response is about to swap into the body, and the
        // request whose answer closed the dialog from the discard prompt.
        _savedEverything: false,
        _closedXhr: null,
        init() {
            this._dialog = this.$el;
            this._body = document.getElementById("app-modal-body");
            this._tracker = dirtyTracker(this._body);
            // Hidden inputs are rewritten by scripts, so they are not typed
            // text a save could leave behind.
            this._typedTracker = dirtyTracker(this._body, "input[type=hidden]");

            // hx-disabled-elt blurs the trigger before showModal() runs, so
            // native focus return cannot be relied on — the trigger is
            // recorded here instead, while it is still the active element.
            // The previous fragment is dropped here too, not on close: below
            // sm the sheet is still sliding out when close fires, and would
            // go down the screen empty.
            trackListener(this._handlers, document, "htmx:beforeRequest", (event) => {
                if (event.detail.target === this._body && !this._dialog.open) {
                    this._body.innerHTML = "";
                    this._trigger = event.detail.elt;
                }
            });

            // htmx:afterRequest fires for success, errors, timeouts and network
            // failures alike, so it is the one place the lock is released.
            trackListener(this._handlers, document, "htmx:beforeRequest", (event) => {
                if (!this._isInRequestRun(event.detail.elt)) return;
                this._runXhr = event.detail.xhr;
                this.running = true;
            });
            // The response swaps the form out before this fires, and htmx then
            // reports the swap target as the element, so the run is matched by
            // its request rather than by the form.
            trackListener(this._handlers, document, "htmx:afterRequest", (event) => {
                if (event.detail.xhr !== this._runXhr) return;
                this._runXhr = null;
                this.running = false;
            });
            trackListener(this._handlers, document, "htmx:beforeRequest", (event) => {
                const elt = event.detail.elt;
                if (elt.matches?.("form[data-bulk-confirm]") && this._body.contains(elt)) {
                    this._confirmXhr = event.detail.xhr;
                }
            });
            trackListener(this._handlers, document, "htmx:afterRequest", (event) => {
                if (event.detail.xhr === this._confirmXhr) this._confirmXhr = null;
            });

            // A picker refresh answers with the fields as they were when it
            // left. What the user has changed since is noted before the swap
            // replaces it, with the caret of the field they are in.
            trackListener(this._handlers, document, "htmx:beforeSwap", (event) => {
                if (event.detail.target !== this._body) return;
                this._focusPlace = this._isRefresh(event) ? focusPlace(this._body) : null;
                // The page's focus keeper would put focus on the dialog's title.
                if (this._focusPlace) event.detail.requestConfig.focusWasInTarget = false;
                this._pickerEdits = null;
                if (!this._isPickerRefresh(event)) return;
                // Leaving a field for Cancel or Confirm fires one last refresh.
                // Landing after the dialog closed, it would open it again;
                // landing while the confirm runs, or after its answer replaced
                // the picker, it would put the confirm back over the result.
                const form = event.detail.requestConfig.elt;
                if (!this._dialog.open || this._confirmXhr || !form.isConnected) {
                    event.detail.shouldSwap = false;
                    return;
                }
                const active = document.activeElement;
                this._pickerEdits = {
                    edits: pickerEditsSince(form, event.detail.requestConfig.formData),
                    caret:
                        active && form.contains(active) && active.id &&
                        typeof active.selectionStart === "number"
                            ? { id: active.id, start: active.selectionStart, end: active.selectionEnd }
                            : null,
                };
            });

            trackListener(this._handlers, document, "htmx:beforeSwap", (event) => {
                if (!this._body.contains(event.detail.target)) return;
                this._savedEverything =
                    !this._isPickerRefresh(event) &&
                    savesEverythingTyped(event, this._typedTracker);
            });

            // A history restore's swap carries no target in its detail.
            trackListener(this._handlers, document, "htmx:afterSwap", (event) => {
                const target = event.detail.target;
                if (!target) return;
                // A response fires this once for each element it swaps in,
                // and a body swap after the close would open the dialog again.
                if (this._closedXhr && event.detail.xhr === this._closedXhr) return;
                if (target === this._body) {
                    // A save that answers HX-Reswap: none leaves the body as
                    // it was, but its out-of-band elements (a toast) still fire
                    // this event naming the body as the target. Opening on them
                    // would bring the dialog back after closeModal.
                    if (event.detail.xhr?.getResponseHeader("HX-Reswap") === "none") return;
                    this._afterBodySwap(event);
                } else if (this._body.contains(target)) {
                    if (this._answerDiscardPrompt(event)) return;
                    // A region of the fragment came back with forms of its
                    // own: they are as the server rendered them.
                    if (target.querySelector("form")) this._snapshotForm();
                } else if (target.id === "main-content") {
                    // The HX-Location swap is outerHTML, so the pre-swap
                    // target detail still names the now-detached old
                    // element: match on id rather than node identity, since
                    // the live #main-content is a different node by now.
                    this._afterMainContentSwap();
                }
            });

            // A 204 never swaps, so success is only observable as this event.
            // Focus goes back to the trigger here, not only in the close
            // handler: Chromium fires "close" at the next rendering frame,
            // and the panel refresh this same response starts can swap in
            // before that. The refresh's focus keeper must find focus on the
            // trigger, inside the region it replaces, to move it into the
            // new region.
            trackListener(this._handlers, document.body, "closeModal", () => {
                this._closeAfterSave();
            });

            trackListener(this._handlers, this._dialog, "close", () => {
                this._releasePage();
                this._hideDiscardPrompt();
                this._tracker.snapshot();
                this._typedTracker.snapshot();
                this.dirty = false;
                this.running = false;
                this._runXhr = null;
                // A result announced in this open is not re-read on the next.
                // A host that shadows modal_host.html may lack the region.
                const status = document.getElementById("app-modal-status");
                if (status) status.textContent = "";
                // A refresh that swapped the trigger out before this event
                // fired has already placed focus in its new region: keep it.
                const active = document.activeElement;
                const placed =
                    active &&
                    active !== document.body &&
                    active.isConnected &&
                    !this._dialog.contains(active);
                if (placed && !focusableReturnTarget(this._trigger)) return;
                focusTriggerOrMain(replacedTrigger(this._trigger) || this._trigger);
            });

            // A dirty fragment is one whose form no longer matches the
            // snapshot taken right after it swapped in, so a field edited
            // and then changed back reads clean again.
            trackListener(this._handlers, this._body, "input", () => this._checkDirty());
            trackListener(this._handlers, this._body, "change", () => this._checkDirty());

            // The native "cancel" event fires for both Esc and requestClose(),
            // so this is the single place a dirty form can hold the dialog
            // open for requestClose(); Esc is handled by the keydown
            // listener below, because a second uncancelled Esc would close
            // the dialog despite this handler.
            trackListener(this._handlers, this._dialog, "cancel", (event) => {
                if (this.running) {
                    event.preventDefault();
                    return;
                }
                if (!this.dirty) return;
                event.preventDefault();
                this._showDiscardPrompt();
            });

            // Chromium does not let a page cancel a dialog's close request
            // twice without a user activation in between, so the guard above
            // alone lets a second Esc close the dialog. Handling the key
            // itself, and preventing its default, means no close request is
            // ever made for a dirty form.
            trackListener(this._handlers, document, "keydown", (event) => {
                if (event.key !== "Escape" || event.defaultPrevented) return;
                if (!this._dialog.open || !(this.dirty || this.running)) return;
                if (document.querySelector("dialog[open]:modal") !== this._dialog) return;
                event.preventDefault();
                if (!this.running) this._showDiscardPrompt();
            });

            // A click on the ::backdrop targets the dialog element itself, but
            // so does one on the dialog's own padding: only a click outside
            // the dialog's box is a backdrop click. It is only meaningful when
            // the fragment holds no form: a destructive confirmation or
            // read-only content, never something with unsaved input.
            trackListener(this._handlers, this._dialog, "click", (event) => {
                if (event.target !== this._dialog || this._body.querySelector("form")) {
                    return;
                }
                const box = this._dialog.getBoundingClientRect();
                const inside =
                    event.clientX >= box.left &&
                    event.clientX <= box.right &&
                    event.clientY >= box.top &&
                    event.clientY <= box.bottom;
                if (!inside) this._dialog.close();
            });

            // htmx caches the outgoing page's DOM before pushing the new URL,
            // so an open dialog would otherwise be part of that snapshot and
            // reopen on Back.
            trackListener(this._handlers, document, "htmx:beforeHistorySave", () => {
                if (this._dialog.open) this._dialog.close();
            });

            // The bottom fade (modal_host.html) shows while the body's content
            // lies below the fold: re-measured on scroll (which does not
            // bubble, so it is caught in the capture phase), when the body
            // changes size (a fragment landing, an image loading, a section
            // expanding), when the dialog resizes and when it opens.
            trackListener(this._handlers, this._dialog, "scroll", () => this._syncMoreBelow(), true);
            trackListener(this._handlers, this._dialog, "toggle", () => this._syncMoreBelow());
            trackListener(this._handlers, document, "htmx:afterSettle", () => this._syncMoreBelow());
            this._resizeObserver = new ResizeObserver(() => this._syncMoreBelow());
            this._resizeObserver.observe(this._body);
            this._resizeObserver.observe(this._dialog);
        },
        destroy() {
            this._handlers.forEach(([target, type, handler, options]) => {
                target.removeEventListener(type, handler, options);
            });
            if (this._resizeObserver) this._resizeObserver.disconnect();
        },
        _syncMoreBelow() {
            const dialog = this._dialog;
            dialog.querySelectorAll("[data-modal-scroll]").forEach((scroller) => {
                const more =
                    dialog.open &&
                    scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight > 8;
                scroller.dataset.moreBelow = more ? "true" : "false";
                scroller.style.setProperty(
                    "--modal-track",
                    `${scroller.offsetWidth - scroller.clientWidth}px`,
                );
                scroller.style.setProperty(
                    "--modal-pad-bottom",
                    getComputedStyle(scroller).paddingBottom,
                );
            });
        },
        requestClose() {
            if (typeof this._dialog.requestClose === "function") {
                this._dialog.requestClose();
            } else {
                this._dialog.close();
            }
        },
        // A form's own Cancel button is a deliberate choice to drop the
        // input, so it closes without the dirty-form guard that the close
        // control and Esc go through.
        cancel() {
            this._dialog.close();
        },
        // Brings the form back in place of the discard prompt. Called from
        // the prompt's "Keep editing" button.
        keepEditing() {
            this._hideDiscardPrompt();
            const form = this._body.querySelector("form");
            const field =
                form && form.querySelector("input:not([type=hidden]), select, textarea");
            if (field) field.focus();
        },
        // The only caller of close() from a button: the prompt has already
        // confirmed the loss of unsaved input, so no further guard applies.
        discard() {
            this._dialog.close();
        },
        // A dialog the server rendered open is not modal, so the server marks
        // the page behind it inert. Once it closes nothing else lifts that, and
        // the next dialog to open is an ordinary modal one.
        _releasePage() {
            if (!this._dialog.hasAttribute("data-server-open")) return;
            this._dialog.removeAttribute("data-server-open");
            this._dialog.removeAttribute("aria-modal");
            document
                .querySelectorAll("#interface-main[inert], [data-shell-navigation][inert]")
                .forEach((element) => element.removeAttribute("inert"));
        },
        _closeAfterSave() {
            this._dialog.close();
            // Before focus moves: an inert element cannot take it.
            this._releasePage();
            const target = focusableReturnTarget(this._trigger);
            if (target) target.focus({ preventScroll: true });
            rememberReturnTrigger(this._trigger);
        },
        // A response that lands in the body while the discard prompt is up. A
        // save that leaves nothing to discard closes the dialog, and returns
        // true. A refused one brings the form back with its errors.
        _answerDiscardPrompt(event) {
            if (!this._body.hidden) return false;
            if (event.detail.xhr.status === 422) {
                this._hideDiscardPrompt();
                return false;
            }
            if (!this._savedEverything) return false;
            this._closedXhr = event.detail.xhr;
            this._closeAfterSave();
            return true;
        },
        _afterBodySwap(event) {
            if (this._answerDiscardPrompt(event)) return;
            // A refresh's answer gets back what was typed while it was out,
            // before the snapshot below, as input typed before it is.
            const kept = event.detail.requestConfig?.panelRefreshKept;
            const keptFocus = kept ? keepRefreshInput(this._body, kept) : null;
            // A fresh snapshot for every fragment that lands in the body,
            // whether this is the initial open, a "save and add another"
            // re-render or a 422: the guard always compares against what is
            // on screen right now, not what was there before.
            this._snapshotForm();
            // htmx wires a swapped-in fragment's hx-* attributes in its settle
            // phase, a beat after afterSwap. Opening the dialog first would
            // show controls that ignore the first interaction (a select whose
            // hx-get fires on change), so wire them now; process is idempotent.
            htmx.process(this._body);
            // The new body may be what the dialog first scrolls or shows a
            // track for, and the dialog's own size need not change.
            this._syncMoreBelow();
            if (!this._dialog.open) {
                // The fragment is already in the DOM, so native autofocus
                // picks the initial focus.
                this._dialog.showModal();
                this._retireAutofocus();
                return;
            }
            if (this._isPickerRefresh(event)) {
                // A refresh only updates the preview, whatever its status: the
                // fields keep what was typed since it left, and focus stays on
                // the control the user is on. htmx has put it back only on one
                // with an id.
                if (!this._body.contains(document.activeElement)) this._restoreFocusPlace();
                this._restorePickerEdits();
                this._retireAutofocus();
                return;
            }
            if (event.detail.xhr.status === 422) {
                // The error target is focused once the swap has settled. A
                // message dialog reports no errors: its autofocus element,
                // Close, takes focus instead.
                const fallback = this._body.querySelector("[autofocus]");
                this._retireAutofocus();
                const focusError = () => {
                    const summary = this._body.querySelector("[data-error-summary]");
                    if (summary) {
                        summary.focus();
                    } else if (!focusFirstInvalid(this._body)) {
                        fallback?.focus();
                    }
                };
                this._body.addEventListener("htmx:afterSettle", focusError, {
                    once: true,
                });
                return;
            }
            // A refresh leaves the focus on the control the user was on.
            if (keptFocus) {
                keptFocus.focus();
            } else if (!this._restoreFocusPlace()) {
                const field = this._body.querySelector("[autofocus]");
                if (field) field.focus();
            }
            this._retireAutofocus();
        },
        _restoreFocusPlace() {
            const place = this._focusPlace;
            this._focusPlace = null;
            return place !== null && focusNearest(this._body, place);
        },
        // The dialog applies a fragment's initial focus itself, once, as it
        // lands. htmx would focus the fragment's [autofocus] element again
        // when the swap settles, a beat later, taking focus back from a
        // control the user has already moved to. With the attribute gone
        // there is nothing left for it to find.
        _retireAutofocus() {
            this._body
                .querySelectorAll("[autofocus]")
                .forEach((el) => el.removeAttribute("autofocus"));
        },
        _restorePickerEdits() {
            const noted = this._pickerEdits;
            this._pickerEdits = null;
            const form = this._body.querySelector("form[data-bulk-picker]");
            if (!noted || !form || noted.edits.size === 0) return;
            applyPickerEdits(form, noted.edits);
            // The baseline is the server's render, so the kept edits read as
            // edits to the dirty-form guard.
            this._checkDirty();
            const caret = noted.caret;
            const field = caret && document.getElementById(caret.id);
            if (field && field === document.activeElement && form.contains(field)) {
                field.setSelectionRange(caret.start, caret.end);
            }
            // The preview just swapped in was worded from older values, and a
            // refresh asked for meanwhile left from the form this swap
            // replaced, so htmx dropped it. One more refresh words the title,
            // preview and errors from what is on screen; it settles once a
            // refresh lands with nothing changed since it left.
            if (!this._confirmXhr) htmx.trigger(form, "change");
        },
        _afterMainContentSwap() {
            // htmx handles HX-Trigger before HX-Location: closeModal already
            // focused the trigger by the time this swap removes it from the
            // DOM, which drops focus to <body>. Only then does this claim it.
            if (this._trigger && document.activeElement === document.body) {
                document.getElementById("main-content").focus();
            }
            this._trigger = null;
        },
        _snapshotForm() {
            this._tracker.snapshot();
            this._typedTracker.snapshot();
            // A discard prompt still up is still unanswered: Esc must not
            // close the dialog behind it.
            this.dirty = this._body.hidden;
        },
        _checkDirty() {
            this.dirty = this._tracker.isDirty();
        },
        // The prompt takes the fragment's place, and the dialog's
        // accessible name moves to the prompt's heading with it.
        _showDiscardPrompt() {
            const prompt = this._dialog.querySelector("[data-discard-prompt]");
            if (!prompt) return;
            fillDiscardPrompt(prompt, this._body.querySelector("form"));
            this._body.hidden = true;
            prompt.hidden = false;
            this._dialog.setAttribute("aria-labelledby", "app-modal-discard-title");
            const keepEditingButton = prompt.querySelector("[autofocus]");
            if (keepEditingButton) keepEditingButton.focus();
        },
        _hideDiscardPrompt() {
            const prompt = this._dialog.querySelector("[data-discard-prompt]");
            if (prompt) prompt.hidden = true;
            this._body.hidden = false;
            this._dialog.setAttribute("aria-labelledby", "app-modal-title");
        },
    }));

    // The drawer (partials/quick_view_host.html) a row's quick-view trigger
    // loads into. It sits inside sidePanel's x-data scope alongside appModal
    // (both are siblings under _base_interface.html's sidebar wrapper), so —
    // for the same reason appModal's own state is prefixed — every name here
    // is one neither sidePanel nor appModal already owns. That has to hold
    // even for a name each of them only assigns inside init() rather than
    // declaring up front (as appModal's own _dialog and _body do): Alpine
    // resolves an as-yet-undeclared "this.x = …" against the whole scope
    // chain, so appModal's and quickView's _open() ended up sharing one
    // dialog reference — whichever component's init() ran last — until each
    // of _dialog/_body/_trigger/_handlers below got its own "qv" name.
    Alpine.data("quickView", () => ({
        // Never true here. The shared dialog footer and close button bind
        // `disabled` to `running`, and the CSP build throws on a name no
        // scope declares, so every host those components render in owns one.
        running: false,
        _qvTrigger: null,
        _shownUrl: null,
        _stale: false,
        _qvDirty: false,
        _pendingAction: null,
        _qvSavedEverything: false,
        _entityId: null,
        _refreshHandlers: [],
        _lastUrl: null,
        _qvHandlers: [],
        init() {
            this._qvDialog = this.$el;
            this._qvBody = document.getElementById("quick-view-body");
            this._title = document.getElementById("quick-view-title");
            this._subtitle = document.getElementById("quick-view-subtitle");
            this._openLink = document.getElementById("quick-view-open");
            this._status = document.getElementById("quick-view-status");
            this._skeletonTemplate = this._qvDialog.querySelector(
                "[data-quick-view-skeleton]",
            );
            this._errorTemplate = this._qvDialog.querySelector("[data-quick-view-error]");
            this._discardPrompt = this._qvDialog.querySelector(
                "[data-discard-prompt]",
            );
            // Hidden inputs (the composer's draft flag and send key) are
            // rewritten by scripts and by every send; only fields a person
            // edits count towards an unsent draft.
            this._qvTracker = dirtyTracker(this._qvBody, "input[type=hidden]");

            trackListener(this._qvHandlers, document, "htmx:confirm", (event) => {
                // A history restore (Back, with historyCacheSize 0) replaces
                // the whole <body>, recreating this component on a fresh
                // dialog rather than leaving the old one in place the way a
                // plain #main-content swap does. Alpine's own teardown of the
                // outgoing instance can lag behind a click on the newly
                // restored trigger, so this stale instance — still carrying
                // the _shownUrl of whatever it last showed — would otherwise
                // intercept the event and call show() on its own
                // detached dialog instead of leaving it to the fresh
                // instance. Bailing out here once the dialog is no longer in
                // the document makes that race harmless.
                if (!this._qvDialog.isConnected) return;
                const trigger = event.detail.elt;
                if (!trigger || !trigger.matches('[aria-controls="quick-view"]')) return;
                const url = event.detail.path;
                if (url === this._shownUrl && this._qvDialog.open) {
                    event.preventDefault();
                    this._requestClose();
                    return;
                }
                if (url === this._shownUrl && !this._stale) {
                    event.preventDefault();
                    this._open(trigger);
                    return;
                }
                if (this._qvDialog.open && this._qvDirty) {
                    // Hold the request until the prompt is answered.
                    event.preventDefault();
                    this._showDiscardPrompt(() => {
                        this._open(trigger);
                        this._startLoading(trigger, url);
                        event.detail.issueRequest(true);
                    });
                    return;
                }
                this._open(trigger);
                this._startLoading(trigger, url);
            });

            // A fragment is dirty when its form no longer matches the snapshot
            // taken as it swapped in.
            trackListener(this._qvHandlers, this._qvBody, "input", () => this._checkDirty());
            trackListener(this._qvHandlers, this._qvBody, "change", () => this._checkDirty());

            trackListener(this._qvHandlers, document, "htmx:beforeSwap", (event) => {
                if (!this._isBoxSwap(event.detail.target)) return;
                this._qvSavedEverything = savesEverythingTyped(event, this._qvTracker);
            });

            trackListener(this._qvHandlers, document, "htmx:afterSwap", (event) => {
                if (event.detail.target === this._qvBody) {
                    this._afterBodySwap(event);
                } else if (this._isBoxSwap(event.detail.target)) {
                    // A send replaces the form inside the body without
                    // reloading the drawer: what is on screen is the new
                    // baseline, except text the server returned unsent.
                    const refused = event.detail.xhr.status === 422;
                    if (refused) this._hideDiscardPrompt();
                    this._snapshotBody(refused ? ["body"] : []);
                    // With the prompt still up, a save that leaves nothing to
                    // discard goes on to what the prompt was holding.
                    if (this._qvBody.hidden && this._qvSavedEverything) this.discard();
                }
                // Any swap can recreate a trigger (e.g. a table refetch), so
                // this runs unconditionally rather than only for the body.
                this._syncExpanded();
            });

            trackListener(this._qvHandlers, document, "htmx:responseError", (event) =>
                this._handleBodyError(event),
            );
            trackListener(this._qvHandlers, document, "htmx:sendError", (event) =>
                this._handleBodyError(event),
            );

            // Single point every dismiss route (Esc, requestClose()) funnels
            // through.
            trackListener(this._qvHandlers, this._qvDialog, "close", () => {
                // A dialog reopened in the other mode (see the breakpoint
                // listener below) is still on screen.
                if (this._qvDialog.open) return;
                this._hideDiscardPrompt();
                this._qvTracker.snapshot();
                this._qvDirty = false;
                this._syncExpanded();
                focusTriggerOrMain(this._qvTrigger);
            });

            // A modal dialog closes on Escape by itself; cancel routes that
            // through the same unsaved-draft guard as every other dismiss.
            trackListener(this._qvHandlers, this._qvDialog, "cancel", (event) => {
                event.preventDefault();
                this._requestClose();
            });

            // show() gives a dialog no Esc-to-close of its own, so this adds
            // it, and steps aside when some other dialog (e.g. #app-modal)
            // is the one currently in the top layer, or when some other
            // layer above the drawer (e.g. an open dropdown menu) already
            // consumed this Escape via preventDefault(). That layer's own
            // handler has to run first for this check to see it: this
            // listener stays on the bubble phase, and a capture-phase
            // Escape handler (dropdown-menu.html's onEscape) always
            // finishes before any bubble-phase listener runs, whatever
            // order the two components happened to initialise in.
            trackListener(this._qvHandlers, document, "keydown", (event) => {
                if (event.key !== "Escape") return;
                if (!this._qvDialog.open) return;
                if (document.querySelector("dialog[open]:modal")) return;
                if (event.defaultPrevented) return;
                this._requestClose();
            });

            // htmx caches the outgoing page's DOM before pushing the new
            // URL, so an open drawer would otherwise be part of that
            // snapshot and reopen on Back.
            trackListener(this._qvHandlers, document, "htmx:beforeHistorySave", () => {
                if (this._qvDialog.open) this._qvDialog.close();
            });
        },
        destroy() {
            this._qvHandlers.forEach(([target, type, handler, options]) => {
                target.removeEventListener(type, handler, options);
            });
            this._refreshHandlers.forEach(([eventName, handler]) => {
                document.body.removeEventListener(eventName, handler);
            });
        },
        requestClose() {
            this._requestClose();
        },
        // Brings the form back in place of the discard prompt.
        keepEditing() {
            this._hideDiscardPrompt();
            const field = this._qvBody.querySelector("textarea, input:not([type=hidden]), select");
            if (field) field.focus();
        },
        // The prompt has already confirmed the loss of the input, so the
        // action it held runs without the guard.
        discard() {
            const action = this._pendingAction;
            this._hideDiscardPrompt();
            this._qvDirty = false;
            if (action) action();
        },
        retry() {
            this._fetchBody(this._lastUrl);
        },
        // Never modal, at any width: the page behind the drawer stays
        // usable, so the next row can be previewed with a tap on it. A
        // modal is for a decision; a quick view is a look.
        _showDialog() {
            this._qvDialog.show();
        },
        _open(trigger) {
            if (!this._qvDialog.open) this._showDialog();
            this._openLink.href = trigger.href;
            this._openLink.hidden = trigger.hasAttribute("data-no-full-page");
            // Focus moves to the heading so a keyboard reader lands in the
            // drawer; closing returns it to the trigger.
            this._title.focus();
            this._qvTrigger = trigger;
            this._syncExpanded();
        },
        _startLoading(trigger, url) {
            const clone = this._skeletonTemplate.content.cloneNode(true);
            const root = clone.firstElementChild;
            if (root) {
                Array.from(trigger.attributes)
                    .filter((attr) => attr.name.startsWith("data-"))
                    .forEach((attr) => root.setAttribute(attr.name, attr.value));
            }
            this._qvBody.replaceChildren(clone);
            this._qvBody.setAttribute("aria-busy", "true");
            // The title comes only from the frame, so it stays blank until
            // one arrives rather than showing the last entity's.
            this._title.textContent = "";
            this._subtitle.textContent = "";
            // The drawer now belongs to this url, loaded or not, so a click on
            // any other trigger loads that one rather than reusing what was
            // shown before this load started.
            this._shownUrl = url;
        },
        _afterBodySwap(event) {
            this._qvBody.removeAttribute("aria-busy");
            const frame = this._qvBody.firstElementChild;
            const title = (frame && frame.dataset.quickViewTitle) || "";
            this._title.textContent = title;
            this._subtitle.textContent = (frame && frame.dataset.quickViewSubtitle) || "";
            this._snapshotBody();
            this._entityId = frame ? frame.dataset.entityId : null;
            this._shownUrl = event.detail.pathInfo.requestPath;
            this._stale = false;
            this._status.textContent = "Showing " + title;
            this._registerRefreshEvents(frame ? frame.dataset.refreshEvents : "");
        },
        _handleBodyError(event) {
            if (event.detail.target !== this._qvBody) return;
            this._qvBody.removeAttribute("aria-busy");
            this._qvBody.replaceChildren(this._errorTemplate.content.cloneNode(true));
            this._lastUrl = event.detail.pathInfo.requestPath;
            // The error block is not worth reusing: the next open refetches.
            this._stale = true;
        },
        _syncExpanded() {
            document.querySelectorAll('[aria-controls="quick-view"]').forEach((trigger) => {
                const isShown =
                    this._qvDialog.open && trigger.getAttribute("hx-get") === this._shownUrl;
                trigger.setAttribute("aria-expanded", isShown ? "true" : "false");
            });
        },
        // The events the shown content depends on. A matching event naming
        // the shown entity means its content may be out of date: refetch
        // immediately while open, or mark it stale so the next open
        // refetches instead of reusing what's already on screen.
        _registerRefreshEvents(names) {
            this._refreshHandlers.forEach(([eventName, handler]) => {
                document.body.removeEventListener(eventName, handler);
            });
            this._refreshHandlers = (names || "")
                .split(/\s+/)
                .filter(Boolean)
                .map((eventName) => {
                    const handler = (event) => this._handleRefreshEvent(event);
                    document.body.addEventListener(eventName, handler);
                    return [eventName, handler];
                });
        },
        _handleRefreshEvent(event) {
            const ids = (event.detail && event.detail.ids) || [];
            if (!ids.includes(this._entityId)) return;
            // A refetch would replace a draft the reader has not sent.
            if (this._qvDialog.open && !this._qvDirty) {
                this._fetchBody(this._shownUrl);
            } else {
                this._stale = true;
            }
        },
        _isBoxSwap(target) {
            return (
                !!target && (target.id === "quick-view-message-box" || this._qvBody.contains(target))
            );
        },
        _snapshotBody(blankFields = []) {
            this._qvTracker.snapshot(blankFields);
            // A discard prompt still up is still unanswered.
            this._qvDirty = this._qvBody.hidden;
            if (blankFields.length) this._checkDirty();
        },
        _checkDirty() {
            this._qvDirty = this._qvTracker.isDirty();
        },
        // Esc, the close control and a second click on the shown row all
        // ask first when the drawer holds an unsent draft.
        _requestClose() {
            if (this._qvDialog.open && this._qvDirty) {
                // The drawer keeps its content while closed, so a discarded
                // draft would reappear on reopen unless it is refetched.
                this._showDiscardPrompt(() => {
                    this._stale = true;
                    this._close();
                });
                return;
            }
            this._close();
        },
        // The prompt takes the body's place; pendingAction runs on Discard.
        _showDiscardPrompt(pendingAction) {
            if (!this._discardPrompt) {
                pendingAction();
                return;
            }
            this._pendingAction = pendingAction;
            fillDiscardPrompt(this._discardPrompt, this._qvBody.querySelector("form"));
            this._qvBody.hidden = true;
            this._discardPrompt.hidden = false;
            const keepButton = this._discardPrompt.querySelector("[autofocus]");
            if (keepButton) keepButton.focus();
        },
        _hideDiscardPrompt() {
            this._pendingAction = null;
            if (this._discardPrompt) this._discardPrompt.hidden = true;
            this._qvBody.hidden = false;
        },
        _fetchBody(url) {
            htmx.ajax("GET", url, {
                target: "#quick-view-body",
                swap: "innerHTML",
            });
        },
        _close() {
            if (this._qvDialog.open) this._qvDialog.close();
        },
    }));

    // Row selection for a table's bulk-action bar (cotton/data-table.html).
    // Lives on the table region so one scope covers the toolbar, the bar and
    // the table. The toolbar's search form is outside the bulk form, which is
    // why the handlers find the bulk form from the hidden mode input rather
    // than from the region. There is no persisted state: every region swap
    // re-renders the region from scratch, which is how a sort, search or
    // filter change clears the selection.
    Alpine.data("tableSelection", () => ({
        count: 0,
        // "keys" submits the ticked rows; "all_matching" submits every row
        // the table's filters match, minus the keys in `excluded`.
        mode: "keys",
        excluded: [],
        total: 0,
        page: 0,
        allChecked: false,
        regionId: "",

        init() {
            const bar = this.$el.querySelector("[data-total-count]");
            this.total = Number(bar.dataset.totalCount);
            this.page = Number(bar.dataset.pageCount);
            this.regionId = this.$el.id;
            // The stylesheet hides a pending bar; from here on x-show decides.
            bar.removeAttribute("data-selection-bar-pending");
        },

        // The bulk form, which the search form in the toolbar must never be
        // mistaken for: the hidden mode input belongs to the bulk form alone.
        _form() {
            return this.$refs.modeInput.form;
        },

        get hasSelection() {
            return this.count > 0;
        },

        get barVisible() {
            return this.hasSelection || this.running;
        },

        // The toolbar gives its row to the bar at every width. The bar's
        // display is bound the same way, so both change in the same frame:
        // x-show would apply a frame later and leave the table a row lower or
        // higher. Important, so it beats the toolbar's md:flex.
        toolbarClass() {
            return this.barVisible ? "hidden!" : "";
        },

        barStyle() {
            return { display: this.barVisible ? "" : "none" };
        },

        get countSentence() {
            if (this.running) return this.runLabel + " is running…";
            if (this.hasSelection) return this.count + " selected";
            return "";
        },

        // A background run started from this table, kept in the bulkRuns
        // store because every region swap rebuilds this component.
        get run() {
            return Alpine.store("bulkRuns").runs[this.regionId] || null;
        },

        get running() {
            return this.run !== null;
        },

        get runLabel() {
            return this.running ? this.run.label : "";
        },

        // The action buttons give way to the status line while a run is going,
        // so the bar does not grow a second row of disabled buttons.
        get actionsVisible() {
            return this.hasSelection && !this.running;
        },

        // Each row has one box that carries the name which submits its key: in
        // the <table>, or on its tile when the region draws tiles. Beside a
        // <table>, the row's card has a second box with no name that only
        // mirrors it, so the count and the submitted keys never depend on
        // which of the two is visible.
        _rowBoxes(form) {
            return Array.from(form.querySelectorAll('input[name="keys"]'));
        },

        // Every box of every row, or of the one row named by `rowKey`.
        _boxesFor(form, rowKey) {
            return Array.from(form.querySelectorAll("input[data-key]")).filter(
                (box) => rowKey === undefined || box.dataset.key === rowKey,
            );
        },

        _setChecked(form, checked, rowKey) {
            this._boxesFor(form, rowKey).forEach((box) => {
                box.checked = checked;
            });
        },

        // A row checkbox changed: its twin in the other layout follows it,
        // then the count and the page checkboxes are recomputed.
        update(event) {
            const form = this._form();
            const box = event && event.target;
            if (box && box.dataset && box.dataset.key !== undefined) {
                this._setChecked(form, box.checked, box.dataset.key);
            }
            this._recount();
        },

        // Recount the named row boxes and sync every page checkbox:
        // unchecked when none are ticked, indeterminate when some are,
        // checked when all are.
        _recount() {
            const form = this._form();
            const rowBoxes = this._rowBoxes(form);
            const checkedBoxes = rowBoxes.filter((box) => box.checked);
            const allChecked =
                rowBoxes.length > 0 && checkedBoxes.length === rowBoxes.length;
            this.allChecked = allChecked;
            if (this.mode === "all_matching") {
                // Only this page's rows can be unticked: a swap to another
                // page rebuilds the component and clears the selection.
                this.excluded = rowBoxes
                    .filter((box) => !box.checked)
                    .map((box) => box.value);
                this._syncExcludedInputs();
                this.count = this.total - this.excluded.length;
            } else {
                this.count = checkedBoxes.length;
            }
            form.querySelectorAll("[data-select-all]").forEach((box) => {
                box.checked = allChecked;
                box.indeterminate = checkedBoxes.length > 0 && !allChecked;
            });
        },

        _syncExcludedInputs() {
            const inputs = this.excluded.map((key) => {
                const input = document.createElement("input");
                input.type = "hidden";
                input.name = "excluded";
                input.value = key;
                return input;
            });
            this.$refs.excluded.replaceChildren(...inputs);
        },

        _setMode(mode) {
            this.mode = mode;
            this.$refs.modeInput.value = mode;
        },

        selectAllMatching() {
            this._setMode("all_matching");
            this.excluded = [];
            this._syncExcludedInputs();
            this.count = this.total;
        },

        // A control inside the bar that empties the selection takes the bar
        // away with it, so focus is moved to the page checkbox that is
        // actually on screen: the header's, or the one in the row that heads
        // the cards or tiles. That row is hidden while the bar shows, so the
        // search waits for the bar's going to bring it back.
        _returnFocus(event) {
            if (!event.target.closest("[data-total-count]")) return;
            this.$nextTick(() => {
                const box = Array.from(
                    this.$root.querySelectorAll("[data-select-all]"),
                ).find(
                    (candidate) =>
                        candidate.offsetParent !== null &&
                        !candidate.closest("[data-total-count]"),
                );
                if (box) box.focus();
            });
        },

        clearSelection(event) {
            this._setMode("keys");
            this.excluded = [];
            this._syncExcludedInputs();
            const form = this._form();
            this._setChecked(form, false);
            this.count = 0;
            this.allChecked = false;
            form.querySelectorAll("[data-select-all]").forEach((box) => {
                box.checked = false;
                box.indeterminate = false;
            });
            this._returnFocus(event);
        },

        toggleAll(event) {
            const checked = event.target.checked;
            this._setChecked(this._form(), checked);
            this._recount();
            if (!this.hasSelection) this._returnFocus(event);
        },

        get allMatchingMode() {
            return this.mode === "all_matching";
        },

        // Every row the table's filters match is selected: in all_matching
        // mode nothing has been unticked, and in page mode the page holds
        // every match and every row on it is ticked.
        get allMatchingSelected() {
            if (!this.hasSelection) return false;
            if (this.allMatchingMode) return this.excluded.length === 0;
            return this.allChecked && this.total <= this.page;
        },

        get selectAllLabel() {
            return this.allMatchingSelected
                ? "Deselect all"
                : "Select all " + this.total;
        },

        // One link for both directions. Selecting ticks the visible rows
        // first so the page checkboxes agree with the count; only a table
        // with more matches than this page switches to all_matching mode.
        activateSelectAll(event) {
            if (this.allMatchingSelected) {
                this.clearSelection(event);
                return;
            }
            this._setChecked(this._form(), true);
            this._recount();
            if (this.total > this.page) this.selectAllMatching();
        },
    }));

    // Background bulk runs, keyed by the id of the table region they were
    // started from. A confirmed run too large for one request answers with
    // a bulkRunStarted event; the run's status URL is then polled until it
    // returns the result modal, whose HX-Trigger refreshes the table. A 204
    // means still running. Leaving the table drops the run here: the
    // requester gets a notification instead.
    Alpine.store("bulkRuns", {
        runs: {},
        _timers: {},

        init() {
            document.body.addEventListener("bulkRunStarted", (event) => {
                this.start(event.detail);
            });
            document.addEventListener("htmx:afterRequest", (event) => {
                const path = event.detail.pathInfo && event.detail.pathInfo.requestPath;
                const region = Object.keys(this.runs).find(
                    (key) => this.runs[key].status_url === path,
                );
                if (region && event.detail.xhr.status !== 204) this.finish(region);
            });
        },

        start(detail) {
            this.finish(detail.region);
            this.runs[detail.region] = detail;
            this._timers[detail.region] = setInterval(() => this._poll(detail.region), 2000);
        },

        finish(region) {
            clearInterval(this._timers[region]);
            delete this._timers[region];
            delete this.runs[region];
        },

        _poll(region) {
            const anchor = document.querySelector(`#${region} [data-table-anchor]`);
            if (!anchor) {
                this.finish(region);
                return;
            }
            // Never replace a modal the reader has open, and don't poll a
            // hidden tab; the next tick tries again.
            if (document.hidden || document.getElementById("app-modal").open) return;
            htmx.ajax("GET", this.runs[region].status_url, {
                source: anchor,
                target: "#app-modal-body",
                swap: "innerHTML",
            });
        },
    });

    // Re-requests a region when a named event reaches the body
    // (panel_framework/partials/list_refresh.html and the instance header).
    // data-refresh-events: space-separated event names. data-url: the
    // address to request; the address bar's query string is appended, since
    // it holds every table's live state, so a list stays on the reader's
    // page, sort, search and filters. Without data-url the request goes to
    // the address bar's own path and query, so an instance page keeps its
    // active tab. data-target and data-select are selectors, data-swap an
    // htmx swap style (outerHTML by default). The host sits inside or beside
    // the region it refreshes.
    // The search field above a long filter's options. An option shows when
    // its label contains the text, case ignored; a group with no option left
    // is hidden. A collapsed group (the filter sheet's <details>) opens while
    // there is text, so its matches are in view.
    Alpine.data("filterSearch", () => ({
        query: "",

        filter() {
            const text = this.query.trim().toLowerCase();
            this.$root.querySelectorAll("[data-filter-option]").forEach((option) => {
                option.hidden = !option.dataset.label.includes(text);
            });
            this.$root.querySelectorAll("[data-filter-group]").forEach((group) => {
                group.hidden =
                    group.querySelector("[data-filter-option]:not([hidden])") === null;
                if (text !== "" && group.tagName === "DETAILS") {
                    group.open = true;
                }
            });
        },
    }));

    // A range filter's From and To inputs have no name. Each end travels as a
    // prefixed value ("from:5", "to:9") of one URL parameter, written into the
    // named hidden input beside it, left empty while its end is blank.
    //
    // A From later or larger than its To is refused on submit, in the capture
    // phase so that htmx never sees the event. A blank end is NaN, which
    // compares as false. A form can hold several ranges: each reversed one
    // shows its message, and the first takes the focus.
    Alpine.data("rangeFilter", () => ({
        _handlers: [],

        init() {
            const refuse = (event) => {
                const from = this.$root.querySelector('[data-range-input="from"]');
                const to = this.$root.querySelector('[data-range-input="to"]');
                const message = this.$root.querySelector("[data-range-error]");
                // A host's older copy of the template has no message, and a
                // refusal that says nothing would look like a dead button.
                if (!message || !(from.valueAsNumber > to.valueAsNumber)) return;
                const isFirst = !event.defaultPrevented;
                event.preventDefault();
                event.stopPropagation();
                message.hidden = false;
                to.setAttribute("aria-invalid", "true");
                to.setAttribute("aria-describedby", message.id);
                if (isFirst) to.focus();
            };
            const form = this.$root.closest("form");
            trackListener(this._handlers, form, "submit", refuse, true);
        },

        destroy() {
            this._handlers.forEach(([target, type, handler, options]) => {
                target.removeEventListener(type, handler, options);
            });
        },

        sync() {
            const to = this.$root.querySelector('[data-range-input="to"]');
            const message = this.$root.querySelector("[data-range-error]");
            if (message) message.hidden = true;
            to.removeAttribute("aria-invalid");
            to.removeAttribute("aria-describedby");
            ["from", "to"].forEach((side) => {
                const input = this.$root.querySelector(`[data-range-input="${side}"]`);
                const hidden = this.$root.querySelector(`[data-range-value="${side}"]`);
                hidden.value = input.value === "" ? "" : `${side}:${input.value}`;
            });
        },
    }));

    Alpine.data("eventRefresh", () => ({
        _handlers: [],
        init() {
            const events = (this.$el.dataset.refreshEvents || "")
                .split(/\s+/)
                .filter(Boolean);
            events.forEach((eventName) => {
                const handler = () => this.refresh();
                document.body.addEventListener(eventName, handler);
                this._handlers.push([eventName, handler]);
            });
        },
        destroy() {
            this._handlers.forEach(([eventName, handler]) => {
                document.body.removeEventListener(eventName, handler);
            });
            this._handlers = [];
        },
        refresh() {
            const { url, target, select, swap } = this.$el.dataset;
            const requestUrl = url
                ? url + window.location.search
                : window.location.pathname + window.location.search;
            const options = {
                target,
                swap: swap || "outerHTML",
                headers: EVENT_REFRESH_HEADERS,
            };
            if (select) options.select = select;
            const keys = openRowKeys(document.querySelector(target));
            htmx
                .ajax("GET", requestUrl, options)
                .then(() => reopenRows(document.querySelector(target), keys));
        },
    }));

    // Reorders the items of its root by their handles: dragged with a mouse,
    // pen or finger, or picked up with Space or Enter, moved with the up and
    // down arrows, and dropped with Space or Enter or put back with Escape, or
    // moved one place by a button that runs step. Each keyboard step is
    // written to the root's data-sortable-status, naming the item by its
    // data-sortable-label. data-item-selector, data-handle-selector and
    // data-key-attribute on the root say what an item, its handle and its key
    // are. An item with no handle never moves, but others can be dropped
    // beside it. No element moves until the drop, which dispatches a bubbling
    // sortableMove event with detail {key, anchor, position, revert}: the item
    // went "before" or "after" the item keyed anchor, and revert() puts it
    // back. While the root has data-sortable-disabled, nothing can be picked
    // up.
    //
    // Every piece of state is declared here: an undeclared name is written to
    // the outermost x-data scope, where two instances would share it. _root is
    // kept because $el inside a handler is the element that was clicked.
    Alpine.data("panelSortable", () => ({
        _root: null,
        _handlers: [],
        // The item being dragged, every other item in order, the item's
        // starting index and the number of others above the landing place.
        item: null,
        others: [],
        start: 0,
        slot: 0,
        handle: null,
        pointerId: null,
        startY: 0,
        // True while the item is up without a pointer holding it.
        byKeyboard: false,
        // How far up and down the item may be moved from its own place.
        lowest: 0,
        highest: 0,
        // What a pointer drag scrolls when it nears an edge, how far down
        // that was at the press, where the pointer is and the pending frame.
        scroller: null,
        startScroll: 0,
        pointerY: 0,
        scrollFrame: null,
        init() {
            this._root = this.$el;
            const on = (type, handler) =>
                trackListener(this._handlers, this._root, type, handler);
            on("pointerdown", (event) => this.grab(event));
            on("pointermove", (event) => this.drag(event));
            on("pointerup", (event) => {
                if (event.pointerId === this.pointerId) this.drop();
            });
            on("pointercancel", (event) => {
                if (event.pointerId === this.pointerId) this.release();
            });
            on("click", (event) => this.activate(event));
            on("keydown", (event) => this.pressKey(event));
            on("focusout", (event) => {
                if (this.byKeyboard && event.target === this.handle) this.putBack();
            });
        },
        destroy() {
            this._handlers.forEach(([target, type, handler, options]) => {
                target.removeEventListener(type, handler, options);
            });
            this._handlers = [];
            this.release();
        },
        items() {
            const selector = this._root.dataset.itemSelector;
            return Array.from(this._root.querySelectorAll(selector)).filter(
                (item) => item.getClientRects().length > 0,
            );
        },
        keyOf(item) {
            return item.getAttribute(this._root.dataset.keyAttribute);
        },
        // The item and what belongs to it: the siblings after it that are not
        // items, such as a table row's detail row.
        groupOf(item) {
            const selector = this._root.dataset.itemSelector;
            const group = [item];
            let next = item.nextElementSibling;
            while (next && !next.matches(selector)) {
                group.push(next);
                next = next.nextElementSibling;
            }
            return group;
        },
        // How far down the screen the item's shown group reaches.
        bottomOf(item) {
            return Math.max(
                ...this.groupOf(item)
                    .filter((element) => element.getClientRects().length > 0)
                    .map((element) => element.getBoundingClientRect().bottom),
            );
        },
        grab(event) {
            const handle = event.target.closest(this._root.dataset.handleSelector);
            if (!handle || event.button !== 0) return;
            if (this.byKeyboard) this.putBack();
            if (this.item) return;
            // Keeps the press from starting a text selection.
            event.preventDefault();
            // Safari gives a pressed button no focus of its own.
            handle.focus({ preventScroll: true });
            const item = handle.closest(this._root.dataset.itemSelector);
            // Found before anything is lifted or drawn, which could itself
            // give an ancestor something to scroll.
            const scroller = scrollerOf(item);
            if (!this.pickUp(item)) return;
            this.scroller = scroller;
            this.startScroll = scroller.scrollTop;
            handle.setPointerCapture(event.pointerId);
            this.handle = handle;
            this.pointerId = event.pointerId;
            this.startY = this.pointerY = event.clientY;
        },
        // Space, Enter and a screen reader's activate command all arrive as a
        // click with no click count. A pointer's click has one, and its press
        // and release have already done the work.
        activate(event) {
            const handle = event.target.closest(this._root.dataset.handleSelector);
            if (!handle || event.detail !== 0) return;
            if (this.byKeyboard) {
                this.drop();
                return;
            }
            if (this.item) return;
            if (!this.pickUp(handle.closest(this._root.dataset.itemSelector))) return;
            this.handle = handle;
            this.byKeyboard = true;
            this.showMarker();
            this.announce(
                `${this.labelOf(this.item)} picked up, ${this.place(this.slot)}. ` +
                    "Use the up and down arrow keys to move it.",
            );
        },
        pressKey(event) {
            const pressed = event.key;
            // A held Enter repeats its click, which would pick up and drop
            // over and over.
            if (
                pressed === "Enter" &&
                event.repeat &&
                event.target.closest(this._root.dataset.handleSelector)
            ) {
                event.preventDefault();
                return;
            }
            if (!this.byKeyboard) return;
            if (pressed === "Escape") {
                // Escape would also close a dialog or sheet around the list.
                event.preventDefault();
                event.stopPropagation();
                this.putBack();
            } else if (pressed === "ArrowUp" || pressed === "ArrowDown") {
                event.preventDefault();
                this.moveSlot(pressed === "ArrowUp" ? -1 : 1);
            }
        },
        // One press of an up or down button, named by its data-direction: the
        // keyboard's one-place move, picked up and dropped at once.
        step() {
            const button = this.$el;
            if (this.byKeyboard) this.putBack();
            if (this.item) return;
            if (!this.pickUp(button.closest(this._root.dataset.itemSelector))) return;
            this.moveSlot(button.dataset.direction === "up" ? -1 : 1);
            this.drop();
        },
        // Moves the landing place one item up or down.
        moveSlot(by) {
            const slot = Math.min(Math.max(this.slot + by, 0), this.others.length);
            if (slot === this.slot) return;
            this.slot = slot;
            this.showMarker();
            this._root
                .querySelector("[data-sortable-marker]")
                ?.scrollIntoView({ block: "nearest" });
            this.announce(`${this.labelOf(this.item)}, ${this.place(slot)}.`);
        },
        putBack() {
            this.announce(`${this.labelOf(this.item)} put back, ${this.place(this.start)}.`);
            this.release();
        },
        labelOf(item) {
            return item.getAttribute("data-sortable-label");
        },
        // "place 2 of 12", counted from 1, for an item with `slot` others above it.
        place(slot) {
            return `place ${slot + 1} of ${this.others.length + 1}`;
        },
        announce(message) {
            const status = this._root.querySelector("[data-sortable-status]");
            if (status) status.textContent = message;
        },
        // False when the item cannot be picked up, and the caller stops.
        pickUp(item) {
            if (this._root.hasAttribute("data-sortable-disabled")) return false;
            const items = this.items();
            this.item = item;
            this.others = items.filter((other) => other !== item);
            this.start = this.slot = items.indexOf(item);
            const box = item.getBoundingClientRect();
            this.lowest = items[0].getBoundingClientRect().top - box.top;
            this.highest = items[items.length - 1].getBoundingClientRect().bottom - box.bottom;
            item.setAttribute("data-sortable-dragging", "");
            return true;
        },
        drag(event) {
            if (!this.item || event.pointerId !== this.pointerId) return;
            this.pointerY = event.clientY;
            this.track();
            if (this.scrollFrame === null) this.autoScroll();
        },
        // Puts the item and the landing place where the pointer now is,
        // counting what has scrolled by since the press.
        track() {
            this.slot = this.others.filter((other) => {
                const box = other.getBoundingClientRect();
                return box.top + box.height / 2 < this.pointerY;
            }).length;
            const scrolled = this.scroller.scrollTop - this.startScroll;
            this.follow(this.pointerY - this.startY + scrolled);
            this.showMarker();
        },
        // Scrolls a step each frame for as long as the pointer is near an edge.
        autoScroll() {
            const step = edgeScrollStep(this.scroller, this.pointerY);
            if (!step) {
                this.scrollFrame = null;
                return;
            }
            this.scrollFrame = requestAnimationFrame(() => {
                // "instant", or a page that scrolls smoothly would lag behind.
                this.scroller.scrollBy({ top: step, behavior: "instant" });
                this.track();
                this.autoScroll();
            });
        },
        // The item follows the pointer no further than the list reaches: past
        // its end it would give a scrolling root something new to scroll to.
        follow(distance) {
            const offset = Math.min(Math.max(distance, this.lowest), this.highest);
            this.item.style.setProperty("--sortable-offset", `${offset}px`);
        },
        showMarker() {
            const marker = this._root.querySelector("[data-sortable-marker]");
            if (!marker || !this.others.length) return;
            const edge =
                this.slot > 0
                    ? this.bottomOf(this.others[this.slot - 1])
                    : this.others[0].getBoundingClientRect().top;
            const top = edge - this._root.getBoundingClientRect().top + this._root.scrollTop;
            marker.style.setProperty("--sortable-marker-top", `${top - 1}px`);
            marker.hidden = false;
        },
        anchorFor(slot) {
            return slot > 0
                ? { anchor: this.keyOf(this.others[slot - 1]), position: "after" }
                : { anchor: this.keyOf(this.others[0]), position: "before" };
        },
        drop() {
            const { item, start, slot } = this;
            if (!item) return;
            const move = this.others.length ? this.anchorFor(slot) : null;
            this.announce(`${this.labelOf(item)} dropped, ${this.place(slot)}.`);
            this.release();
            if (slot === start || !move) return;
            const revert = this.moveInDom(item, slot);
            this._root.dispatchEvent(
                new CustomEvent("sortableMove", {
                    bubbles: true,
                    detail: { key: this.keyOf(item), ...move, revert },
                }),
            );
        },
        // Ends a drag without moving anything.
        release() {
            if (this.handle?.hasPointerCapture(this.pointerId)) {
                this.handle.releasePointerCapture(this.pointerId);
            }
            if (this.item) {
                this.item.removeAttribute("data-sortable-dragging");
                this.item.style.removeProperty("--sortable-offset");
            }
            const marker = this._root.querySelector("[data-sortable-marker]");
            if (marker) marker.hidden = true;
            this.item = null;
            this.others = [];
            this.handle = null;
            this.pointerId = null;
            this.byKeyboard = false;
            if (this.scrollFrame !== null) cancelAnimationFrame(this.scrollFrame);
            this.scrollFrame = null;
            this.scroller = null;
        },
        // Puts the item `slot` other items from the top, with its group, and
        // returns the function that puts it back. Moving an element blurs what
        // is in it, so each move focuses the handle again.
        moveInDom(item, slot) {
            const others = this.items().filter((other) => other !== item);
            const group = this.groupOf(item);
            const { parentNode } = item;
            const { nextSibling } = group[group.length - 1];
            const settle = () => {
                this.syncEnds();
                item
                    .querySelector(this._root.dataset.handleSelector)
                    ?.focus({ preventScroll: true });
            };
            if (slot < others.length) others[slot].before(...group);
            else this.groupOf(others[others.length - 1]).at(-1).after(...group);
            settle();
            return () => {
                group.forEach((element) => parentNode.insertBefore(element, nextSibling));
                settle();
            };
        },
        // An up or down button is off on the item with nowhere to go that way.
        // A list that saves nothing is never rendered again, so a move sets
        // this itself.
        syncEnds() {
            const items = this.items();
            items.forEach((item, index) => {
                item.querySelector('[data-direction="up"]')
                    ?.toggleAttribute("disabled", index === 0);
                item.querySelector('[data-direction="down"]')
                    ?.toggleAttribute("disabled", index === items.length - 1);
            });
        },
    }));

    // Saves the moves panelSortable reports inside a region, a table's
    // [data-table-region] or another list's [data-reorder-region], by posting
    // each to data-reorder-url. The region is the request's target. Its source
    // is the component's own element, or the region inside a <form>, whose
    // fields htmx would add to a POST from inside it: a table with bulk
    // actions sits in one. A panel's section is a region that refreshes itself
    // with hx-sync="this:replace", so a request with the section as source
    // would be aborted by a refresh and never lift the lock. The action's events
    // refresh the region, which also lifts the lock that holds off a second move
    // meanwhile; a refresh that ends without replacing the region has its lock
    // lifted here. A move that is not saved goes back, the region is fetched
    // again from data-reorder-refresh-url, and the region says so.
    Alpine.data("tableReorder", () => ({
        _root: null,
        _reorderRegion: null,
        _requestSource: null,
        _reorderHandlers: [],
        // Puts back the item of the move being saved.
        _reorderRevert: null,
        // True from a saved move until the next one.
        _reorderSaved: false,
        // The id of the row the move being saved took.
        _reorderRowId: null,
        init() {
            this._root = this.$el;
            this._reorderRegion = this.$el.closest(
                "[data-reorder-region], [data-table-region]",
            );
            this._requestSource = this._root.closest("form")
                ? this._reorderRegion
                : this._root;
            const on = (target, type, handler) =>
                trackListener(this._reorderHandlers, target, type, handler);
            on(this._root, "sortableMove", (event) => this.saveMove(event.detail));
            on(this._reorderRegion, "htmx:beforeSwap", (event) => {
                if (!this.isMove(event)) return;
                // The handlers on document would reload the page or open a
                // dialog for a refusal, and htmx would report it a second time.
                event.stopPropagation();
                event.detail.shouldSwap = false;
                event.detail.isError = false;
                if (event.detail.xhr.status !== 204) {
                    this.failMove();
                    return;
                }
                this._reorderSaved = true;
                rememberReturnHandle(this._reorderRegion.id, this._reorderRowId);
            });
            // The refresh a saved move asks for names a target and no source,
            // so htmx fires its events on the body, not on the region. A lost
            // connection, a timeout or an error status ends it with the region
            // still in place. The move is saved, so nothing is put back.
            on(document.body, "htmx:afterRequest", (event) => {
                const { requestConfig, target } = event.detail;
                const refreshed =
                    requestConfig?.verb === "get" && target?.contains(this._reorderRegion);
                if (this._reorderSaved && refreshed && this._reorderRegion.isConnected) {
                    this.setSaving(false);
                }
            });
            ["htmx:sendError", "htmx:timeout"].forEach((type) => {
                on(this._reorderRegion, type, (event) => {
                    if (this.isMove(event)) this.failMove();
                });
            });
        },
        destroy() {
            this._reorderHandlers.forEach(([target, type, handler, options]) => {
                // A refresh that replaced the region while a move was out leaves
                // its listeners on the old one, where the answer still arrives.
                if (target === this._reorderRegion && !target.isConnected) return;
                target.removeEventListener(type, handler, options);
            });
            this._reorderHandlers = [];
        },
        // The region now on the page, or null once the reader has left it.
        currentRegion() {
            return document.getElementById(this._reorderRegion.id);
        },
        isMove(event) {
            const config = event.detail.requestConfig;
            return config?.elt === this._requestSource && config.verb === "post";
        },
        saveMove({ key, anchor, position, revert }) {
            this._reorderRowId = key;
            const { reorderUrl, reorderRowParam, reorderAnchorParam } = this._root.dataset;
            const holder = this._reorderRegion.querySelector("[data-request-error]");
            if (holder) holder.hidden = true;
            this._reorderRevert = revert;
            this._reorderSaved = false;
            this.setSaving(true);
            htmx.ajax("POST", reorderUrl, {
                source: this._requestSource,
                target: this._reorderRegion,
                swap: "none",
                values: { [reorderRowParam]: key, [reorderAnchorParam]: anchor, position },
            }).then(
                () => {
                    // A refresh replaced the region while the move was out, and
                    // drew the order from before it. The action's events went
                    // to the element that refresh removed, so nothing else
                    // fetches the new order. A refused move has fetched it
                    // already, and a second fetch would remove its message.
                    const region = this.currentRegion();
                    if (this._reorderSaved && region && region !== this._reorderRegion) {
                        this.fetchRegion(region);
                    }
                },
                // The htmx:sendError and htmx:timeout listeners report a move
                // that gets no answer, so the rejection has nothing to add.
                () => {},
            );
        },
        fetchRegion(region) {
            const url = this._root.dataset.reorderRefreshUrl + window.location.search;
            return htmx.ajax("GET", url, {
                target: region,
                swap: "outerHTML",
                headers: EVENT_REFRESH_HEADERS,
            });
        },
        setSaving(saving) {
            // The engine roots are the elements that say what a handle is.
            this._root.querySelectorAll("[data-handle-selector]").forEach((engine) => {
                engine.toggleAttribute("data-sortable-disabled", saving);
            });
            if (saving) this._reorderRegion.setAttribute("aria-busy", "true");
            else this._reorderRegion.removeAttribute("aria-busy");
        },
        // The lock holds until the refresh ends, or a second move would lose
        // its region while it saves. The refresh destroys this component, and
        // without a connection leaves it in place.
        failMove() {
            this._reorderRevert();
            const region = this.currentRegion();
            if (!region) return;
            rememberReturnHandle(region.id, this._reorderRowId);
            const done = () => {
                this.setSaving(false);
                showReorderError(region.id);
            };
            this.fetchRegion(region).then(done, done);
        },
    }));

    // Polls a panel's region (Panel.poll_seconds). It sits on the panel's
    // <section>, which a region swap leaves in place, with the prompt slot and
    // the status line beside the card. visibilityPoller drives it, so it
    // pauses while the tab is hidden and polls once on return. Each poll sends
    // the page's query string, as an eventRefresh does, and the marker it last
    // saw: the region's own, or the prompt's while one is shown. An unchanged
    // marker gets a 204. A new one swaps the region in place, or fills the
    // prompt slot with a button when the region shows a later page or a
    // filter. An entry stream is always swapped in place, and says itself what
    // arrived. While a row or card is being moved, or audio or video plays in the
    // region, no poll is sent and no poll's answer is swapped in. The CSP build
    // passes no arguments, so every value travels in a data attribute. `$root`,
    // not `$el`: the prompt's click handler runs with `$el` on the button.
    Alpine.data("panelPoller", () => ({
        announcement: "",
        stopped: false,
        poller: null,
        init() {
            this._handlers = [];
            const on = (type, handler) =>
                trackListener(this._handlers, this.$root, type, handler);
            on("refresh", () => this.poll());
            // Playback or a move can start after a poll has gone out. Dropping
            // its answer leaves the region's marker as it was, so the next poll
            // asks again.
            on("htmx:beforeSwap", (event) => {
                if (this.isPoll(event) && (this.playing() || this.dragging())) {
                    event.detail.shouldSwap = false;
                }
            });
            this.poller = visibilityPoller(
                Number(this.$root.dataset.pollSeconds),
                this.$root,
            );
            this.guard = stopPollOnSessionEnd(this.$root, {
                isOwn: (event) => this.isPoll(event),
                requestedPath: () => this.requestedPath,
                onEnded: () => this.stop(),
            });
        },
        destroy() {
            this.guard.destroy();
            this._handlers.forEach(([target, type, handler]) =>
                target.removeEventListener(type, handler));
            this.poller.destroy();
        },
        region() {
            return document.getElementById(this.$root.dataset.pollRegion);
        },
        slot() {
            return document.getElementById(`${this.$root.dataset.pollRegion}-poll-prompt`);
        },
        // A tick is skipped while a modal dialog is open, a row or card of
        // this panel is being moved or a request made from it is still running.
        busy() {
            return (
                this.dragging() ||
                document.querySelector("dialog:modal") !== null ||
                this.$root.classList.contains("htmx-request") ||
                this.$root.querySelector(".htmx-request") !== null
            );
        },
        // Swapping the region would take the table from under the move.
        dragging() {
            return this.$root.querySelector("[data-sortable-dragging]") !== null;
        },
        // Media that is playing in the region would stop if the region were replaced.
        playing() {
            const region = this.region();
            return region !== null && Array.from(region.querySelectorAll("audio, video"))
                .some((media) => !media.paused && !media.ended);
        },
        marker() {
            const prompt = this.slot().querySelector("[data-poll-marker]");
            return (prompt || this.region()).dataset.pollMarker || "";
        },
        poll() {
            if (this.stopped || this.busy() || this.playing() || !this.region()) return;
            const region = this.region();
            const prompt = this.slot().firstElementChild;
            const keys = openRowKeys(region);
            this.requestedPath = this.$root.dataset.pollUrl;
            htmx
                .ajax("GET", this.$root.dataset.pollUrl + window.location.search, {
                    source: this.$root,
                    target: `#${this.$root.dataset.pollRegion}`,
                    swap: "outerHTML",
                    headers: { "X-Panel-Poll-Marker": this.marker() },
                })
                .then(() => this.afterPoll(region, prompt, keys));
        },
        // A 204 changes nothing, and is not announced. The region is a new
        // element after an in-place swap, which also drops a prompt that is
        // now stale; a new prompt is a new button in its slot.
        afterPoll(region, prompt, keys) {
            // Back or a link can take the panel off the page while its poll is
            // out. The region and slot are then gone, or a newer copy's.
            if (!this.$root.isConnected) return;
            if (region.hasAttribute("data-entry-stream")) return;
            const swapped = this.region() !== region;
            if (swapped) {
                reopenRows(this.region(), keys);
                this.slot().replaceChildren();
            }
            if (swapped || this.slot().firstElementChild !== prompt) this.announce();
        },
        // Cleared first, so the same words are announced again for a second
        // batch of new items.
        announce() {
            this.announcement = "";
            setTimeout(() => {
                this.announcement = this.$root.dataset.pollLabel;
            }, 50);
        },
        isPoll(event) {
            return (
                event.detail.requestConfig.elt === this.$root &&
                "X-Panel-Poll-Marker" in event.detail.requestConfig.headers
            );
        },
        stop() {
            this.stopped = true;
            this.poller.destroy();
        },
        // The prompt loads the first page with the filters kept.
        // The button is the request's source, so it is a navigation the reader
        // started. The <section> as source would also mark it as an event
        // refresh on a panel with refresh events, which keeps the current page.
        loadFirstPage(event) {
            const region = this.region();
            const params = new URLSearchParams(window.location.search);
            params.delete(this.$root.dataset.pollPageParam);
            const query = params.toString();
            htmx
                .ajax("GET", this.$root.dataset.pollUrl + (query ? `?${query}` : ""), {
                    event,
                    source: event.currentTarget,
                    target: `#${this.$root.dataset.pollRegion}`,
                    swap: "outerHTML",
                })
                .then(
                    () => {
                        // A dropped repeat click resolves too, with nothing loaded.
                        if (this.region() !== region) this.slot().replaceChildren();
                    },
                    // The navigation's own error message says the load failed,
                    // and the prompt stays to be clicked again.
                    () => {},
                );
        },
    }));

    // A form whose submit button is disabled for its request loses keyboard
    // focus to <body>, and the event the request fires may replace the
    // panel the form sits in. After the request, focus moves to the element
    // whose id data-refocus-id names, found in the document as it is then. A
    // group of controls is named by its data-field-group, and is looked up
    // first: the element with that id is the widget's own wrapper, which
    // cannot take focus.
    // The CSP build of Alpine runs no inline expression, so the handler is a
    // method: x-on:htmx:after-request="refocus".
    Alpine.data("refocusAfterRequest", () => ({
        refocus() {
            const id = this.$el.dataset.refocusId;
            setTimeout(() => {
                const group = document.querySelector(`[data-field-group="${CSS.escape(id)}"]`);
                (group ? groupFocusTarget(group) : document.getElementById(id))?.focus();
            });
        },
    }));

    // Saves a FormPanel's form as the user edits it. It sits on the panel's
    // <section>, which holds both the form and the footer status line, so a
    // swap of the form leaves this component and its state in place. The form
    // posts when this component triggers its liveSave event; no template
    // writes a trigger or a debounce of its own. Every listener is on the
    // section, so it survives the form being replaced.
    Alpine.data("liveForm", () => ({
        statusText: "",
        announcement: "",
        // idle | saving | saved | invalid | failed
        state: "idle",
        // A 422 that was swapped in and has not settled yet.
        invalidSwapped: false,
        debounce: null,
        savingTimer: null,
        inFlight: false,
        queued: false,
        composing: false,
        // The first "Saved" is announced; routine ones after it are not.
        announceNextSaved: true,
        // The last of saved, invalid and failed that the status reached: a
        // "Saved" is announced only as the recovery from the other two.
        lastSettled: "",
        unloadGuard: null,
        navigationGuard: null,

        init() {
            this._handlers = [];
            const on = (type, handler) =>
                trackListener(this._handlers, this.$el, type, handler);
            on("input", (event) => this.onInput(event));
            on("change", () => this.saveNow());
            on("keydown", (event) => this.onKeydown(event));
            on("compositionstart", () => this.onCompositionStart());
            on("compositionend", () => this.onCompositionEnd());
            on("htmx:beforeRequest", (event) => this.onBeforeRequest(event));
            on("htmx:beforeSwap", (event) => this.onBeforeSwap(event));
            on("htmx:afterRequest", (event) => this.onAfterRequest(event));
            on("htmx:afterSettle", () => this.onAfterSettle());
        },
        destroy() {
            this._handlers.forEach(([target, type, handler, options]) =>
                target.removeEventListener(type, handler, options));
            clearTimeout(this.debounce);
            clearTimeout(this.savingTimer);
            this.removeGuards();
        },

        form() {
            return this.$el.querySelector("form[data-live-form]");
        },
        // After a swap htmx still reports the old, detached form as the
        // requester, so match on the attribute, not on the element.
        ownsRequest(event) {
            const elt = event.detail.elt;
            return elt instanceof HTMLFormElement && elt.hasAttribute("data-live-form");
        },
        // 2xx only, and only when htmx did not follow a redirect elsewhere (a
        // login page answering 200 is not a save). Never read
        // detail.successful: the document-level 422 handler clears isError, so
        // htmx reports a 422 as successful.
        isSaved(detail) {
            const xhr = detail.xhr;
            return xhr.status >= 200 && xhr.status < 300 &&
                new URL(xhr.responseURL).pathname ===
                    new URL(detail.requestConfig.path, location.href).pathname;
        },
        isTextLike(el) {
            if (el instanceof HTMLTextAreaElement) return true;
            return el instanceof HTMLInputElement && LIVE_TEXT_INPUT_TYPES.has(el.type);
        },

        onInput(event) {
            if (!this.isTextLike(event.target) || event.isComposing || this.composing) return;
            this.schedule();
        },
        onKeydown(event) {
            // Only an <input> submits a form natively on Enter; a textarea
            // keeps its newline and the footer's buttons keep their own Enter.
            if (
                event.key !== "Enter" || event.isComposing ||
                !(event.target instanceof HTMLInputElement) ||
                !event.target.form?.hasAttribute("data-live-form")
            ) return;
            event.preventDefault();
            this.saveNow();
        },
        // The 500 ms starts at compositionend: a half-composed character is
        // not a value worth saving.
        onCompositionStart() {
            this.composing = true;
            clearTimeout(this.debounce);
            this.debounce = null;
        },
        onCompositionEnd() {
            this.composing = false;
            this.schedule();
        },

        schedule() {
            clearTimeout(this.debounce);
            // An edit that has not been sent makes "Saved" untrue.
            if (this.state === "saved") this.show("idle");
            this.debounce = setTimeout(() => this.saveNow(), LIVE_SAVE_DELAY_MS);
            this.syncGuards();
        },
        saveNow() {
            clearTimeout(this.debounce);
            this.debounce = null;
            const form = this.form();
            if (!form) return;
            if (this.inFlight) {
                this.queued = true;
                this.show("saving");
            }
            htmx.trigger(form, "liveSave");
            this.syncGuards();
        },
        retry() {
            this.saveNow();
        },
        isFailed() {
            return this.state === "failed";
        },
        onBeforeRequest(event) {
            if (!this.ownsRequest(event)) return;
            this.inFlight = true;
            this.queued = false;
            clearTimeout(this.savingTimer);
            this.savingTimer = setTimeout(
                () => this.show("saving"), SLOW_REQUEST_DELAY_MS);
        },
        // What the form holds now differs from what the request carried.
        sentIsOutdated(event) {
            const sent = new URLSearchParams(event.detail.requestConfig.formData);
            const now = new URLSearchParams(new FormData(this.form()));
            return sent.toString() !== now.toString();
        },
        onBeforeSwap(event) {
            if (this.ownsRequest(event) && event.detail.xhr.status === 422) {
                // An answer about a value the user has already changed would
                // overwrite that edit with an error about the old one.
                if (this.queued || this.debounce !== null || this.sentIsOutdated(event)) {
                    event.detail.requestConfig.liveStale = true;
                    // The document-level handler would otherwise show the
                    // generic request error for a save that was superseded.
                    event.detail.requestConfig.panelErrorShown = true;
                    if (this.debounce !== null) this.saveNow();
                } else {
                    // The swap detaches the form that made the request, so
                    // htmx fires afterRequest on an element this component
                    // no longer hears; the request ends here instead.
                    this.invalidSwapped = true;
                    this.inFlight = false;
                    clearTimeout(this.savingTimer);
                }
                return;
            }
            // A successful save leaves the form alone, whatever the body:
            // swapping it would reset the caret and drop text typed after the
            // request left.
            if (this.ownsRequest(event) && this.isSaved(event.detail)) {
                event.detail.shouldSwap = false;
            }
        },
        onAfterRequest(event) {
            if (!this.ownsRequest(event)) return;
            this.inFlight = false;
            clearTimeout(this.savingTimer);
            if (this.isSaved(event.detail)) {
                this.clearFieldErrors();
                this.settle("saved");
            } else if (event.detail.xhr.status !== 422) {
                // htmx fires afterRequest for a network error and a timeout too.
                this.show("failed");
            }
            this.syncGuards();
        },
        // A saved form is never swapped in, so the errors of an earlier 422
        // would stay on screen beside "Saved". The server accepted every
        // field, so none is still in error.
        clearFieldErrors() {
            this.form()?.querySelectorAll('[aria-invalid="true"]').forEach(clearFieldError);
        },
        // The swapped-in form is a new element, so it only takes focus when
        // nothing in the form has it: htmx keeps focus on the control that had it.
        onAfterSettle() {
            if (!this.invalidSwapped) return;
            this.invalidSwapped = false;
            this.show("invalid");
            const form = this.form();
            if (form && !form.contains(document.activeElement)) {
                focusFirstInvalid(form);
            }
        },
        pending() {
            return this.debounce !== null || this.inFlight || this.queued;
        },
        // "Saved" only once nothing is waiting, so it never claims an edit
        // that has not reached the server.
        settle(next) {
            if (next === "saved" && this.pending()) return;
            this.show(next);
        },
        show(next) {
            const previous = this.state;
            this.state = next;
            if (next === "idle") {
                this.statusText = "";
            } else if (next === "saving") {
                this.statusText = LIVE_SAVING_TEXT;
            } else if (next === "saved") {
                this.statusText = LIVE_SAVED_TEXT;
                if (this.announceNextSaved || this.lastSettled === "invalid" ||
                    this.lastSettled === "failed") {
                    this.announce(LIVE_SAVED_TEXT);
                }
                this.announceNextSaved = false;
            } else if (next === "invalid" || next === "failed") {
                this.statusText = next === "invalid" ? LIVE_INVALID_TEXT : LIVE_FAILED_TEXT;
                if (previous !== next) this.announce(this.statusText);
            }
            if (next === "saved" || next === "invalid" || next === "failed") {
                this.lastSettled = next;
            }
            this.syncGuards();
        },
        // Setting the text a screen reader already holds announces nothing, so
        // the same words are cleared first and set on the next tick.
        announce(text) {
            if (this.announcement === text) {
                this.announcement = "";
                this.$nextTick(() => { this.announcement = text; });
            } else {
                this.announcement = text;
            }
        },

        // Leaving with an edit that has not reached the server loses it, so
        // the browser is asked while one is pending, and an htmx navigation
        // is asked about while the last save has failed.
        syncGuards() {
            const failed = this.state === "failed";
            if ((this.pending() || failed) && !this.unloadGuard) {
                this.unloadGuard = (event) => {
                    event.preventDefault();
                    event.returnValue = "";
                };
                window.addEventListener("beforeunload", this.unloadGuard);
            } else if (!this.pending() && !failed && this.unloadGuard) {
                window.removeEventListener("beforeunload", this.unloadGuard);
                this.unloadGuard = null;
            }
            if (failed && !this.navigationGuard) {
                // On document, not on the section: a tab or a sidebar link
                // sits outside this component, and its request must be seen.
                this.navigationGuard = (event) => this.onNavigationRequest(event);
                document.addEventListener("htmx:beforeRequest", this.navigationGuard);
            } else if (!failed && this.navigationGuard) {
                document.removeEventListener("htmx:beforeRequest", this.navigationGuard);
                this.navigationGuard = null;
            }
        },
        removeGuards() {
            if (this.unloadGuard) window.removeEventListener("beforeunload", this.unloadGuard);
            if (this.navigationGuard) {
                document.removeEventListener("htmx:beforeRequest", this.navigationGuard);
            }
            this.unloadGuard = null;
            this.navigationGuard = null;
        },
        onNavigationRequest(event) {
            const form = this.form();
            const { target, elt } = event.detail;
            if (!form || !target || !target.contains(form) || form.contains(elt)) return;
            if (!window.confirm(LIVE_LEAVE_TEXT)) event.preventDefault();
        },
    }));

    // Tab strip (panel_framework/panels/_tab_nav.html). The strip scrolls
    // sideways on a narrow screen and opens at its left end, so a page that
    // loads on one of the last tabs would hide the tab it is on. An edge with
    // tabs past it fades, so a reader can tell there are more tabs to swipe to.
    Alpine.data("tabStrip", () => ({
        _resizeObserver: null,
        init() {
            this.$nextTick(() => {
                showActiveTab(this.$el);
                this.updateOverflow();
            });
            this._resizeObserver = new ResizeObserver(() => this.updateOverflow());
            this._resizeObserver.observe(this.$el);
        },
        destroy() {
            this._resizeObserver?.disconnect();
        },
        // A keyboard-focused tab can sit under the edge fade with only a
        // sliver showing, which the browser counts as visible and so does
        // not scroll to. A pointer press focuses the tab too, and scrolling
        // then would move it from under the pointer and lose the click.
        showFocusedTab(event) {
            if (!event.target.matches(":focus-visible")) return;
            showTab(this.$el, event.target.closest("a"));
        },
        // A tapped tab's spinner is at its end, so it must clear the fade.
        showClickedTab(event) {
            showTab(this.$el, event.target.closest("a"));
        },
        // One pixel of slack: scroll positions are fractional on zoomed or
        // high-density screens.
        updateOverflow() {
            const strip = this.$el;
            const scrolled = Math.abs(strip.scrollLeft);
            strip.toggleAttribute("data-overflow-start", scrolled > 1);
            strip.toggleAttribute(
                "data-overflow-end",
                scrolled + strip.clientWidth < strip.scrollWidth - 1,
            );
        },
    }));

    // Row detail toggle (cotton/data-table.html). x-data sits on the <table>
    // and on the card list below md; each toggle button names its detail (a
    // <tr> in the table, a <div> in a card) through aria-controls, so rows
    // open independently and the server renders every row closed. The detail
    // is switched through `hidden`, which cannot animate, so there is no
    // x-transition: only the chevron moves, through CSS keyed on aria-expanded.
    // Focus stays on the button. An htmx swap of the region replaces the
    // <table>, so a fresh instance starts with every row closed; a poll and an
    // eventRefresh then reopen the rows that were open.
    Alpine.data("rowDetail", () => ({
        toggle(event) {
            const button = event.currentTarget;
            const detail = document.getElementById(button.getAttribute("aria-controls"));
            if (!detail) return;
            const opening = detail.hidden;
            detail.hidden = !opening;
            button.setAttribute("aria-expanded", String(opening));
        },
    }));

    // Whether Back or Forward is starting the page. htmx fires this event in the
    // same task as its swap, before Alpine starts the new components, and the
    // timeout runs once it has.
    let restoringHistory = false;
    document.addEventListener("htmx:historyRestore", () => {
        restoringHistory = true;
        setTimeout(() => { restoringHistory = false; });
    });

    // Where this tab keeps the entry whose link to a target entry was followed,
    // for each address one was followed from.
    function leftEntryKey() {
        return `panel-entry-stream-left:${window.location.pathname}${window.location.search}`;
    }

    // An entry stream (panels/_entry_stream_base.html). The element wraps the
    // region and outlives its swaps, so it keeps which entries are open, puts
    // the reader back after a swap and says when something new arrived.
    //
    // The box is a reversed column, so it measures its scroll position from
    // its end: 0 is the end, and scrolling up is negative.
    Alpine.data("entryStream", () => ({
        // Whether something arrived below what the reader is looking at.
        hasNew: false,
        init() {
            // The ids of the open entries.
            this._open = new Set();
            // The ids of the entries whose disclosure is open.
            this._disclosed = new Set();
            // What the reader had on screen, from a swap's start to its end.
            this._before = null;
            // The listener that sends a dropped refresh again.
            this._resend = null;
            // The elements of each failure toast showing, by its template.
            this._toasts = new Map();
            this._handlers = [];
            const on = (type, handler) =>
                trackListener(this._handlers, this.$root, type, handler);
            on("htmx:beforeSwap", (event) => this.onBeforeSwap(event));
            on("htmx:afterSwap", () => this.onAfterSwap());
            on("htmx:beforeRequest", (event) => {
                const failed = this.failureTemplate(event);
                if (failed) this.removeOlderToast(failed);
            });
            for (const type of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
                on(type, (event) => {
                    const failed = this.failureTemplate(event);
                    if (failed) this.showOlderToast(failed);
                });
            }
            trackListener(this._handlers, window, "resize", () => this.onResize());
            // The toolbar above the box has its own components to start before
            // the box's top is where it will stay.
            const restoring = restoringHistory;
            this.$nextTick(() => {
                this.fit();
                this.showStart({ restoring });
            });
            this.showEndAfterReload();
        },
        destroy() {
            this._handlers.forEach(([target, type, handler]) =>
                target.removeEventListener(type, handler));
            this.stopResending();
            for (const template of this._toasts.keys()) this.removeOlderToast(template);
        },
        showOlderToast(selector) {
            this.removeOlderToast(selector);
            this._toasts.set(selector, showTemplateToast(this.$root.querySelector(selector)));
        },
        removeOlderToast(selector) {
            this._toasts.get(selector)?.forEach((card) => removeToast(card));
            this._toasts.delete(selector);
        },
        isEmbedded() {
            return this.$root.hasAttribute("data-entry-stream-embedded");
        },
        // The box may be as tall as the window leaves below what sits above it,
        // less the count under it. The stylesheet holds the minimum.
        fit() {
            if (this.isEmbedded()) return;
            const region = this.$root.querySelector("[data-entry-stream]");
            const box = region?.querySelector("[data-entry-stream-box]");
            if (!box) return;
            const bounds = box.getBoundingClientRect();
            const above = bounds.top + window.scrollY;
            const below = region.getBoundingClientRect().bottom - bounds.bottom;
            this.$root.style.setProperty(
                "--entry-stream-height",
                `${window.innerHeight - above - below}px`,
            );
        },
        // The box at its end, and the page scrolled only as far as it takes to
        // bring the box's foot on screen.
        showEnd() {
            if (this.isEmbedded()) return;
            const box = this.$root.querySelector("[data-entry-stream-box]");
            if (!box) return;
            box.scrollTop = 0;
            const below = box.getBoundingClientRect().bottom - window.innerHeight;
            if (below > 0) window.scrollBy({ top: Math.ceil(below), behavior: "instant" });
        },
        // Back or Forward to an address a link to a target entry was followed
        // from shows the entry that held the link. Otherwise a stream opens at
        // the entry its address names, else at its end.
        showStart({ restoring = false } = {}) {
            const left = restoring ? this.leftEntry() : null;
            const target = this.$root.querySelector("[data-entry-target]");
            if (left) {
                // The entry may no longer offer the link.
                const link = left.querySelector("[data-entry-target-link]");
                this.showTarget(left, link || left);
            } else if (target) this.showTarget(target);
            else this.showEnd();
        },
        // Called before the answer to the link is swapped in, while the address
        // is still the one it was followed from.
        rememberLeftEntry(link) {
            try {
                sessionStorage.setItem(leftEntryKey(), link.closest("[data-entry]").id);
            } catch {
                // Storage can be full or refused. The link still works, and
                // Back opens the stream as a page load does.
            }
        },
        // The entry remembered for this address, when it is on the page.
        leftEntry() {
            let id;
            try {
                id = sessionStorage.getItem(leftEntryKey());
            } catch {
                return null;
            }
            const entries = Array.from(this.$root.querySelectorAll("[data-entry]"));
            return entries.find((entry) => entry.id === id) || null;
        },
        // The entry in the middle of the box, or its top at the box's top when
        // it is taller, clear of the edges either way, and focused. The box
        // itself stops the scroll at its first and last entry. The focus goes to
        // `focused`, the entry itself or something in it. In an entry too tall
        // for the box, the box scrolls on as far as it takes to show all of
        // that something.
        showTarget(entry, focused = entry) {
            if (this.isEmbedded()) return;
            const box = entry.closest("[data-entry-stream-box]");
            const bounds = entry.getBoundingClientRect();
            const offset = Math.max((box.clientHeight - bounds.height) / 2, 8);
            box.scrollTop += bounds.top - box.getBoundingClientRect().top - offset;
            if (focused !== entry) {
                const hidden = focused.getBoundingClientRect().bottom + 8
                    - box.getBoundingClientRect().bottom;
                if (hidden > 0) box.scrollTop += Math.ceil(hidden);
            }
            const below = box.getBoundingClientRect().bottom - window.innerHeight;
            if (below > 0) window.scrollBy({ top: Math.ceil(below), behavior: "instant" });
            focused.focus({ preventScroll: true });
        },
        // A reload puts the old scroll position back while the page finishes
        // loading, over what showStart() did. Do it again after that,
        // unless the reader has started to move around by then.
        showEndAfterReload() {
            if (document.readyState === "complete") return;
            if (performance.getEntriesByType("navigation")[0]?.type !== "reload") return;
            let touched = false;
            for (const type of ["wheel", "touchstart", "pointerdown", "keydown"]) {
                trackListener(this._handlers, window, type, () => { touched = true; },
                    { passive: true });
            }
            trackListener(this._handlers, window, "load", () => {
                setTimeout(() => {
                    if (!touched) this.showStart();
                });
            });
        },
        onResize() {
            if (this.isEmbedded()) return;
            const region = this.$root.querySelector("[data-entry-stream]");
            const box = region?.querySelector("[data-entry-stream-box]");
            if (!box) return;
            const place = this.readPlace(region);
            this.fit();
            if (place.atEnd) box.scrollTop = 0;
            else this.restorePlace(box, place);
        },
        // The template of the toast that says the link sending a request
        // failed, "" for any other sender.
        failureTemplate(event) {
            if (event.target.hasAttribute("data-entry-stream-older")) {
                return "template[data-entry-stream-older-failed]";
            }
            if (event.target.hasAttribute("data-entry-target-link")) {
                return "template[data-entry-stream-target-failed]";
            }
            return "";
        },
        // Two pixels of slack: scroll positions are fractional on zoomed or
        // high-density screens.
        isAtEnd(box) {
            return Math.abs(box.scrollTop) <= 2;
        },
        onScroll(event) {
            if (this.isAtEnd(event.target)) this.hasNew = false;
        },
        // Focus moves to the box, since the button that had it goes away.
        goToEnd() {
            const box = this.$root.querySelector("[data-entry-stream-box]");
            box.scrollTop = 0;
            this.hasNew = false;
            box.focus({ preventScroll: true });
        },
        // "Show more" (partials/entry_toggle.html).
        toggleEntry(event) {
            const button = event.currentTarget;
            const entry = button.closest("[data-entry]");
            const opening = button.getAttribute("aria-expanded") !== "true";
            this.resizeInPlace(entry, opening, () => this.setOpen(entry, opening));
            if (opening) this._open.add(entry.id);
            else this._open.delete(entry.id);
        },
        // An entry's disclosure (cotton/panel-entry-disclosure.html). The
        // browser would open it after this handler, too late to scroll the box
        // in the same task, so it is opened here instead.
        toggleDisclosure(event) {
            event.preventDefault();
            const details = event.currentTarget.parentElement;
            const entry = details.closest("[data-entry]");
            const opening = !details.open;
            this.resizeInPlace(entry, opening, () => { details.open = opening; });
            if (opening) this._disclosed.add(entry.id);
            else this._disclosed.delete(entry.id);
        },
        // Runs `resize`, which opens or closes part of `entry`, then scrolls the
        // box by as far as the entry's top moved, or the entry would jump up as
        // it grows. A tall entry closed from its foot starts above the box, and
        // short it would be out of sight there, so its top comes down to the
        // box's.
        resizeInPlace(entry, opening, resize) {
            const box = entry.closest("[data-entry-stream-box]");
            const top = entry.getBoundingClientRect().top;
            resize();
            const kept = opening ? top : Math.max(top, box.getBoundingClientRect().top);
            box.scrollTop += entry.getBoundingClientRect().top - kept;
        },
        // Switches an entry between its short and full parts.
        setOpen(entry, opening) {
            const button = entry.querySelector("[data-entry-toggle]");
            if (!button) return;
            for (const part of entry.querySelectorAll("[data-entry-full]")) {
                part.hidden = !opening;
            }
            for (const part of entry.querySelectorAll("[data-entry-short]")) {
                part.hidden = opening;
            }
            button.setAttribute("aria-expanded", String(opening));
            const words = button.querySelector("[data-entry-toggle-label]");
            words.textContent = opening
                ? words.dataset.expandedText
                : words.dataset.collapsedText;
        },
        onBeforeSwap(event) {
            const region = event.detail.target;
            if (!region.hasAttribute("data-entry-stream")) return;
            this._before = null;
            if (!event.detail.shouldSwap) return;
            const source = event.detail.requestConfig.elt;
            if (source.hasAttribute("data-entry-target-link")) this.rememberLeftEntry(source);
            const kind = this.swapKind(event.detail.requestConfig);
            // htmx drops the answer to a request whose element was replaced, so
            // a poll or refresh that lands while "Load older" or a filter is on
            // its way would lose that click with no error. A swap also replaces
            // the search form and the debounce waiting on it, so a search that
            // is about to go out counts as on its way.
            const pending =
                region.querySelector(".htmx-request") || unsentSearchForm(region);
            if ((kind === "poll" || kind === "refresh") && pending) {
                event.detail.shouldSwap = false;
                // The next poll asks again by itself. A refresh would not.
                if (kind === "refresh") {
                    this.resendAfter(pending, event.detail.requestConfig.elt);
                }
                return;
            }
            this._before = {
                kind,
                region,
                ids: Array.from(region.querySelectorAll("[data-entry]"), (entry) => entry.id),
                place: this.readPlace(region),
                focus: this.readFocus(region),
                search: event.detail.requestConfig.elt.matches("form[id$='-search']"),
                filter:
                    kind === "filter"
                        ? this.filterOf(region, event.detail.requestConfig.elt)
                        : "",
            };
        },
        // A polled section that also refreshes on events carries both marks,
        // so a poll is told apart first.
        swapKind(config) {
            if ("X-Panel-Poll-Marker" in config.headers) return "poll";
            if (config.elt.hasAttribute("data-panel-event-refresh")) return "refresh";
            if (config.elt.hasAttribute("data-entry-stream-older")) return "older";
            return "filter";
        },
        resendAfter(running, section) {
            this.stopResending();
            this._resend = (event) => {
                const ended = event.detail?.requestConfig?.elt || event.target;
                if (ended !== running) return;
                this.stopResending();
                htmx.ajax("GET", section.getAttribute("hx-get"), {
                    source: section,
                    target: section.getAttribute("hx-target"),
                    swap: "outerHTML",
                });
            };
            this.$root.addEventListener("htmx:afterRequest", this._resend);
            this.$root.addEventListener("panel-navigation-dropped", this._resend);
        },
        stopResending() {
            if (this._resend) {
                this.$root.removeEventListener("htmx:afterRequest", this._resend);
                this.$root.removeEventListener("panel-navigation-dropped", this._resend);
            }
            this._resend = null;
        },
        // htmx fires afterSwap once for each element it swaps in, so only the
        // first one finds something to restore. This runs in the same task as
        // the swap, so nothing flickers.
        onAfterSwap() {
            const before = this._before;
            this._before = null;
            if (!before) return;
            const region = document.getElementById(before.region.id);
            if (!region || region === before.region) return;
            for (const id of this._open) {
                const entry = document.getElementById(id);
                if (entry) this.setOpen(entry, true);
            }
            for (const id of this._disclosed) {
                const details = document
                    .getElementById(id)
                    ?.querySelector("[data-entry-disclosure]");
                if (details) details.open = true;
            }
            // Read against every id that was there, not only the newest one, so
            // a deleted newest entry does not count as an arrival.
            const newest = Array.from(region.querySelectorAll("[data-entry]")).at(-1);
            const arrived = newest !== undefined && !before.ids.includes(newest.id);
            // A refresh follows something the reader did, so its new entry is
            // what they want to see.
            const toEnd = before.place.atEnd || (before.kind === "refresh" && arrived);
            // What sits above the box can have changed height: the panel's
            // header and the filter chips.
            this.fit();
            const box = region.querySelector("[data-entry-stream-box]");
            // A filter change and a link to a target entry start a new view.
            if (before.kind === "filter") this.showStart();
            else if (box) {
                if (toEnd) box.scrollTop = 0;
                else this.restorePlace(box, before.place);
            }
            if (before.kind === "filter" || toEnd) this.hasNew = false;
            else if (arrived) this.hasNew = true;
            if (arrived && before.kind === "poll") {
                this.announce(this.$root.dataset.newLabel);
            }
            // The new region's button is cloaked until Alpine reaches it, and
            // a cloaked button cannot take the focus back.
            if (this.hasNew) {
                region.querySelector("[data-entry-stream-new]")?.removeAttribute("x-cloak");
            }
            if (before.kind === "older") this.showOlder(region, before.ids);
            else if (before.kind === "filter") {
                // The search field is kept through the swap and keeps its focus.
                // A target entry has the focus already.
                if (!before.search && !region.querySelector("[data-entry-target]")) {
                    this.focusAfterFilter(region, before.filter);
                }
            } else if (before.focus) this.restoreFocus(region, before.focus);
        },
        // The key of the filter whose own disclosure holds `control`, "" for a
        // control that belongs to no one filter.
        filterOf(region, control) {
            const summary = control.closest("details")?.querySelector("summary");
            if (!summary) return "";
            const text = this.plainText(summary);
            const filter = Array.from(
                region.querySelectorAll("[data-entry-stream-filter]"),
            ).find((template) => template.dataset.text === text);
            return filter ? filter.dataset.entryStreamFilter : "";
        },
        plainText(element) {
            return element.textContent.replace(/\s+/g, " ").trim();
        },
        // Focus goes to the button of the filter just used, which on a phone is
        // the one that opens the filter sheet. A filter that has gone back
        // inside a closed disclosure, as under "Add filter", is reached from
        // that disclosure's button. Its own summary still reports client rects
        // there but cannot take the focus.
        focusAfterFilter(region, key) {
            const shown = (element) => element.getClientRects().length > 0;
            const onScreen = (summary) =>
                summary
                    .closest("details:not([open]) > :not(summary)")
                    ?.parentElement.querySelector(":scope > summary") ?? summary;
            const filter = Array.from(
                region.querySelectorAll("[data-entry-stream-filter]"),
            ).find((template) => template.dataset.entryStreamFilter === key);
            let target =
                Array.from(region.querySelectorAll(".table-sheet-trigger")).find(shown) ||
                (filter &&
                    Array.from(region.querySelectorAll("summary"))
                        .filter((summary) => this.plainText(summary) === filter.dataset.text)
                        .map(onScreen)
                        .find(shown)) ||
                region.querySelector("[data-entry-stream-box]");
            if (!target) {
                region.setAttribute("tabindex", "-1");
                target = region;
            }
            target.focus({ preventScroll: true });
        },
        // Whether the box is at its end, and where each entry from the first
        // one in view down sits in it.
        readPlace(region) {
            const box = region.querySelector("[data-entry-stream-box]");
            if (!box) return { atEnd: true, entries: [] };
            const top = box.getBoundingClientRect().top;
            const entries = Array.from(box.querySelectorAll("[data-entry]"))
                .map((entry) => ({ id: entry.id, box: entry.getBoundingClientRect() }))
                .filter((entry) => entry.box.bottom > top)
                .map((entry) => ({ id: entry.id, offset: entry.box.top - top }));
            return { atEnd: this.isAtEnd(box), entries };
        },
        restorePlace(box, place) {
            for (const { id, offset } of place.entries) {
                const entry = document.getElementById(id);
                if (!entry) continue;
                box.scrollTop +=
                    entry.getBoundingClientRect().top - box.getBoundingClientRect().top - offset;
                return;
            }
        },
        // The focused control, named by its entry, its id and what stays the
        // same about it across a swap. Null when focus is outside the region.
        readFocus(region) {
            const active = document.activeElement;
            if (!active || !region.contains(active)) return null;
            const entry = active.closest("[data-entry]");
            return {
                entryId: entry ? entry.id : "",
                id: active.id,
                signature: this.signature(active),
            };
        },
        signature(element) {
            const text = element.getAttribute("aria-label") || element.textContent;
            return JSON.stringify([
                element.tagName,
                element.getAttribute("href"),
                text.replace(/\s+/g, " ").trim(),
            ]);
        },
        restoreFocus(region, focus) {
            const scope = focus.entryId ? document.getElementById(focus.entryId) : region;
            const controls = scope
                ? [
                      scope,
                      ...scope.querySelectorAll(
                          "a, button, input, select, textarea, summary, audio, video, [tabindex]",
                      ),
                  ]
                : [];
            const box = region.querySelector("[data-entry-stream-box]");
            // The id comes first: it stays when a control is renamed.
            const target =
                (focus.id && controls.find((control) => control.id === focus.id)) ||
                controls.find((control) => this.signature(control) === focus.signature) ||
                box;
            // Alpine has not reached the new region yet, and a cloaked control,
            // such as an action menu's button, cannot take the focus.
            target?.closest("[x-cloak]")?.removeAttribute("x-cloak");
            target?.focus({ preventScroll: true });
            // A control that came back disabled or hidden refuses the focus.
            if (document.activeElement !== target) box?.focus({ preventScroll: true });
        },
        // Focus goes to the entry that was the oldest one, and the status line
        // says how many now come before it.
        showOlder(region, ids) {
            const entries = Array.from(region.querySelectorAll("[data-entry]"));
            const added = entries.findIndex((entry) => ids.includes(entry.id));
            if (added < 0) return;
            entries[added].focus({ preventScroll: true });
            if (added === 0) return;
            const { noun, nounSingular } = this.$root.dataset;
            this.announce(`${added} older ${added === 1 ? nounSingular : noun} loaded`);
        },
        // Cleared first, so the same words are announced again.
        announce(message) {
            const status = this.$root.querySelector("[data-entry-stream-status]");
            status.textContent = "";
            setTimeout(() => {
                status.textContent = message;
            }, 50);
        },
    }));

    // The groups a reader toggled, by table region id and then row id, kept
    // until the page is left, so a refresh of the region does not close what
    // they opened. Only toggled rows are kept: the rest follow the table's own
    // starting state.
    const childRowsMemory = {};

    // Leaving the page for another through htmx drops it, so a page reached
    // again starts in the table's own state, as a fresh load does.
    document.addEventListener("htmx:beforeHistorySave", () => {
        for (const regionId of Object.keys(childRowsMemory)) delete childRowsMemory[regionId];
    });

    // The keys of the groups open in each table that fetches rows on opening,
    // by table region id, longest open first. It outlives a swap of the region:
    // a group left open under a closed one has no row in the new markup.
    const openGroupsMemory = {};
    // Keeps the header naming them under 4 KB: a key is 16 characters.
    const OPEN_GROUPS_SENT = 200;

    function openGroupsHeaders(openKeys) {
        return { "X-Panel-Open-Groups": openKeys.slice(-OPEN_GROUPS_SENT).join(",") };
    }

    // A swap that takes a table's region away with what is around it forgets
    // its groups, so leaving the page does. A swap of the region itself does
    // not.
    document.addEventListener("htmx:beforeSwap", (event) => {
        const { target, shouldSwap } = event.detail;
        if (!shouldSwap) return;
        for (const regionId of Object.keys(openGroupsMemory)) {
            const region = document.getElementById(regionId);
            if (region !== target && target.contains(region)) {
                delete openGroupsMemory[regionId];
            }
        }
    });

    document.addEventListener("htmx:historyCacheMiss", () => {
        for (const regionId of Object.keys(openGroupsMemory)) delete openGroupsMemory[regionId];
    });

    // A request that swaps the region says which groups to render open.
    document.addEventListener("htmx:configRequest", (event) => {
        const { target, headers } = event.detail;
        if (!target || !target.hasAttribute("data-table-region")) return;
        const layout = target.querySelector("[data-child-rows-on-open]");
        if (layout) Object.assign(headers, openGroupsHeaders(Alpine.$data(layout).openKeys));
    });

    // Child rows (cotton/data-table.html). x-data sits on one element that
    // wraps the <table> and the card list, so both layouts read and write the
    // same collapsed map and a group stays as it was left when the layout
    // switches. A group row's chevron names its own
    // row in data-row; a child row names every group above it in data-parents,
    // so closing a group hides all of its descendants and reopening it shows
    // each one as its own group left it. Groups start open unless the table opts
    // in with data-child-rows-collapsed, and an htmx swap of the region starts
    // a fresh instance in the same starting state. The CSP build
    // passes no arguments, which is why the ids travel in data attributes.
    // No x-transition: a table row's display cannot animate, and the cards
    // behave as the rows do.
    //
    // With data-child-rows-on-open the page holds no rows for a closed group.
    // Opening one shows a loading row, fetches the rows from data-children-url
    // and puts them in both layouts. The server renders each group's state, so
    // the toggles' aria-expanded is where this one starts. The open groups are
    // named in the request that swaps the region, and come back open. A fetch
    // that fails for any reason leaves an error row in place of the loading
    // row, and the rows are fetched again by its button or by closing and
    // opening the group.
    //
    // A cell can show something only while its group is closed, or only while
    // it is open: the element names the group row in data-group-row and binds
    // x-show to whileClosed or whileOpen, with x-cloak on the one that does
    // not match the template's group_open. A button naming its group the same
    // way opens it with x-on:click="openGroup".
    Alpine.data("childRows", () => ({
        collapsed: {},
        openKeys: [],
        announcement: "",
        _regionId: "",
        _root: null,
        _childrenUrl: "",
        init() {
            this._root = this.$el;
            this._childrenUrl = this.$el.dataset.childrenUrl || "";
            const region = this.$el.closest("[data-table-region]");
            this._regionId = region ? region.id : "";
            if (this._childrenUrl) {
                this.openKeys = openGroupsMemory[this._regionId] || [];
                openGroupsMemory[this._regionId] = this.openKeys;
                this.readGroups(this.$el);
                this.$el.addEventListener("htmx:afterRequest", (event) =>
                    this.onChildRows(event),
                );
                return;
            }
            const rowIds = new Set(
                Array.from(this.$el.querySelectorAll("[data-row]"), (toggle) => toggle.dataset.row),
            );
            // A table that opts in starts with every group closed, nested
            // groups included. The ids come from the rendered toggles because
            // the CSP build passes no arguments.
            if ("childRowsCollapsed" in this.$el.dataset) {
                for (const rowId of rowIds) this.collapsed[rowId] = true;
            }
            // A refresh swaps the region and starts a new instance: the groups
            // the reader opened or closed are put back, and a row the new
            // region no longer has is forgotten.
            const remembered = childRowsMemory[this._regionId];
            if (!remembered) return;
            for (const rowId of Object.keys(remembered)) {
                if (rowIds.has(rowId)) this.collapsed[rowId] = remembered[rowId];
                else delete remembered[rowId];
            }
        },
        toggle(event) {
            const button = event.currentTarget;
            this.setOpen(button, Boolean(this.collapsed[button.dataset.row]));
        },
        // Focus moves to the group's toggle in the same layout, since opening
        // may hide the button that was pressed.
        openGroup(event) {
            const rowId = event.currentTarget.dataset.groupRow;
            const inCards = event.currentTarget.closest(`[id="${rowId}-card"]`);
            const toggle = this.groupToggle(rowId, inCards ? "-card" : "");
            toggle.focus();
            this.setOpen(toggle, true);
        },
        groupToggle(rowId, suffix) {
            return this._root.querySelector(`[id="${rowId}${suffix}"] [data-row]`);
        },
        setOpen(button, open) {
            const rowId = button.dataset.row;
            this.collapsed[rowId] = !open;
            if (this._childrenUrl) {
                this.noteGroup(button.dataset.groupKey, !this.collapsed[rowId]);
                if (!this.collapsed[rowId]) this.fetchRows(button);
                return;
            }
            if (!this._regionId) return;
            const remembered = childRowsMemory[this._regionId] || {};
            remembered[rowId] = this.collapsed[rowId];
            childRowsMemory[this._regionId] = remembered;
        },
        readGroups(container) {
            for (const toggle of container.querySelectorAll("[data-row]")) {
                const open = toggle.getAttribute("aria-expanded") === "true";
                this.collapsed[toggle.dataset.row] = !open;
                this.noteGroup(toggle.dataset.groupKey, open);
            }
        },
        noteGroup(key, open) {
            const at = this.openKeys.indexOf(key);
            if (open && at === -1) this.openKeys.push(key);
            else if (!open && at !== -1) this.openKeys.splice(at, 1);
        },
        // A group that is loading or loaded has rows naming it, and is not
        // fetched again. An error row is taken away first, so it does not count.
        fetchRows(button) {
            const rowId = button.dataset.row;
            this.removeStatusRows("data-child-rows-error", rowId);
            if (this._root.querySelector(`[data-parents~="${rowId}"]`)) return;
            this.addStatusRows("data-child-rows-status", rowId);
            // The target is named so that the button does not inherit the
            // panel's own, which is the whole region. The title of a whole page
            // answered in place of the rows is left alone.
            htmx
                .ajax("GET", this._childrenUrl + button.dataset.groupKey, {
                    source: button,
                    target: button,
                    swap: "none ignoreTitle:true",
                    headers: openGroupsHeaders(this.openKeys),
                })
                // A request that gets no answer rejects; htmx:afterRequest
                // still fires for it.
                .catch(() => {});
        },
        // Focus moves to the group's toggle before the error row, and the
        // button in it, are removed.
        retry(event) {
            const row = event.currentTarget.closest("[data-child-rows-error]");
            const rowId = row.dataset.parents.split(" ").at(-1);
            const suffix = row.matches("li") ? "-card" : "";
            const toggle = this.groupToggle(rowId, suffix);
            toggle.focus();
            this.fetchRows(toggle);
        },
        // Puts a copy of the status template named by `attribute` under the
        // group row in each layout, and announces its message.
        addStatusRows(attribute, rowId) {
            for (const [layout, suffix] of [["table", ""], ["cards", "-card"]]) {
                const group = this._root.querySelector(`[id="${rowId}${suffix}"]`);
                const template = this._root.querySelector(`template[${attribute}="${layout}"]`);
                const row = template.content.firstElementChild.cloneNode(true);
                const parents = (group.dataset.parents || "").split(" ").filter(Boolean);
                parents.push(rowId);
                row.dataset.parents = parents.join(" ");
                // The depth indents of panel_framework/partials/row_indent.html.
                const depth = Math.min(parents.length, 3);
                const indent = layout === "cards"
                    ? ["ps-8 sm:ps-10", "ps-12 sm:ps-14", "ps-16 sm:ps-18"]
                    : ["ps-8", "ps-12", "ps-16"];
                (row.querySelector("[data-child-rows-cell]") || row).classList.add(...indent[depth - 1].split(" "));
                group.after(row);
                this.announcement = row
                    .querySelector("[data-child-rows-message]")
                    .textContent.trim();
            }
        },
        removeStatusRows(rowAttribute, rowId) {
            const rows = this._root.querySelectorAll(`[${rowAttribute}][data-parents$="${rowId}"]`);
            for (const row of rows) row.remove();
        },
        onChildRows(event) {
            const { elt: button, xhr, successful } = event.detail;
            // A swapped region is detached from the page, and its late answers
            // change nothing.
            if (!button.matches("[data-group-key]") || !this._root.isConnected) return;
            const rowId = button.dataset.row;
            const answer = successful
                ? new DOMParser().parseFromString(xhr.responseText, "text/html")
                : null;
            const [table, cards] = ["table", "cards"].map((layout) =>
                answer?.querySelector(`template[data-child-rows="${layout}"]`),
            );
            // A page answered with 200, such as a login page, has neither, and
            // nor does a 404 fragment that htmx counts as a success.
            if (!table || !cards) {
                this.removeStatusRows("data-child-rows-loading", rowId);
                this.addStatusRows("data-child-rows-failed", rowId);
                return;
            }
            // Read before the rows are inserted, so a nested group's toggle is
            // closed from its first paint.
            this.readGroups(table.content);
            const childIds = Array.from(table.content.children)
                .filter((row) => (row.dataset.parents || "").split(" ").at(-1) === rowId)
                .map((row) => row.id);
            // The table's loading row comes first in the document.
            const loading = this._root.querySelectorAll(
                `[data-child-rows-loading][data-parents$="${rowId}"]`,
            );
            [table, cards].forEach((template, index) => {
                const rows = Array.from(document.importNode(template.content, true).children);
                loading[index].replaceWith(...rows);
                for (const row of rows) htmx.process(row);
            });
            for (const toggle of this._root.querySelectorAll(`[data-row="${rowId}"]`)) {
                const suffix = toggle.closest("li") ? "-card" : "";
                toggle.setAttribute("aria-controls", childIds.map((id) => id + suffix).join(" "));
            }
            this.announcement = "";
        },
        expandedAttr() {
            return this.collapsed[this.$el.dataset.row] ? "false" : "true";
        },
        whileClosed() {
            return Boolean(this.collapsed[this.$el.dataset.groupRow]);
        },
        whileOpen() {
            return !this.collapsed[this.$el.dataset.groupRow];
        },
        shown() {
            const parents = (this.$el.dataset.parents || "").split(" ");
            return parents.every((rowId) => !this.collapsed[rowId]);
        },
    }));

    // Search choice field (widgets/search_choice_input.html). The text box
    // follows the combobox pattern with list autocomplete: focus stays in the
    // text box and aria-activedescendant names the highlighted option. The
    // options are swapped into the listbox by htmx.
    Alpine.data("searchChoice", () => ({
        open: false,
        activeIndex: -1,
        announcement: "",
        // Typing over a picked row empties the hidden value; the change that
        // says so is still to be sent.
        unpicked: false,
        get expanded() {
            return this.open;
        },
        get options() {
            return Array.from(this.$refs.listbox.querySelectorAll('[role="option"]'));
        },
        get activeId() {
            const option = this.options[this.activeIndex];
            return option ? option.id : null;
        },
        close() {
            this.open = false;
            this.setActive(-1);
        },
        // The request is cancelled in the browser for a term the server
        // would refuse anyway, and a term that is too short empties the list.
        onBeforeRequest(event) {
            const minimum = Number(this.$el.dataset.minTermLength || 0);
            if (this.$refs.text.value.length >= minimum) return;
            event.preventDefault();
            this.$refs.listbox.replaceChildren();
            this.announcement = "";
            this.close();
        },
        onResults() {
            const listbox = this.$refs.listbox;
            const count = this.options.length;
            this.open = count > 0 || listbox.textContent.trim() !== "";
            this.setActive(-1);
            if (count === 0) {
                this.announcement = listbox.textContent.trim();
            } else {
                this.announcement = count === 1 ? "1 result" : `${count} results`;
            }
            if (this.open) this.reveal();
        },
        // In a dialog the list is in the flow and can open below the fold of
        // the scrolling body. x-show displays it a frame after `open` changes.
        reveal() {
            this.$nextTick(() => {
                requestAnimationFrame(() => {
                    this.$refs.listbox.scrollIntoView({ block: "nearest" });
                });
            });
        },
        // A changed term no longer names the row that was picked.
        onInput() {
            if (this.$refs.value.value !== "") this.unpicked = true;
            this.$refs.value.value = "";
        },
        onArrowDown(event) {
            if (!this.open) return;
            event.preventDefault();
            this.setActive((this.activeIndex + 1) % this.options.length);
        },
        onArrowUp(event) {
            if (!this.open) return;
            event.preventDefault();
            const count = this.options.length;
            this.setActive(this.activeIndex <= 0 ? count - 1 : this.activeIndex - 1);
        },
        // Enter picks the highlighted option; with none highlighted it is
        // left alone so it submits the form as usual.
        onEnter(event) {
            const option = this.options[this.activeIndex];
            if (!this.open || !option) return;
            event.preventDefault();
            this.pick(option);
        },
        // preventDefault() marks this Escape as consumed so a dialog around
        // the field does not treat the same key as its own dismissal.
        onEscape(event) {
            if (!this.open) return;
            event.preventDefault();
            this.close();
        },
        onListClick(event) {
            const option = event.target.closest('[role="option"]');
            if (option) this.pick(option);
        },
        setActive(index) {
            this.options.forEach((option, position) => {
                option.setAttribute("aria-selected", position === index ? "true" : "false");
            });
            this.activeIndex = index;
            const option = this.options[index];
            if (option) option.scrollIntoView({ block: "nearest" });
        },
        pick(option) {
            this.$refs.value.value = option.dataset.value;
            this.$refs.text.value = option.dataset.label;
            this.close();
            this.reportPick();
        },
        // The dropped pick is reported on leaving the box, not while the user
        // is in it: a dialog refresh would replace a search being typed.
        onBlur() {
            // A window losing focus blurs the box and leaves it the active element.
            if (!this.unpicked || document.activeElement === this.$refs.text) return;
            this.reportPick();
        },
        // The dialog may depend on the pick (refresh_on_change).
        reportPick() {
            this.unpicked = false;
            sendChange(this.$refs.value);
        },
    }));

    // The nine cells of a position picker (widgets/position_picker.html), radios
    // listed row by row. A native radio group reads Down as "next" and wraps,
    // so the arrow keys are handled here and stop at the edges.
    Alpine.data("positionPicker", () => ({
        _stopClearing: null,
        init() {
            if (!this.$el.hasAttribute("data-required")) {
                this._stopClearing = clearOnRepeatPress(this.$el);
            }
        },
        destroy() {
            this._stopClearing?.();
        },
        onKeydown(event) {
            const step = GRID_ARROW_STEPS[event.key];
            // A modified arrow is the browser's, such as Alt+Left for Back.
            if (!step || event.altKey || event.ctrlKey || event.metaKey) return;
            event.preventDefault();
            const radios = Array.from(this.$root.querySelectorAll('input[type="radio"]'));
            const index = radios.indexOf(event.target);
            const row = Math.floor(index / 3) + step[0];
            const column = (index % 3) + step[1];
            if (row < 0 || row > 2 || column < 0 || column > 2) return;
            const target = radios[row * 3 + column];
            target.checked = true;
            target.focus();
            sendChange(target);
        },
    }));

    // Colour swatches (widgets/swatch_picker.html). Choosing a colour in the
    // colour input picks Custom.
    Alpine.data("swatchPicker", () => ({
        _stopClearing: null,
        // A dialog's field refresh puts the chosen colour back before this
        // component starts, and fires no event.
        init() {
            this.paintCustom();
            if (!this.$el.hasAttribute("data-required")) {
                this._stopClearing = clearOnRepeatPress(this.$el);
            }
        },
        destroy() {
            this._stopClearing?.();
        },
        customRadio() {
            return this.$root.querySelector('input[type="radio"][value="#custom"]');
        },
        pickCustom() {
            this.customRadio().checked = true;
            this.paintCustom();
        },
        // The change is reported from the radio, in place of the colour input's
        // own: a dialog's refresh listens on the field's radios, and two
        // changes would save a live form twice.
        reportCustom(event) {
            event.stopPropagation();
            this.pickCustom();
            sendChange(this.customRadio());
        },
        paintCustom() {
            const input = this.$root.querySelector('input[type="color"]');
            if (!input) return;
            this.$root.querySelector("[data-custom-disc]").style.backgroundColor = input.value;
        },
    }));

    // Tiles that each drive the radio or checkbox before them
    // (widgets/tile_picker.html). The browser unpicks the other radios.
    Alpine.data("tilePicker", () => ({
        // A dialog's field refresh puts the picks back before this component
        // starts, and fires no event.
        init() {
            this.sync();
        },
        press(event) {
            const input = event.currentTarget.previousElementSibling;
            const single = input.type === "radio";
            if (single && input.checked && this.$root.hasAttribute("data-required")) return;
            input.checked = !input.checked;
            sendChange(input);
        },
        sync() {
            for (const input of this.$root.querySelectorAll("input")) {
                input.nextElementSibling.setAttribute("aria-pressed", String(input.checked));
            }
        },
    }));

    // A slider's value in words (widgets/slider_input.html), following the
    // thumb. It sends no event: the browser fires `change` when the thumb is
    // released, which is when a live form saves.
    Alpine.data("sliderValue", () => ({
        // The browser rounds a value that is off its step, or out of range, so
        // what it shows may differ from what the server worded.
        init() {
            this.showValue();
        },
        showValue() {
            const input = this.$root.querySelector('input[type="range"]');
            const unit = this.$root.dataset.unit;
            const text = unit ? `${input.value} ${unit}` : input.value;
            input.setAttribute("aria-valuetext", text);
            this.$root.querySelector("output").textContent = text;
        },
    }));

    // The count under a text control (widgets/counted_text.html). The server
    // draws it first.
    Alpine.data("countedText", () => ({
        announceTimer: null,
        // A dialog's field refresh puts typed text back before this component
        // starts, and fires no input event.
        init() {
            this.showCount();
        },
        showCount() {
            const control = this.$root.querySelector("input, textarea");
            const { over, words } = countedWords(control.value, Number(this.$root.dataset.limit));
            const line = this.$root.querySelector("[data-count]");
            line.toggleAttribute("data-over", over);
            line.querySelector("[data-count-text]").textContent = words;
            return words;
        },
        count() {
            const words = this.showCount();
            clearTimeout(this.announceTimer);
            this.announceTimer = setTimeout(() => {
                this.$root.querySelector('[role="status"]').textContent = words;
            }, 1000);
        },
        destroy() {
            clearTimeout(this.announceTimer);
        },
    }));

    // Time since a moment (cotton/panel-time-since.html). The server renders
    // the words and the seconds it counted; this counts on from those seconds,
    // not from the browser's clock, so a clock set wrong cannot skew it.
    Alpine.data("panelTimeSince", () => ({
        timer: null,
        init() {
            const renderedSeconds = Number(this.$el.dataset.seconds);
            const renderedAt = Date.now();
            this.timer = setInterval(() => {
                const elapsed = Math.floor((Date.now() - renderedAt) / 1000);
                this.$el.textContent = timeSinceText(renderedSeconds + elapsed);
            }, TIME_SINCE_TICK_MS);
        },
        destroy() {
            clearInterval(this.timer);
        },
    }));

    // Copy button beside a read-only input (cotton/panel-copy-value.html).
    // Without the clipboard API (an insecure origin, a denied permission) the
    // input's text is selected instead, so the user can copy it by hand.
    Alpine.data("panelCopyValue", () => ({
        announcement: "",
        async copy() {
            const input = this.$refs.value;
            // Cleared first so copying twice announces twice.
            this.announcement = "";
            try {
                await navigator.clipboard.writeText(input.value);
            } catch (error) {
                if (!(error instanceof TypeError || error instanceof DOMException)) {
                    throw error;
                }
                input.select();
                return;
            }
            this.announcement = "Copied";
        },
    }));

    // A file shown in place (cotton/panel-file-preview.html). The image's own
    // error event can fire before Alpine starts, so init() also checks for an
    // image that finished loading with no pixels.
    Alpine.data("filePreview", () => ({
        failed: false,
        frameHidden: true,
        get working() {
            return !this.failed;
        },
        fail() {
            this.failed = true;
        },
        init() {
            const frame = this.$refs.frame;
            if (frame) {
                // A browser without a PDF viewer downloads a framed file, so
                // the frame is never given an address there.
                if (navigator.pdfViewerEnabled) {
                    frame.src = frame.dataset.src;
                    this.frameHidden = false;
                } else {
                    this.fail();
                }
                return;
            }
            const image = this.$refs.image;
            if (image && image.complete && image.naturalWidth === 0) {
                this.fail();
            }
        },
    }));

    // Lazy region (cotton/panel-lazy-region.html)
    Alpine.data("lazyRegion", () => ({
        busy: "true",
        failed: false,
        get working() {
            return !this.failed;
        },
        loaded() {
            this.busy = "false";
        },
        fail() {
            this.failed = true;
            this.busy = "false";
        },
    }));

    // A toolbar filter's popover (cotton/panel-filter-toggle.html). It sits under
    // its trigger, and is shifted back where that would take it past an edge of
    // the window. The shift is a translate, so it never changes the popover's
    // width or wrapping.
    Alpine.data("filterPopover", () => ({
        place() {
            const popover = this.$root.querySelector(":scope > :not(summary)");
            popover.style.translate = "";
            if (!this.$root.open) return;
            const box = popover.getBoundingClientRect();
            const shift = leftInWindow(box.left, box.width, 8) - box.left;
            popover.style.translate = `${shift}px`;
        },
    }));

    // Dropdown menu component (cotton/panel-dropdown-menu.html)
    Alpine.data("panelDropdownMenu", () => ({
        open: false,
        scrollYAtOpen: 0,
        boxesAtOpen: [],
        toggle(event) {
            if (this.open) {
                this.close();
                return;
            }
            this.open = true;
            // A click synthesised by Enter or Space carries detail 0. Only a
            // keyboard open moves focus into the menu; a pointer open leaves
            // focus on the trigger so the pointer stays in charge.
            if (event && event.detail === 0) {
                this.focusInitialItem();
            }
        },
        openFromTrigger() {
            this.open = true;
            this.focusInitialItem();
        },
        // Also the panel's click-away handler. A click on the menu's button is
        // left to toggle: Alpine counts the panel as shown until its leave
        // transition ends, so a click that reopens the menu before then would
        // reach here too and close it again.
        close(event) {
            if (event && this.$refs.menuButton?.contains(event.target)) return;
            this.open = false;
        },
        // A scroll event is delivered a frame after the scroll itself, so a
        // trigger the browser scrolled into view for the click would close
        // the menu it had just opened. Only a scroll that moves the page, or
        // a box around the button, away from where it was at open closes the
        // menu. The menu's own panel is not around the button. A panel laid out
        // in flow scrolls with its button, so a box never parts the two.
        closeOnScroll(event) {
            const moved =
                event.target instanceof Element
                    ? getComputedStyle(this.$refs.menuPanel).position === "fixed" &&
                      this.boxesAtOpen.some(
                          ({ box, top, left }) =>
                              box === event.target &&
                              (box.scrollTop !== top || box.scrollLeft !== left),
                      )
                    : window.scrollY !== this.scrollYAtOpen;
            if (moved) this.close();
        },
        rememberScroll() {
            this.scrollYAtOpen = window.scrollY;
            this.boxesAtOpen = [];
            let box = this.$refs.menuButton.parentElement;
            for (; box; box = box.parentElement) {
                this.boxesAtOpen.push({ box, top: box.scrollTop, left: box.scrollLeft });
            }
        },
        // Menu items keep their natural tab stop, so Tab still walks the menu
        // in DOM order; the arrow keys are an addition to that, not a
        // replacement for it.
        menuItems() {
            const panel = this.$refs.menuPanel;
            if (!panel) return [];
            const items = panel.querySelectorAll(
                '[role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"]'
            );
            return Array.from(items).filter((item) => !item.disabled);
        },
        focusInitialItem() {
            const items = this.menuItems();
            if (items.length === 0) return;
            const checked = items.find(
                (item) => item.getAttribute("aria-checked") === "true"
            );
            const trigger = this.$refs.menuButton;
            // x-show only reveals the panel on the next tick; a hidden element
            // cannot take focus. By then the user may already have tabbed on,
            // so only take focus if it is still sitting on the trigger.
            this.$nextTick(() => {
                if (document.activeElement !== trigger) return;
                (checked || items[0]).focus();
            });
        },
        focusFirstItem() {
            const items = this.menuItems();
            if (items.length > 0) items[0].focus();
        },
        focusLastItem() {
            const items = this.menuItems();
            if (items.length > 0) items[items.length - 1].focus();
        },
        focusNextItem() {
            this.moveFocus(1);
        },
        focusPreviousItem() {
            this.moveFocus(-1);
        },
        moveFocus(step) {
            const items = this.menuItems();
            if (items.length === 0) return;
            const current = items.indexOf(document.activeElement);
            if (current === -1) {
                // Focus is still on the trigger: enter the menu from the end
                // the arrow points at.
                (step > 0 ? items[0] : items[items.length - 1]).focus();
                return;
            }
            items[(current + step + items.length) % items.length].focus();
        },
        // preventDefault() marks this Escape as consumed so any other
        // layer listening for it (e.g. panel_framework's quick-view
        // drawer) knows not to treat the same keypress as its own
        // dismissal. Capture-phase registration (see the dropdown menu template)
        // runs this before any bubble-phase listener gets to inspect
        // event.defaultPrevented.
        onEscape(event) {
            if (!this.open) return;
            this.open = false;
            if (event) event.preventDefault();
            if (this.$refs.menuButton) {
                this.$refs.menuButton.focus();
            }
        },
        positionMenu() {
            if (this.open) {
                const rect = this.$refs.menuButton.getBoundingClientRect();
                const panel = this.$refs.menuPanel;
                if (panel) {
                    const gap = 8;
                    panel.style.maxHeight = "";
                    panel.style.overflowY = "";
                    // A panel laid out in flow (the scope switcher inside
                    // the phone navigation sheet) is placed by the page, not here.
                    if (getComputedStyle(panel).position !== "fixed") return;
                    const menuWidth = panel.offsetWidth || 160;
                    const menuHeight = panel.offsetHeight;
                    const spaceBelow = window.innerHeight - rect.bottom - 2 * gap;
                    const spaceAbove = rect.top - 2 * gap;

                    const x = leftInWindow(rect.right - menuWidth, menuWidth, gap);

                    // Below when it fits, above when only that fits; when neither
                    // does, the roomier side gets a capped, scrolling panel so no
                    // item ends up off-screen.
                    let y;
                    if (menuHeight <= spaceBelow || spaceBelow >= spaceAbove) {
                        y = rect.bottom + gap;
                        if (menuHeight > spaceBelow) {
                            panel.style.maxHeight = spaceBelow + "px";
                            panel.style.overflowY = "auto";
                        }
                    } else {
                        const height = Math.min(menuHeight, spaceAbove);
                        if (menuHeight > spaceAbove) {
                            panel.style.maxHeight = spaceAbove + "px";
                            panel.style.overflowY = "auto";
                        }
                        y = rect.top - height - gap;
                    }

                    panel.style.top = y + "px";
                    panel.style.left = x + "px";
                }
            }
        },
        init() {
            // The panel is still display:none when the watcher fires, so it has no
            // height to flip against until the next tick.
            this.$watch("open", (isOpen) => {
                if (isOpen) this.rememberScroll();
                this.$nextTick(() => this.positionMenu());
            });
            // Options that hx-get into a target outside this dropdown (e.g.
            // the scope switcher, whose options swap #main-content
            // while the dropdown itself lives in the sidebar) leave the
            // panel visually open after the swap — nothing else closes it.
            // Every other dropdown option navigates away or reloads the
            // page, so this is a no-op for them.
            // An action menu's item that posts is disabled while its request
            // runs, which drops focus to <body>, so the menu's button takes it
            // back. A dialog the item opened holds focus in its own field by
            // now, and keeps it.
            const root = this.$el;
            root.addEventListener("htmx:afterRequest", () => {
                this.close();
                if (!root.closest("[data-action-menu]")) return;
                const active = document.activeElement;
                if (active === document.body || this.$refs.menuPanel.contains(active)) {
                    this.$refs.menuButton.focus();
                }
            });
        },
    }));
});

// Where the left edge of a popup `width` wide goes, in viewport pixels: at
// `left` when it fits there, otherwise `gap` in from the edge it would cross.
// The document's width leaves out a scrollbar, which would cover the popup.
function leftInWindow(left, width, gap) {
    const windowWidth = document.documentElement.clientWidth;
    const fitted = left + width > windowWidth ? windowWidth - width - gap : left;
    return Math.max(fitted, gap);
}

// Scroll a tab strip sideways just far enough to show its active tab whole.
// The strip's own scroll offset is set, so the page itself never moves.
function showActiveTab(strip) {
    showTab(strip, strip.querySelector('a[aria-current="page"]'));
}

// Scroll a tab strip sideways just far enough to show one tab whole and clear
// of the edge fades. At the row's ends, where nothing fades, the browser stops
// the scroll. A tab too wide to fit between the fades shows its start.
function showTab(strip, tab) {
    if (!tab) return;
    // The fade's width, which the stylesheet gives as the strip's scroll padding.
    const fade = parseFloat(getComputedStyle(strip).scrollPaddingLeft) || 0;
    const stripBox = strip.getBoundingClientRect();
    const tabBox = tab.getBoundingClientRect();
    const pastStart = tabBox.left - (stripBox.left + fade);
    const pastEnd = tabBox.right - (stripBox.right - fade);
    if (pastStart < 0) {
        strip.scrollLeft += pastStart;
    } else if (pastEnd > 0) {
        strip.scrollLeft += Math.min(pastEnd, pastStart);
    }
}

// A tab link lives outside the region it swaps, so the server-rendered
// aria-current on the nav goes stale after a tab switch. Move it to the link
// that made the request, and bring it into view when it was only part
// showing. Focus stays where the reader put it.
document.addEventListener("htmx:afterSwap", (event) => {
    if (!event.target.hasAttribute("data-tab-set")) return;
    const link = event.detail.requestConfig && event.detail.requestConfig.elt;
    if (!link || !link.closest("nav")) return;
    link.closest("ul")
        .querySelectorAll("a[aria-current]")
        .forEach((a) => a.removeAttribute("aria-current"));
    link.setAttribute("aria-current", "page");
    showActiveTab(link.closest("ul"));
});

// A saved edit renames the instance it edited. Panels re-fetch themselves on
// their own declared domain events through their own hx-trigger; the page
// heading is outside every panel, so it is updated here. The browser tab's
// title opens with the same name (the rest of it names the scope and the
// site), so only that leading segment is swapped: the heading's text when the
// title starts with it, otherwise whatever precedes the first " — ". A header
// marked data-keeps-document-title has a tab title that names the page, not
// the instance, so a rename leaves it alone.
document.addEventListener("instanceTitleChanged", (event) => {
    const title = event.detail && event.detail.title;
    if (!title) return;
    const heading = document.getElementById("instance-title");
    if (!heading) return;
    const previous = heading.textContent;
    heading.textContent = title;
    if (heading.closest("[data-keeps-document-title]")) return;
    if (previous && document.title.startsWith(previous)) {
        document.title = title + document.title.slice(previous.length);
        return;
    }
    const separator = document.title.indexOf(" — ");
    if (separator !== -1) {
        document.title = title + document.title.slice(separator);
    }
});

// A table region swap replaces the whole region element (outerHTML), so the
// element in event.detail.target is the one about to be removed. Look the
// new element back up by id and focus its anchor, so a sort, filter or page
// click moves focus onto the table instead of leaving it on a removed link.
// A swap started from outside the region, such as a list refresh after a
// create, removed nothing the reader was on, so focus stays where it is
// (for example in a still-open create modal).
// A layout switch keeps focus on the switch, on the layout now showing.
// A search swap is left alone: the search input survives the swap
// (hx-preserve) and keeps focus, so a reader who pauses can keep typing.
document.addEventListener("htmx:afterSettle", (event) => {
    const target = event.detail.target;
    if (!target || !target.hasAttribute("data-table-region")) return;
    const source = event.detail.requestConfig && event.detail.requestConfig.elt;
    if (!source || !target.contains(source)) return;
    if (source.matches("form[id$='-search']")) return;
    const region = document.getElementById(target.id);
    if (source.closest("[data-layout-switch]")) {
        // The toolbar holds the switch twice, one for each width; only the one
        // on show can take focus.
        const links = region?.querySelectorAll('[data-layout-switch] [aria-current="true"]');
        Array.from(links || []).find((link) => link.getClientRects().length > 0)?.focus();
        return;
    }
    const anchor = region && region.querySelector("[data-table-anchor]");
    if (anchor) anchor.focus();
});

// An editable list's add, edit and remove open the shared dialog from a
// trigger inside the list. The removed entry is gone from the refreshed list,
// so the entry to focus next can only be read from its trigger before the
// dialog opens; that, with how the dialog ended, is kept here until the list
// has refreshed.
let pendingEntryAction = null;

// Numbers every submit from the dialog, so a list refresh can be matched to
// the submit it followed.
let entrySubmitSeq = 0;

const entryModal = () => document.getElementById("app-modal");

// The first element matching `selector` inside a panel that is laid out and
// belongs to entry `pk`. A table layout draws every entry twice (a row and a
// card), one of them hidden, so an element without layout is skipped. The pk
// is compared, never put in a selector.
function visibleForEntry(panel, pk, selector) {
    if (!panel || !pk) return null;
    return Array.from(panel.querySelectorAll(selector)).find(
        (element) => element.dataset.entryPk === pk && element.offsetParent !== null,
    ) || null;
}

// An entry's own title, read from the entry, not a trigger: a person who may
// add but not change an entry has no Edit trigger.
function entryTitle(panel, pk) {
    const entry = visibleForEntry(panel, pk, "[data-editable-list-entry]");
    return entry ? entry.dataset.entryTitle : "";
}

// The trigger that takes focus for an entry: its Edit trigger, else its
// Remove trigger, whichever this person is offered.
function entryFocusTarget(panel, pk) {
    return (
        visibleForEntry(panel, pk, '[data-editable-list-action="edit_entry"]') ||
        visibleForEntry(panel, pk, '[data-editable-list-action="remove_entry"]')
    );
}

function visibleAddTrigger(panel) {
    if (!panel) return null;
    const triggers = panel.querySelectorAll('[data-editable-list-action="add_entry"]');
    return Array.from(triggers).find((trigger) => trigger.offsetParent !== null) || null;
}

document.addEventListener("htmx:beforeRequest", (event) => {
    const { elt, target, requestConfig } = event.detail;
    if (pendingEntryAction && elt && elt.closest("#app-modal")) {
        pendingEntryAction.submitSeq = ++entrySubmitSeq;
    }
    // A refresh of the list carries the number of the latest submit before it
    // started. Only one that started after the submit that closed the dialog
    // answers this action; an earlier one ("Add and add another"'s slow
    // refresh) shows the list as it was.
    if (
        pendingEntryAction &&
        pendingEntryAction.submitSeq &&
        requestConfig &&
        target &&
        target.id === pendingEntryAction.panelId
    ) {
        requestConfig.entrySubmitSeq = pendingEntryAction.submitSeq;
    }
    if (!elt || !elt.dataset || !elt.dataset.editableListAction) return;
    if (!target || target.id !== "app-modal-body") return;
    const panel = elt.closest("[data-panel]");
    pendingEntryAction = {
        trigger: elt,
        action: elt.dataset.editableListAction,
        panelId: panel ? panel.id : "",
        focusAfterRemove: elt.dataset.focusAfterRemove || "",
        submitSeq: 0,
        confirmedSeq: 0,
        entryPk: "",
        confirmed: false,
        closed: false,
        refreshedTarget: null,
        settled: false,
        addedAnother: false,
    };
});

// A trigger whose request failed opened no dialog.
document.addEventListener("htmx:afterRequest", (event) => {
    if (!pendingEntryAction || event.detail.elt !== pendingEntryAction.trigger) return;
    if (event.detail.failed) pendingEntryAction = null;
});

// The entry a dialog submit changed, from the ids its HX-Trigger header names.
// It is read here rather than from the refresh that follows, because the
// refresh that answers may be one this script fetched itself, with no event
// behind it.
document.addEventListener("htmx:afterRequest", (event) => {
    const { elt, xhr } = event.detail;
    if (!pendingEntryAction || !elt || !elt.closest("#app-modal") || !xhr) return;
    const header = xhr.getResponseHeader("HX-Trigger");
    if (!header) return;
    let payload;
    try {
        payload = JSON.parse(header);
    } catch (error) {
        if (error instanceof SyntaxError) return;
        throw error;
    }
    const withIds = Object.values(payload).find(
        (detail) => detail && Array.isArray(detail.ids) && detail.ids.length,
    );
    if (withIds) pendingEntryAction.entryPk = String(withIds.ids[0]);
});

// "Add and add another" swaps the dialog body with a status notice in it and
// keeps the dialog open.
document.addEventListener("htmx:afterSwap", (event) => {
    const target = event.detail.target;
    if (!pendingEntryAction || !target || target.id !== "app-modal-body") return;
    if (target.querySelector("[data-status-message]")) pendingEntryAction.addedAnother = true;
});

// closeModal only ever follows a saved change.
document.addEventListener("closeModal", () => {
    if (!pendingEntryAction) return;
    pendingEntryAction.confirmed = true;
    pendingEntryAction.confirmedSeq = pendingEntryAction.submitSeq;
});

// Whether a request's response is the list refresh that answers the pending
// entry action.
function answersEntryAction(requestConfig) {
    return Boolean(
        pendingEntryAction &&
        pendingEntryAction.confirmed &&
        requestConfig &&
        requestConfig.entrySubmitSeq === pendingEntryAction.confirmedSeq,
    );
}

// A dialog closed without a confirmed change (Cancel, Esc) ends the action.
// After "Add and add another" the list changed behind the dialog, so focus
// goes to the list's cap line or its Add trigger, as the original trigger may
// have been replaced. close does not bubble, so it is caught on the way down,
// and the focus waits a task so it lands after the dialog returns focus to
// the trigger it opened from.
document.addEventListener(
    "close",
    (event) => {
        if (event.target !== entryModal() || !pendingEntryAction) return;
        const { confirmed, addedAnother, panelId } = pendingEntryAction;
        if (confirmed) {
            pendingEntryAction.closed = true;
            finishEntryAction();
            return;
        }
        pendingEntryAction = null;
        if (!addedAnother) return;
        setTimeout(() => {
            const panel = document.getElementById(panelId);
            const target =
                (panel && panel.querySelector("[data-editable-list-cap]")) ||
                visibleAddTrigger(panel);
            if (target) target.focus();
        }, 0);
    },
    true,
);

// A confirmed change closes the dialog and refreshes the list, and which of
// the two finishes first is not fixed. Focus is placed only once both have,
// and a task later: the dialog's own focus return to its trigger, and
// htmx's focus restore after a swap, have both run by then and cannot take
// focus back from the entry that should have it.
function finishEntryAction() {
    const action = pendingEntryAction;
    if (!action || !action.closed || !action.settled) return;
    pendingEntryAction = null;
    setTimeout(() => {
        const target = action.refreshedTarget;
        if (!target || !target.isConnected) return;
        target.removeAttribute("data-focus-target");
        target.focus();
    }, 0);
}

// After a confirmed change the list refreshes; mark the element that takes
// focus and announce an add or a save (a removal's toast announces itself).
// This runs before the generic focus fallback below, which focuses the marked
// element once the old trigger is gone.
document.addEventListener("htmx:afterSwap", (event) => {
    const { target, requestConfig } = event.detail;
    if (!pendingEntryAction || !pendingEntryAction.confirmed) return;
    if (!target || target.id !== pendingEntryAction.panelId) return;
    if (!requestConfig || !requestConfig.entrySubmitSeq) return;
    const panel = document.getElementById(pendingEntryAction.panelId);
    if (!answersEntryAction(requestConfig)) {
        // An earlier refresh landed after the dialog closed. Its swap replaced
        // the panel, and with it any refresh htmx had queued there, so the
        // list is fetched again; that request starts now and answers.
        if (panel && panel.getAttribute("hx-get")) {
            htmx.ajax("GET", panel.getAttribute("hx-get"), {
                source: panel,
                target: panel.getAttribute("hx-target") || panel,
                swap: "outerHTML",
            });
        }
        return;
    }
    const { action, focusAfterRemove, entryPk: pk } = pendingEntryAction;
    let focusTarget = null;
    let message = "";
    if (action === "remove_entry") {
        focusTarget = entryFocusTarget(panel, focusAfterRemove) || visibleAddTrigger(panel);
    } else if (action === "add_entry") {
        focusTarget =
            (panel && panel.querySelector("[data-editable-list-cap]")) ||
            entryFocusTarget(panel, pk) ||
            visibleAddTrigger(panel);
        message = "Added " + entryTitle(panel, pk) + ".";
    } else {
        focusTarget = entryFocusTarget(panel, pk);
        message = "Saved " + entryTitle(panel, pk) + ".";
    }
    if (focusTarget) focusTarget.setAttribute("data-focus-target", "");
    if (message) announceToScope(message);
    pendingEntryAction.refreshedTarget = focusTarget;
});

// htmx restores focus to the element that held it before a swap while it
// settles, so the entry action finishes only after that.
document.addEventListener("htmx:afterSettle", (event) => {
    if (!answersEntryAction(event.detail.requestConfig)) return;
    pendingEntryAction.settled = true;
    finishEntryAction();
});

// A confirmed row action closes the dialog, which refocuses its trigger; the
// panel's own refresh then swaps that trigger out (a removed row, a card that
// re-renders its buttons) and the browser drops focus to <body>. Whether focus
// sat inside the swap target is noted on that request's own config, because
// one confirm can refresh several regions at once and a shared flag would be
// overwritten by whichever swap ran next. The check runs in afterSwap, in the
// same task as the swap, before any other response can move focus again. The
// new region's table anchor, else its first heading (or its panel card's), else the page content
// takes focus, so it is never lost. It is not scrolled to, since after a row is
// deleted the anchor can be above the window, except when the reader clicked a
// link inside the region (a page number, a sort): they are brought to the top
// of what they asked for. A host page with no #main-content
// leaves focus where the browser put it. A swap of #main-content itself is a page
// navigation, and focus goes to #main-content as on any other navigation.
document.addEventListener("htmx:beforeSwap", (event) => {
    const { target, requestConfig } = event.detail;
    const active = document.activeElement;
    if (!requestConfig) return;
    const trigger = requestConfig.triggeringEvent;
    // A form that disables its submit button while posting (hx-disabled-elt)
    // has already lost focus to <body> by now, so a reader's own submit from
    // inside the target counts as focus having been there.
    const submittedFromTarget = Boolean(
        target &&
            trigger &&
            trigger.isTrusted &&
            trigger.type === "submit" &&
            target.contains(requestConfig.elt),
    );
    requestConfig.clickedLinkInTarget = Boolean(
        target &&
            trigger &&
            trigger.isTrusted &&
            trigger.type === "click" &&
            requestConfig.elt.closest("a[href]") &&
            target.contains(requestConfig.elt),
    );
    requestConfig.focusWasInTarget =
        submittedFromTarget ||
        Boolean(target && active && active !== document.body && target.contains(active));
    // The focused element, so its counterpart in the re-rendered region gets
    // focus back: a field by its id (a name saved in place), a link by its
    // address (a dialog's trigger, focused again before the refresh came back).
    requestConfig.focused =
        active && active !== document.body && target && target.contains(active) ? active : null;
});
document.addEventListener("htmx:afterSwap", (event) => {
    const { target, requestConfig } = event.detail;
    if (!requestConfig || !requestConfig.focusWasInTarget || !target || !target.id) return;
    // An entry stream places focus itself.
    if (target.hasAttribute("data-entry-stream")) return;
    const active = document.activeElement;
    if (active && active !== document.body && active.isConnected) return;
    const region = document.getElementById(target.id);
    if (!region) return;
    if (region.id === "main-content") {
        region.focus();
        return;
    }
    const { focused } = requestConfig;
    const sameField = focused && focused.id
        ? region.querySelector("#" + CSS.escape(focused.id))
        : null;
    if (sameField) {
        sameField.focus();
        return;
    }
    const marked = region.querySelector("[data-focus-target]");
    if (marked) {
        marked.removeAttribute("data-focus-target");
        marked.focus();
        return;
    }
    const handle = takeReturnHandle(region);
    if (handle) {
        handle.focus();
        return;
    }
    // A dialog's trigger can leave the region for good, as the button under an
    // empty list's message does with the first row: the same action's trigger
    // elsewhere on the page takes its place.
    const returned =
        takeReturnTrigger(region) ||
        replacedTrigger(focused, region) ||
        (focused?.getAttribute("aria-haspopup") === "dialog" ? replacedTrigger(focused) : null);
    if (returned) {
        returned.focus();
        return;
    }
    focusRegionFallback(region, { preventScroll: !requestConfig.clickedLinkInTarget });
});

// A focused search input survives its table region's swap (hx-preserve), but
// once htmx has moved it into the new region Chromium still reports it as
// focused while dropping its caret, so further typing goes nowhere. Refocus
// it and put the caret back in htmx:afterSwap, which runs in the same task as
// the swap, so no keystroke lands in between.
let focusedSearch = null;
document.addEventListener("htmx:beforeSwap", (event) => {
    const active = document.activeElement;
    focusedSearch =
        active &&
        active.matches("input[type='search'][hx-preserve]") &&
        event.detail.target.contains(active)
            ? { input: active, start: active.selectionStart, end: active.selectionEnd }
            : null;
});
document.addEventListener("htmx:afterSwap", () => {
    if (!focusedSearch) return;
    const { input, start, end } = focusedSearch;
    focusedSearch = null;
    if (!input.isConnected) return;
    input.blur();
    input.focus();
    input.setSelectionRange(start, end);
});

// The kept search input (hx-preserve) outlives the value the server rendered
// for it, so a search the server has dropped, such as after the empty state's
// "Clear filters", would stay on screen and re-apply on the next keystroke.
// When the swap was not started by the search form itself, copy the incoming
// input's value onto the kept element. While the user is typing, the form's
// own value stands: the response may lag behind what they have typed since.
// So does a swap that continues an entry stream's view (a poll, a refresh or
// "Load older"), which nobody asked for a different search with.
document.addEventListener("htmx:beforeSwap", (event) => {
    const target = event.detail.target;
    if (!event.detail.shouldSwap || !target) return;
    const startsStreamView =
        target.hasAttribute("data-entry-stream") &&
        !("X-Panel-Oldest-Entry" in event.detail.requestConfig.headers);
    if (!target.hasAttribute("data-table-region") && !startsStreamView) return;
    const source = event.detail.requestConfig && event.detail.requestConfig.elt;
    if (source && source.matches("form[id$='-search']")) return;
    const kept = target.querySelector("input[type='search'][hx-preserve]");
    if (!kept) return;
    const incoming = new DOMParser()
        .parseFromString(event.detail.serverResponse, "text/html")
        .getElementById(kept.id);
    if (incoming) kept.value = incoming.getAttribute("value") || "";
});

// The debounce of a search belongs to the form that was typed in, so a swap
// that replaces the form drops what was typed since it last sent: the kept
// input holds text nothing will ask for. The new form sends it, once htmx is
// listening on it. The typing is the request's event, so it is a navigation the
// user started when they typed, and gives way to anything they did since.
// An entry stream's "Load older" replaces the form too, and what it last sent
// is the search in the address.
const lastTyping = new WeakMap();

// The text whose search came to nothing, by search box: its request failed or
// was aborted, or gave way to a later action. The box still holds the text, but
// nothing more will be sent for it until someone changes it.
const endedSearches = new WeakMap();

function searchInput(form) {
    return form.querySelector("input[type='search']");
}

document.addEventListener("input", (event) => {
    if (event.target.matches("form[id$='-search'] input[type='search']")) {
        lastTyping.set(event.target, event);
        // htmx sends nothing for a box whose text is what it was.
        if (endedSearches.get(event.target) !== event.target.value) {
            endedSearches.delete(event.target);
        }
    }
});

document.addEventListener("htmx:afterRequest", (event) => {
    const { requestConfig, successful } = event.detail;
    const form = requestConfig?.elt;
    if (successful || !form?.matches("form[id$='-search']")) return;
    const input = searchInput(form);
    // What was sent, as the box may hold more by now, with its own search to come.
    if (input) endedSearches.set(input, requestConfig.parameters[input.name]);
});

document.addEventListener("panel-navigation-dropped", (event) => {
    if (!event.target.matches("form[id$='-search']")) return;
    const input = searchInput(event.target);
    if (input) endedSearches.set(input, input.value);
});

function searchInAddress(name) {
    return (new URLSearchParams(window.location.search).get(name) || "").trim();
}

// The search form in an entry stream's region whose box holds a search still to
// be sent or answered, or null.
function unsentSearchForm(region) {
    const input = region.querySelector("form[id$='-search'] input[type='search']");
    if (!input || input.value.trim() === searchInAddress(input.name)) return null;
    return endedSearches.get(input) === input.value ? null : input.form;
}

function sendSearch(form) {
    htmx
        .ajax("GET", form.getAttribute("hx-get"), {
            event: lastTyping.get(searchInput(form)),
            source: form,
        })
        // The navigation's own error message says the search failed.
        .catch(() => {});
}

document.addEventListener("htmx:afterSettle", (event) => {
    const source = event.detail.requestConfig?.elt;
    if (source?.matches("[data-entry-stream-older]")) {
        const unsent = unsentSearchForm(event.target);
        if (unsent) sendSearch(unsent);
        return;
    }
    if (!source?.matches("form[id$='-search']")) return;
    const form = document.getElementById(source.id);
    if (!form || form === source || !event.target.contains(form)) return;
    const input = form.querySelector("input[type='search']");
    if (input.value !== event.detail.requestConfig.parameters[input.name]) {
        sendSearch(form);
    }
});

// Back and Forward keep the search box, old text and all. A table's or entry
// stream's box takes the search of the address arrived at, before the swap:
// htmx reads the value a box has when it starts listening, and ignores typing
// that returns the box to it.
document.addEventListener("htmx:historyCacheMissLoad", () => {
    document
        .querySelectorAll(
            ":is([data-table-region], [data-entry-stream]) input[type='search'][hx-preserve]",
        )
        .forEach((input) => {
            input.value = searchInAddress(input.name);
        });
});
