/**
 * Alpine.js CSP-compatible shell components, loaded on every page.
 *
 * The @alpinejs/csp build does not support inline JS expressions.
 * Load this script BEFORE alpine-components.js and the Alpine CSP script
 * (`panel_framework/shell/scripts.html` does). It is a classic script so
 * visibilityPoller is a global the other component files call.
 */

/**
 * A poll timer that stops while the tab is hidden and fires once when it comes
 * back, dispatching a "refresh" DOM event on `target` for its hx-trigger.
 *
 * htmx's own trigger syntax can't express "only while the tab is visible"
 * without an inline filter expression, which the CSP build forbids. The first
 * count already came from the page, so the initial start fires no refresh.
 */
function visibilityPoller(seconds, target) {
    let timer = null;
    const stop = () => {
        if (timer) clearInterval(timer);
        timer = null;
    };
    const refresh = () => target.dispatchEvent(new CustomEvent("refresh"));
    const start = (refreshNow) => {
        stop();
        if (refreshNow) refresh();
        timer = setInterval(refresh, seconds * 1000);
    };
    const onVisibility = () => (document.visibilityState === "visible" ? start(true) : stop());
    document.addEventListener("visibilitychange", onVisibility);
    start(false);
    return {
        destroy() {
            stop();
            document.removeEventListener("visibilitychange", onVisibility);
        },
    };
}

/**
 * Keeps a background poll from navigating the tab after the session ended.
 *
 * A host's login-required middleware answers an htmx request from an ended
 * session with a 401 and an HX-Redirect header, or redirects it to the login
 * page. htmx acts on HX-Redirect before htmx:beforeSwap fires, so the only
 * place to drop that response is htmx:beforeOnLoad. This cancels it for the
 * poll's own request, calls `onEnded` (the caller stops its timer) and
 * cancels every later request of the poll, whatever triggers it. Requests the
 * user starts are not `isOwn`, so they keep htmx's HX-Redirect handling.
 *
 * `isOwn(event)` says whether an htmx event belongs to the poll, and
 * `requestedPath()` is the path the poll asked for, to spot a redirect.
 */
function stopPollOnSessionEnd(root, { isOwn, requestedPath, onEnded }) {
    let ended = false;
    const sessionEnded = (xhr) => {
        if (xhr.status === 401 || xhr.getResponseHeader("HX-Redirect")) return true;
        const answered = new URL(xhr.responseURL, window.location.href).pathname;
        return answered !== new URL(requestedPath(), window.location.href).pathname;
    };
    const onBeforeOnLoad = (event) => {
        if (!isOwn(event) || !sessionEnded(event.detail.xhr)) return;
        event.preventDefault();
        ended = true;
        root.classList.remove("htmx-request");
        onEnded();
    };
    const onBeforeRequest = (event) => {
        if (ended && isOwn(event)) event.preventDefault();
    };
    root.addEventListener("htmx:beforeOnLoad", onBeforeOnLoad);
    root.addEventListener("htmx:beforeRequest", onBeforeRequest);
    return {
        destroy() {
            root.removeEventListener("htmx:beforeOnLoad", onBeforeOnLoad);
            root.removeEventListener("htmx:beforeRequest", onBeforeRequest);
        },
    };
}

// Feedback for a navigation: an htmx GET the user starts that replaces a
// loading area. It is recognised by its target and by who started it, so a
// link a host writes itself gets the same treatment with no extra markup.

// The elements a navigation replaces: the page, or a tab, table or entry
// stream region.
const LOADING_AREAS = "#main-content, [data-tab-set], [data-table-region], [data-entry-stream]";

// The end padding a control needs to hold its spinner inside it, and to hold
// it at full size. The spinner's sizes are in the stylesheet.
const CONTROL_SPINNER_ROOM_PX = 8;
const CONTROL_SPINNER_FULL_ROOM_PX = 12;

// A request that answers sooner never shows that it is being waited for.
const SLOW_REQUEST_DELAY_MS = 300;

const LOADING_TEXT = "Loading…";

// How a response carries a toast: an out-of-band fragment that appends to
// one of the shell's two toast regions (shell/toasts.html).
const TOAST_MARKER = 'hx-swap-oob="beforeend:#toast-region-';

// The navigations in flight. No two have areas that overlap.
const navigations = new Set();

// The page load a saved action is about to start, as { path, actionAt }; null
// at any other moment.
let saveFollowUp = null;

// When the user last acted to go somewhere else in the page: the latest action
// behind a navigation that landed inside #main-content, or behind Back or
// Forward.
let lastNavigationAt = 0;

// The navigation sheet whose history entry is on top, as its <dialog>; null
// when no sheet's is. The element rather than its component: Alpine gives each
// evaluation its own proxy, so `this` would never compare equal.
let sheetWithHistoryEntry = null;

// A navigation:
// { areaId, control, elt, path, values, actionAt,      set at htmx:confirm
//   afterSave, fromHistory,
//   xhr, detail, inPage, timer, announcement, loading,   set from htmx:beforeSend on
//   aborted }
//
// The page load after a saved action has no control, and <body> as its source
// element. The page load of Back or Forward starts at htmx:historyCacheMiss instead,
// with no control and no source element.

function overlaps(area, other) {
    return area === other || area.contains(other) || other.contains(area);
}

// htmx hands its internal API only to an extension. It is read on first use,
// so a page that loads htmx after this script still works.
let htmxApi = null;
function htmxInternals() {
    if (!htmxApi) {
        htmx.defineExtension("panel-navigation", { init(api) { htmxApi = api; } });
    }
    return htmxApi;
}

// What a form would send; null for any other source.
function formValues(elt) {
    return elt instanceof HTMLFormElement
        ? new URLSearchParams(new FormData(elt)).toString()
        : null;
}

// Whether `navigation` asks again for what `inFlight` is already fetching. A
// source that has left the page is matched by the one that replaced it.
function repeats(navigation, inFlight) {
    // The page load of Back or Forward has no source, so a click on a link to
    // the same page replaces it. Every page load after a save comes from
    // <body>, and each is for a save of its own.
    if (!inFlight.elt || navigation.afterSave) return false;
    const sameSource =
        inFlight.elt === navigation.elt ||
        (!inFlight.elt.isConnected && inFlight.areaId === navigation.areaId);
    return (
        sameSource &&
        inFlight.path === navigation.path &&
        inFlight.values === navigation.values
    );
}

// A copy of one piece of the feedback markup
// (partials/navigation_feedback.html), or null when the page's shell does not
// carry it.
function navigationPiece(name) {
    const template = document.querySelector(`template[data-navigation-template="${name}"]`);
    return template ? template.content.firstElementChild.cloneNode(true) : null;
}

// The link or button the user activated; null for a text field.
function pendingControl(triggeringEvent) {
    return (
        triggeringEvent.submitter || triggeringEvent.target.closest?.("a, button") || null
    );
}

// The pending state has its own attribute rather than htmx's request class:
// a menu count polls from inside its sidebar link, which would mark the link
// on every poll.
function spinnerPlacement(control) {
    const padding = parseFloat(getComputedStyle(control).paddingInlineEnd);
    if (padding >= CONTROL_SPINNER_FULL_ROOM_PX) return "inside";
    if (padding >= CONTROL_SPINNER_ROOM_PX) return "inside-small";
    // Just past an icon-only control's edge is whatever sits next to it, so
    // the spinner takes the icon's place.
    const iconOnly = control.firstElementChild && !control.textContent.trim();
    return iconOnly ? "icon" : "outside";
}

function markPending(control) {
    control.setAttribute("data-navigation-pending", spinnerPlacement(control));
    const spinner = navigationPiece("control-spinner");
    if (spinner) control.append(spinner);
}

function clearPending(control) {
    control.removeAttribute("data-navigation-pending");
    control.querySelector(":scope > [data-navigation-control-spinner]")?.remove();
}

// A live region whose text is set to what it already says is not read again,
// so the same message twice would be heard once. The region is emptied first
// and the message set a moment later, so it always changes. Returns the timer
// that sets it.
function announceToScope(message) {
    const announcer = document.getElementById("scope-announcer");
    if (!announcer) return null;
    announcer.textContent = "";
    return setTimeout(() => {
        announcer.textContent = message;
    }, 50);
}

// The area's own title and tabs, or list toolbar, which stay usable while it
// loads.
function areaToolbar(area) {
    return area.querySelector(":scope > [data-navigation-keep]");
}

// Under the title and tabs of a page, under the toolbar of a list.
function insertAtContentTop(area, node) {
    const toolbar = areaToolbar(area);
    if (toolbar) toolbar.after(node);
    else (area.querySelector(".panel-canvas") || area).prepend(node);
}

function markLoading(area) {
    area.setAttribute("data-navigation-loading", "");
    area.setAttribute("aria-busy", "true");
    if (area.querySelector("[data-navigation-area-spinner]")) return;
    const spinner = navigationPiece("area-spinner");
    if (!spinner) return;
    insertAtContentTop(area, spinner);
    // The layer starts at the foot of the toolbar, which is only known once
    // the layer is in the page.
    const toolbar = areaToolbar(area);
    if (toolbar) spinner.style.top = `${toolbar.offsetTop + toolbar.offsetHeight}px`;
}

function showLoading(navigation) {
    markLoading(navigation.detail.target);
    navigation.announcement = announceToScope(LOADING_TEXT);
    navigation.loading = true;
}

// The area is still on the page when the response replaced only its content,
// or never came.
function clearLoading(navigation) {
    const area = navigation.detail.target;
    area.removeAttribute("data-navigation-loading");
    area.removeAttribute("aria-busy");
    area.querySelector("[data-navigation-area-spinner]")?.remove();
    clearTimeout(navigation.announcement);
    const announcer = document.getElementById("scope-announcer");
    if (announcer?.textContent === LOADING_TEXT) announcer.textContent = "";
}

// A table's or entry stream's failure says the list did not load; a page's or
// tab's says the page did not.
function isList(area) {
    return area.matches("[data-table-region], [data-entry-stream]");
}

// The callouts a navigation error in `area` takes the place of: a list's own,
// or the shell's notices for a page or tab.
function calloutsInPlaceOf(area) {
    if (isList(area)) return [...area.querySelectorAll(":scope > [data-panel-callout-form]")];
    const notices = document.getElementById("shell-notices");
    return notices ? [notices] : [];
}

function showNavigationError({ detail, afterSave }) {
    const area = detail.target;
    const kind = isList(area) ? "list" : afterSave ? "saved" : "page";
    const message = navigationPiece(`${kind}-error`);
    if (!message) return;
    calloutsInPlaceOf(area)
        .filter((callout) => !callout.hidden)
        .forEach((callout) => {
            callout.hidden = true;
            callout.setAttribute("data-hidden-by-navigation-error", "");
        });
    insertAtContentTop(area, message);
    message.scrollIntoView({ block: "nearest" });
}

// Takes down the errors whose area overlaps `area`, and brings back the
// callouts they hid.
function clearNavigationErrors(area) {
    document.querySelectorAll("[data-navigation-error]").forEach((message) => {
        const place = message.closest(LOADING_AREAS);
        if (!overlaps(area, place)) return;
        message.remove();
        calloutsInPlaceOf(place)
            .filter((callout) => callout.hasAttribute("data-hidden-by-navigation-error"))
            .forEach((callout) => {
                callout.hidden = false;
                callout.removeAttribute("data-hidden-by-navigation-error");
            });
    });
}

// abort() fires abort and loadend before it returns, so each navigation is
// ended by the time this is over.
function abortNavigations(doomed) {
    doomed.forEach((navigation) => navigation.xhr.abort());
}

// Something else may replace the area a navigation is waiting on, or only what
// is in it. The response then lands in the element that now holds the area's id,
// which carries the loading state on. With no such element there is nowhere for
// the response to go.
function followArea(navigation) {
    const area = document.getElementById(navigation.areaId);
    if (!area) {
        abortNavigations([navigation]);
        return;
    }
    navigation.detail.target = area;
    if (navigation.loading) markLoading(area);
}

function navigationsOver(area) {
    return [...navigations].filter((other) => overlaps(area, other.detail.target));
}

function startNavigation(navigation, detail) {
    const superseded = navigationsOver(detail.target);
    abortNavigations(superseded);
    clearNavigationErrors(detail.target);
    // htmx forgets a source's request when one of its requests ends, so ending
    // the old one lost the new one.
    if (superseded.some((other) => other.elt === navigation.elt)) {
        htmxInternals().getInternalData(navigation.elt).xhr = detail.xhr;
    }
    navigation.xhr = detail.xhr;
    navigation.detail = detail;
    navigations.add(navigation);
    // Read now, because the swap may take the area out of the page.
    navigation.inPage = detail.target.closest("#main-content") !== null;
    if (navigation.control) markPending(navigation.control);
    // An area that was already loading must not flash back to normal.
    if (superseded.some((other) => other.loading)) {
        showLoading(navigation);
    } else {
        navigation.timer = setTimeout(() => showLoading(navigation), SLOW_REQUEST_DELAY_MS);
    }
    // The request's own event, not an htmx one: htmx fires its ending events
    // on the element that sent the request, and they never reach the document
    // once that element has left the page. loadend follows success, an error
    // status, a dropped connection, a timeout and an abort.
    detail.xhr.addEventListener("abort", () => {
        navigation.aborted = true;
    });
    detail.xhr.addEventListener("loadend", () => endNavigation(navigation));
}

function hasFailed({ fromHistory, detail, xhr }) {
    // htmx reports no failure for the page load of Back or Forward, so the
    // status is all there is.
    if (fromHistory) return xhr.status < 200 || xhr.status >= 400;
    // Status 0 is a dropped connection or a timeout.
    return Boolean(detail.failed) || xhr.status === 0;
}

// Whether something else already tells the user about a failed navigation.
// htmx shows nothing of an error that answers Back or Forward.
function failureIsShown({ fromHistory, detail, xhr }) {
    if (fromHistory) return false;
    return detail.requestConfig.panelErrorShown || xhr.responseText.includes(TOAST_MARKER);
}

function endNavigation(navigation) {
    // The page load of Back or Forward is ended before its swap, and its
    // request's loadend still follows.
    if (!navigations.delete(navigation)) return;
    clearTimeout(navigation.timer);
    if (navigation.control) clearPending(navigation.control);
    clearLoading(navigation);
    if (navigation.aborted) return;
    if (!hasFailed(navigation)) {
        if (navigation.inPage) {
            lastNavigationAt = Math.max(lastNavigationAt, navigation.actionAt);
        }
    } else if (!failureIsShown(navigation)) {
        showNavigationError(navigation);
    }
}

// When each link to a target entry was last clicked.
const targetLinkClicks = new WeakMap();

function targetLinksInFlight(area) {
    return [...area.querySelectorAll("[data-entry-target-link].htmx-request")];
}

// Drops the requests of the links to a target entry under `area`, but for the
// one `kept` sent.
function abortTargetLinks(area, kept = null) {
    targetLinksInFlight(area)
        .filter((link) => link !== kept)
        .forEach((link) => htmx.trigger(link, "htmx:abort"));
}

// Whether the user has acted on `area` since the action behind `navigation`,
// so that its answer would land on something they asked for later. A page load
// after a save is also out of date once a later navigation has landed: the user
// has left the page the save was made on.
function isOutdated(navigation, area) {
    return (
        (navigation.afterSave && navigation.actionAt < lastNavigationAt) ||
        navigationsOver(area).some((other) => other.actionAt > navigation.actionAt) ||
        targetLinksInFlight(area).some(
            (link) => targetLinkClicks.get(link) > navigation.actionAt,
        )
    );
}

// htmx:confirm is the one event that carries what started the request. The
// `etc` object it hands over is the one htmx:beforeSend gets.
document.addEventListener("htmx:confirm", (event) => {
    const { verb, path, target, elt, triggeringEvent, etc } = event.detail;
    if (verb !== "get" || !target?.matches(LOADING_AREAS)) return;
    // htmx starts the page load after a save from <body>, with no event.
    const afterSave =
        !triggeringEvent &&
        elt === document.body &&
        target.id === "main-content" &&
        path === saveFollowUp?.path;
    // "Load older" adds to a list, and it and the link to a target entry have
    // their own loading labels. Polls, event refreshes and lazy loads start
    // from no event or a synthetic one.
    const byUser =
        triggeringEvent?.isTrusted &&
        !elt.matches("[data-entry-stream-older], [data-entry-target-link]");
    if (!afterSave && !byUser) return;
    const navigation = {
        areaId: target.id,
        control: afterSave ? null : pendingControl(triggeringEvent),
        elt,
        path,
        values: formValues(elt),
        // When the user acted, which for a debounced search is when they
        // typed, and for the page load after a save is when they saved, not
        // when the request goes out.
        actionAt: afterSave ? saveFollowUp.actionAt : triggeringEvent.timeStamp,
        afterSave,
        fromHistory: false,
        loading: false,
        aborted: false,
    };
    const inFlight = [...navigations];
    // The last action wins, so a request for an earlier one is dropped. A
    // repeat is dropped here, before htmx queues it to send after the first.
    const repeated = inFlight.some((other) => repeats(navigation, other));
    const dropped = repeated || isOutdated(navigation, target);
    if (dropped) {
        event.preventDefault();
        // No request goes out to close a sheet the repeat was made in, or to
        // tell an entry stream that a search it waits for is over.
        const type = repeated ? "panel-navigation-repeat" : "panel-navigation-dropped";
        elt.dispatchEvent(new CustomEvent(type, { bubbles: true }));
        return;
    }
    // A form sent again with other values replaces its own request, as does
    // one page load after a save another, both coming from <body>. htmx would
    // queue the new one behind the old, or with hx-sync abort the old one
    // before the user has answered an unsaved-changes prompt, unless it
    // forgets the old one here. That one is aborted once the new one is sent.
    if (inFlight.some((other) => other.elt === elt)) {
        htmxInternals().getInternalData(elt).xhr = null;
    }
    etc.panelNavigation = navigation;
});

// The page load after a save comes from <body>, as a table's refresh does, so
// htmx may hold it back until the refresh ends. The user can leave in that time.
document.addEventListener("htmx:beforeRequest", (event) => {
    const { etc, target } = event.detail;
    const navigation = etc?.panelNavigation;
    if (navigation?.afterSave && isOutdated(navigation, target)) event.preventDefault();
});

// Nothing shows before the request is really sent, so a click cancelled at
// htmx:beforeRequest shows nothing.
document.addEventListener("htmx:beforeSend", (event) => {
    const { elt, target, etc, requestConfig } = event.detail;
    const navigation = etc?.panelNavigation;
    const toTarget = elt.hasAttribute("data-entry-target-link");
    // The link to a target entry shows its own progress, so it is no
    // navigation, but the last click still wins. A search, a filter or "Load
    // older" on its way would replace the region the link's answer is for, and a
    // link on its way would push its address over a view asked for since.
    if (toTarget) {
        targetLinkClicks.set(elt, requestConfig.triggeringEvent?.timeStamp ?? performance.now());
        abortNavigations(navigationsOver(target));
        target
            .querySelectorAll("[data-entry-stream-older].htmx-request")
            .forEach((older) => htmx.trigger(older, "htmx:abort"));
    }
    if (toTarget || navigation || elt.hasAttribute("data-entry-stream-older")) {
        if (target) abortTargetLinks(target, elt);
    }
    if (navigation) startNavigation(navigation, event.detail);
});

// A link or button outside the shared dialog that asks for its content shows
// the same pending state as a navigation, until the request ends. The dialog
// opens with the answer, so until then nothing else says it is on its way.
const dialogControls = new Set();

function endDialogControl(control) {
    if (dialogControls.delete(control)) clearPending(control);
}

document.addEventListener("htmx:beforeSend", (event) => {
    const { target, requestConfig, xhr } = event.detail;
    const trigger = requestConfig.triggeringEvent;
    if (target.id !== "app-modal-body" || !trigger?.isTrusted) return;
    const control = pendingControl(trigger);
    if (!control || target.contains(control) || dialogControls.has(control)) return;
    dialogControls.add(control);
    markPending(control);
    xhr.addEventListener("loadend", () => endDialogControl(control));
});

// Back would otherwise show the page with the spinner still turning.
document.addEventListener("htmx:beforeHistorySave", () => {
    dialogControls.forEach(endDialogControl);
});

// A navigation's own swap is left alone: handlers of its htmx:afterSettle still
// compare detail.target with the source to place focus.
document.addEventListener("htmx:afterSwap", (event) => {
    [...navigations]
        .filter((navigation) => navigation.xhr !== event.detail.xhr)
        .forEach(followArea);
});

// A save answered with HX-Location starts a page load. The listeners go on the
// request itself, because its form may have left the page by the time it is
// answered.
document.addEventListener("htmx:beforeSend", (event) => {
    const { xhr, requestConfig } = event.detail;
    if (requestConfig.verb === "get") return;
    const actionAt = requestConfig.triggeringEvent?.timeStamp ?? performance.now();
    // htmx starts the page load from the request's load event, which follows
    // this state and precedes loadend.
    xhr.addEventListener("readystatechange", () => {
        if (xhr.readyState !== XMLHttpRequest.DONE) return;
        const header = xhr.getResponseHeader("HX-Location");
        if (!header) return;
        // A path, or JSON naming one, as htmx reads it.
        const path = header.startsWith("{") ? JSON.parse(header).path : header;
        saveFollowUp = { path, actionAt };
    });
    xhr.addEventListener("loadend", () => {
        saveFollowUp = null;
    });
});

// htmx leaves a modified click to the browser on a boosted link only, so on any
// other link it would load here what the user asked to open elsewhere. Stopped
// in the capture phase, the click never reaches htmx's listener on the link and
// the browser follows the href.
document.addEventListener(
    "click",
    (event) => {
        if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) return;
        const link = event.target.closest("a[href]");
        if (!link?.hasAttribute("hx-get")) return;
        const target = htmxInternals().getTarget(link);
        if (target?.matches(`${LOADING_AREAS}, #quick-view-body`)) event.stopPropagation();
    },
    true,
);

// Back and Forward leave the page that every navigation in flight was for, and
// every link to a target entry, whose late answer would push its address over
// the page arrived at. This listener is added before htmx's, so they are over before htmx asks for
// the earlier page. Going back over a sheet's history entry, by Back or by
// closing the sheet, leaves no page.
window.addEventListener("popstate", (event) => {
    const closedSheet = sheetWithHistoryEntry !== null;
    sheetWithHistoryEntry = null;
    // Only a modal sheet: a breakpoint flip may have docked the panel already.
    document.querySelector("dialog.side-panel-dialog:modal")?.close();
    if (closedSheet) {
        // The page under the sheet's entry is still showing. htmx would fetch
        // it again and wipe a navigation that is on its way.
        event.stopImmediatePropagation();
        return;
    }
    // htmx loads a page only for an entry it marked. Any other, such as one a
    // closed sheet left ahead or a #fragment, keeps this page showing.
    if (!event.state?.htmx) return;
    lastNavigationAt = performance.now();
    abortNavigations([...navigations]);
    abortTargetLinks(document);
});

// An entry htmx pushes or takes over is a page's, so closing a sheet that is
// still open must not go back over it.
["htmx:pushedIntoHistory", "htmx:replacedInHistory"].forEach((type) => {
    document.addEventListener(type, () => {
        sheetWithHistoryEntry = null;
    });
});

// With its history cache off, htmx fetches the whole page on Back or Forward,
// outside htmx:confirm and htmx:beforeSend. That load is a navigation too.
document.addEventListener("htmx:historyCacheMiss", (event) => {
    const page = document.getElementById("main-content");
    if (!page) return;
    // htmx swaps the whole body and names no target; what the user waits for
    // is the page.
    event.detail.target = page;
    const navigation = {
        areaId: page.id,
        control: null,
        elt: null,
        path: event.detail.path,
        values: null,
        actionAt: performance.now(),
        afterSave: false,
        fromHistory: true,
        loading: false,
        aborted: false,
    };
    startNavigation(navigation, event.detail);
});

// Ended before the swap, so nothing that runs during it takes the new page for
// one still loading.
document.addEventListener("htmx:historyCacheMissLoad", (event) => {
    [...navigations]
        .filter((navigation) => navigation.xhr === event.detail.xhr)
        .forEach(endNavigation);
});

document.addEventListener("alpine:init", () => {
    // Unified side panel (shell/navigation.html).
    //
    // One <dialog> drives every sidebar in the app (learner course TOC,
    // educator nav, panel_framework nav). The presentation differs per consumer
    // (bottom-sheet vs side-drawer, set via a data attribute) but the mechanism
    // is identical:
    //
    //   - Desktop (lg+): the dialog is opened NON-modally with dialog.show() so
    //     it renders in-flow as a persistent docked column (no inertness, no
    //     scrim) and coexists with the page. Open/closed state persists to
    //     localStorage under data-storage-key (preserving the existing keys).
    //   - Below lg: the dialog is opened with dialog.showModal() so it becomes a
    //     modal overlay with a scrim, an inert background, a focus trap, and
    //     Escape-to-close — all native to <dialog>. showModal() does NOT push a
    //     history entry, so device/browser Back is wired manually (pushState on
    //     open, popstate to close).
    //
    // aria-expanded on the toggle is bound to `open`; the dialog's native
    // "close" event syncs it back and returns focus to the toggle.
    Alpine.data("sidePanel", () => ({
        open: false,
        // Never true here. The shared dialog footer and close button bind
        // `disabled` to `running`, and the CSP build throws on a name no
        // scope declares, so every host those components render in owns one.
        running: false,
        isMobile: false,
        // Declared here (not just assigned in init()) so each instance owns
        // its own property from the start. Alpine's merge-proxy `set` trap
        // for a nested x-data scope falls back to the nearest ANCESTOR scope
        // that already owns a same-named property when the instance's own
        // scope does not yet have one. A page with a nested sidePanel (e.g.
        // the sidebar wrapping a table's mobile filter/sort sheet) would
        // otherwise have the inner instance's `this.dialog = ...` in init()
        // silently overwrite the outer instance's `dialog`, once the outer
        // instance (which initialises first) had already created that
        // property on itself.
        dialog: null,
        _storageKey: "sidebar",
        _desktopLock: false,
        _mobileOnly: false,
        _mq: null,
        _mqHandler: null,
        _closingForHtmxNav: false,
        _refocusAfterHtmxNav: false,
        _afterSwapHandler: null,
        _bottomGapHandler: null,
        _bottomGapObserver: null,
        triggerEl: null,
        init() {
            // Only this panel's own dialog, never an enclosing panel's. $refs
            // resolves up through ancestor scopes, so a nested panel whose
            // sheet is not rendered (a table toolbar with sort options and no
            // filters) would otherwise adopt the navigation dialog, close it
            // at a breakpoint flip and, being mobile-only, never dock it back.
            // A panel with no dialog of its own has nothing to control.
            this.dialog =
                [...this.$el.querySelectorAll("dialog.side-panel-dialog")].find(
                    (dialog) => dialog.closest("[x-data='sidePanel']") === this.$el,
                ) || null;
            if (!this.dialog) return;
            this._storageKey = this.$el.dataset.storageKey || "sidebar";
            // Player TOC locks the panel open on desktop (no close control).
            this._desktopLock = this.$el.dataset.desktopLock === "true";
            // A mobile-only panel (a table's filter & sort sheet) never docks.
            this._mobileOnly = this.$el.dataset.mobileOnly === "true";
            this._mq = window.matchMedia("(min-width: 1024px)");
            this.isMobile = !this._mq.matches;

            this._captureSidebarTop();
            if (!this._mobileOnly) this._watchSidebarBottom();

            // Single point every dismiss route (Escape, scrim, programmatic,
            // Back) funnels through. Unwind the sheet's history entry here if
            // it is still on top: after Back, or a navigation's own entry, it
            // is not.
            // The close event is queued, not synchronous: a breakpoint flip
            // closes the modal sheet and re-shows the panel docked before
            // this runs, so `open` is read back off the dialog rather than
            // assumed false, or the docked panel would be recorded closed.
            // A sheet closed for an htmx navigation leaves the toggle alone:
            // it sits in the content the response is about to swap out, so
            // focus goes to the new content once the swap lands instead.
            this.dialog.addEventListener("close", () => {
                this.open = this.dialog.open;
                if (this._closingForHtmxNav) {
                    this._refocusAfterHtmxNav = true;
                } else if (this.triggerEl) {
                    this.triggerEl.focus();
                }
                if (sheetWithHistoryEntry === this.dialog) {
                    // A sheet closed for a navigation leaves its entry.
                    if (this._closingForHtmxNav) sheetWithHistoryEntry = null;
                    else history.back();
                }
                this._closingForHtmxNav = false;
            });
            this.dialog.addEventListener("click", (event) => {
                if (!this.isMobile) return;
                // A click on the dialog element itself (the modal backdrop) closes.
                if (event.target === this.dialog) {
                    this.close();
                    return;
                }
                // A tap on a navigation link inside the sheet: opening the sheet
                // pushed a history entry (so Back dismisses it). If we let the
                // link navigate normally, that entry would stack under the
                // destination and Back from there would replay a phantom
                // "sheet open" view of the page we just left. Replace the pushed
                // entry with the destination instead, so Back goes to the page
                // the learner actually came from. Plain left-clicks only —
                // modified / non-default-target clicks keep native behaviour.
                // Links htmx handles are left to htmx: the htmx:beforeRequest
                // listener below closes the sheet for them, and a replace here
                // would reload the page over the swap htmx already started.
                const link = event.target.closest("a[href]");
                if (
                    !link ||
                    link.closest("[hx-get], [hx-post], [hx-boost='true']") ||
                    event.button !== 0 ||
                    event.metaKey ||
                    event.ctrlKey ||
                    event.shiftKey ||
                    event.altKey ||
                    (link.target && link.target !== "_self")
                ) {
                    return;
                }
                event.preventDefault();
                window.location.replace(link.href);
            });

            // A control inside the sheet that navigates over htmx rather than
            // by link (the scope switcher's option buttons) never
            // reaches the link branch above, so nothing else dismisses the
            // sheet and it is left covering the content it just loaded.
            // Closing as the request goes out also means the page htmx caches
            // for Back is snapshotted with the sheet already shut.
            //
            // The history entry pushed on open is deliberately left in place.
            // htmx stamps the current entry as its own and caches the outgoing
            // page against it immediately before pushing the new URL, and that
            // entry is what makes Back restore this page. Unwinding it first
            // (history.back() is asynchronous and races the URL the response
            // pushes) or collapsing htmx's push into a replace (which discards
            // the entry htmx just anchored its snapshot to) both end with Back
            // showing a URL the content no longer matches.
            this.dialog.addEventListener("htmx:beforeRequest", (event) => {
                // A menu count polls from inside the sheet with no tap.
                if (!event.detail.requestConfig.triggeringEvent?.isTrusted) return;
                if (!this.isMobile || !this.dialog.open) return;
                this._closingForHtmxNav = true;
                this.close();
            });

            // A repeat of the navigation in flight sends no request, so the
            // sheet it was made in is closed here. The docked panel stays.
            this.dialog.addEventListener("panel-navigation-repeat", () => {
                if (this.isMobile && this.dialog.open) this.close();
            });

            // The browser hands focus back to the toggle as the sheet closes,
            // and the swap then detaches that toggle, dropping focus to
            // <body>. Only then is the new content claimed. Focus that some
            // other handler has already placed (a table's own region focus
            // after a sort from its sheet) is left where it is.
            this._afterSwapHandler = () => {
                if (!this._refocusAfterHtmxNav) return;
                this._refocusAfterHtmxNav = false;
                const active = document.activeElement;
                if (active && active !== document.body && active.isConnected) return;
                const main = document.getElementById("main-content");
                if (main) main.focus();
            };
            document.addEventListener("htmx:afterSwap", this._afterSwapHandler);

            // On desktop, default to the persisted state (open if never set);
            // when locked (player TOC) always open and ignore stored state.
            // On mobile, always start collapsed. A mobile-only panel (a
            // table's filter & sort sheet) never opens as a docked panel.
            if (!this.isMobile) this._restoreDesktopState();

            this._mqHandler = (e) => {
                const wasMobile = this.isMobile;
                this.isMobile = !e.matches;
                if (wasMobile === this.isMobile) return;
                // The header's own height is responsive (shorter below the
                // `sm` breakpoint, which this app's 1024px lg cutoff always
                // sits above), so --sidebar-top — set once from it in init()
                // — goes stale across a resize that crosses this
                // breakpoint without a reload. Recapture it here, by which
                // point the header has already re-rendered at its new width.
                this._captureSidebarTop();
                // Reset to the correct mode for the new breakpoint.
                if (this.dialog.open) this.dialog.close();
                this.open = false;
                if (!this.isMobile) this._dockOnceNoModalIsOpen();
            };
            this._mq.addEventListener("change", this._mqHandler);
        },
        // Position the docked panel below the header bar (consumed by the
        // CSS var on the dialog).
        // Document offset, not viewport offset: a reload restores the scroll
        // position before init() runs, and the viewport offset would then be
        // short by the scroll distance and inflate the dialog's height to the
        // whole page.
        _captureSidebarTop() {
            const top = this.$el.getBoundingClientRect().top + window.scrollY;
            this.$el.style.setProperty("--sidebar-top", top + "px");
        },
        // Keep --sidebar-bottom-gap at how far the grid's bottom sits above
        // the viewport's, so the docked panel shrinks as a footer scrolls
        // into view instead of being pushed up under the header. A grid
        // that fits below --sidebar-top needs no gap, since the panel's 100%
        // cap already ends it with its row; leaving it at 0 there means a
        // short page whose content is still loading never shrinks the panel
        // and scrolls its body. Content that loads after init moves the
        // grid's bottom without a scroll or resize, so a resize of the grid
        // or the page syncs at once, before paint.
        _watchSidebarBottom() {
            const grid = this.dialog.parentElement;
            let queued = false;
            const sync = () => {
                queued = false;
                const rect = grid.getBoundingClientRect();
                const top =
                    parseFloat(getComputedStyle(this.$el).getPropertyValue("--sidebar-top")) || 0;
                const gap =
                    rect.height > window.innerHeight - top
                        ? Math.max(0, window.innerHeight - rect.bottom)
                        : 0;
                this.$el.style.setProperty("--sidebar-bottom-gap", gap + "px");
            };
            this._bottomGapHandler = () => {
                if (queued) return;
                queued = true;
                requestAnimationFrame(sync);
            };
            window.addEventListener("scroll", this._bottomGapHandler, { passive: true });
            window.addEventListener("resize", this._bottomGapHandler);
            this._bottomGapObserver = new ResizeObserver(sync);
            this._bottomGapObserver.observe(grid);
            this._bottomGapObserver.observe(document.documentElement);
            sync();
        },
        destroy() {
            // Only its own: a table toolbar's sidePanel is destroyed on every
            // region swap, whichever sheet is open.
            if (this.dialog && sheetWithHistoryEntry === this.dialog) {
                sheetWithHistoryEntry = null;
            }
            if (this._bottomGapHandler) {
                window.removeEventListener("scroll", this._bottomGapHandler);
                window.removeEventListener("resize", this._bottomGapHandler);
                this._bottomGapObserver.disconnect();
            }
            if (this._mq && this._mqHandler) {
                this._mq.removeEventListener("change", this._mqHandler);
            }
            if (this._afterSwapHandler) {
                document.removeEventListener("htmx:afterSwap", this._afterSwapHandler);
            }
        },
        _restoreDesktopState() {
            if (this._mobileOnly) return;
            if (this._desktopLock) {
                this._setDesktopOpen(true);
                return;
            }
            const stored = localStorage.getItem(this._storageKey);
            this._setDesktopOpen(stored === null ? true : stored === "true");
        },
        // Every dialog that is shown gets a close watcher, and Escape goes to
        // the newest one. Docking the panel with show() while another
        // dialog is open modally would put the panel's watcher on top, and a
        // non-modal dialog ignores Escape, so the modal could no longer be
        // closed from the keyboard. The page behind a modal is inert anyway,
        // so the panel docks as soon as that modal closes instead.
        _dockOnceNoModalIsOpen() {
            const modal = document.querySelector("dialog:modal");
            if (!modal) {
                this._restoreDesktopState();
                return;
            }
            modal.addEventListener(
                "close",
                () => {
                    if (!this.isMobile && !this.dialog.open) this._restoreDesktopState();
                },
                { once: true },
            );
        },
        _setDesktopOpen(value) {
            this.open = value;
            if (value && !this.dialog.open) {
                const focusedBefore = document.activeElement;
                this.dialog.show();
                this._releaseStolenFocus(focusedBefore);
            } else if (!value && this.dialog.open) {
                this.dialog.close();
            }
        },
        // show() runs the dialog focusing steps, which focus the panel's
        // first control, so a page load would otherwise start keyboard
        // navigation inside the sidebar and the first Tab would skip the
        // site header. Blurring is not enough: the browser's sequential
        // focus starting point stays where focus last was. Focusing <body>
        // (briefly focusable) puts the starting point back at the top of the
        // document, so the first Tab lands on the first control in the page.
        // Focus the reader had already placed somewhere is left alone.
        _releaseStolenFocus(focusedBefore) {
            const active = document.activeElement;
            if (!active || !this.dialog.contains(active)) return;
            if (focusedBefore && focusedBefore !== document.body) {
                focusedBefore.focus({ preventScroll: true });
                return;
            }
            const body = document.body;
            const hadTabindex = body.hasAttribute("tabindex");
            if (!hadTabindex) body.setAttribute("tabindex", "-1");
            body.focus({ preventScroll: true });
            if (!hadTabindex) body.removeAttribute("tabindex");
        },
        toggle(event) {
            if (!this.dialog) return;
            this.triggerEl = (event && event.currentTarget) || null;
            if (this.isMobile) {
                if (this.dialog.open) {
                    this.close();
                } else {
                    this.open = true;
                    this.dialog.showModal();
                    // showModal() pushes no history entry; add one so Back
                    // dismisses the sheet instead of navigating the page.
                    history.pushState({ flsSidePanel: true }, "");
                    sheetWithHistoryEntry = this.dialog;
                }
            } else {
                if (this._desktopLock) return;
                this._setDesktopOpen(!this.open);
                localStorage.setItem(this._storageKey, this.open);
            }
        },
        close() {
            if (!this.dialog) return;
            if (this.dialog.open) this.dialog.close();
            this.open = false;
            if (!this.isMobile) {
                localStorage.setItem(this._storageKey, false);
            }
        },
        // The name the shared close control calls. A side panel holds no
        // unsaved input to guard, so it closes straight away.
        requestClose() {
            this.close();
        },
    }));

    // Polls its own hx-get while the tab is visible (a menu count, a header badge).
    // After the session ends it drops the response and stops, whichever of its
    // triggers (load, timer, refresh event) made the request.
    Alpine.data("refreshTimer", () => {
        let poller = null;
        let guard = null;
        return {
            init() {
                const el = this.$el;
                poller = visibilityPoller(
                    Number(el.dataset.pollSeconds),
                    this.$refs.target || el,
                );
                guard = stopPollOnSessionEnd(el, {
                    isOwn: (event) => event.detail.elt === el,
                    requestedPath: () => el.getAttribute("hx-get"),
                    onEnded: () => poller.destroy(),
                });
            },
            destroy() {
                guard.destroy();
                poller.destroy();
            },
        };
    });
});
