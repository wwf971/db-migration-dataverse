// What the window gives its pages before any of their scripts runs (doc/dmt_impl_rust.md#the-window): the
// same window.dmtApp the preload of the Electron app gives (app/electron/preload.js), over the commands of
// this window, with the same functions and the same answers ({ code, message, data }); and, in the main
// window of Windows and Linux, the buttons of the window drawn over the right end of the header line, as
// Electron draws them there (titleBarOverlay of app/electron/main.js: its height, its colors, its symbols).
// The pages are not changed for the window. main.rs puts DMT_WINDOW_INIT before this: { platform, target,
// window } (the label: main or splash).
(function () {
  'use strict';
  if (window.dmtApp) return;
  var init = window.DMT_WINDOW_INIT || {};
  var invoke = function (command, arg) { return window.__TAURI_INTERNALS__.invoke(command, arg || {}); };
  // what the window says without being asked: main.rs calls window.__dmtAppEvent(name, value)
  var listenerByName = {};
  var on = function (name, listener) {
    (listenerByName[name] = listenerByName[name] || []).push(listener);
    return function () {
      var list = listenerByName[name] || [];
      var at = list.indexOf(listener);
      if (at >= 0) list.splice(at, 1);
    };
  };
  Object.defineProperty(window, '__dmtAppEvent', {
    value: function (name, value) {
      (listenerByName[name] || []).slice().forEach(function (listener) {
        try { listener(value); } catch (error) { console.error(error); }
      });
    },
  });
  // a command that failed in a way of its own is answered in the one shape too
  var answerOf = function (promise) {
    return promise.catch(function (error) { return { code: -1, message: String((error && error.message) || error), data: null }; });
  };

  window.dmtApp = Object.freeze({
    platform: init.platform || '',
    target: init.target || '',
    backend: function () { return answerOf(invoke('dmt_backend')); },
    status: function () { return answerOf(invoke('dmt_status')); },
    onStatus: function (listener) { return on('status', listener); },
    ready: function () { invoke('dmt_ready'); },
    folderPick: function (option) { return answerOf(invoke('dmt_folder_pick', { option: option || {} })); },
    onWindowBounds: function (listener) { return on('window-bounds', listener); },
    onFlush: function (listener) {
      return on('flush', function (last) {
        Promise.resolve()
          .then(function () { return listener(last); })
          .catch(function () {})
          .then(function () { invoke('dmt_flushed'); });
      });
    },
    pathOpen: function (target) { return answerOf(invoke('dmt_path_open', { target: String(target) })); },
    // a file dropped on the window: the page reads its content, as in a browser (the window does not
    // say where a dropped file lies on the disk yet: doc/dmt_impl_rust.md#the-window)
    pathOfFile: function () { return ''; },
    fileOpenPick: function (option) { return answerOf(invoke('dmt_file_open_pick', { option: option || {} })); },
    fileSavePick: function (option) { return answerOf(invoke('dmt_file_save_pick', { option: option || {} })); },
  });

  var windowDo = function (action) { return invoke('dmt_window', { action: action }); };

  // ---------- moving the window by its header line

  // A part of the page marked -webkit-app-region: drag moves the window (view/window-chrome.js: DRAG,
  // NO_DRAG), as in Electron. WebView2 does it itself (wry turns its non-client regions on), and then never
  // tells the page of a press there; a press the page is told of in such a part is moved here: a WebView2
  // too old for it, WebKit of macOS. Where the style is not known (WebKit), the line at the top of the page
  // moves the window, but for what a person clicks in it
  var HEADER_HEIGHT = 40;
  var isRegionKnown = !!(window.CSS && (CSS.supports('-webkit-app-region', 'drag') || CSS.supports('app-region', 'drag')));
  var CONTROL = 'button, a, input, select, textarea, label, [role="button"], [role="tab"], [role="radio"], [role="menuitem"], [role="combobox"], [role="switch"], [role="checkbox"], [role="slider"], [contenteditable="true"], #dmt-caption';
  var regionOf = function (element, event) {
    if (isRegionKnown) {
      for (var one = element; one && one.nodeType === 1; one = one.parentElement) {
        var style = getComputedStyle(one);
        var region = style.getPropertyValue('-webkit-app-region') || style.getPropertyValue('app-region');
        if (region === 'drag' || region === 'no-drag') return region;
      }
      return '';
    }
    if (init.window === 'splash') return 'drag';
    if (event.clientY >= HEADER_HEIGHT) return '';
    return element.closest && element.closest(CONTROL) ? 'no-drag' : 'drag';
  };
  window.addEventListener('mousedown', function (event) {
    if (event.button !== 0 || !(event.target instanceof Element)) return;
    if (regionOf(event.target, event) !== 'drag') return;
    event.preventDefault();
    if (event.detail === 2 && init.window === 'main') windowDo('maximize-toggle');
    else windowDo('drag');
  }, true);

  // ---------- the buttons of the window (Windows, Linux)

  if (init.window !== 'main' || init.platform === 'darwin') return;
  // the room view/window-chrome.js leaves at the right end of the header line (PAD_RIGHT): 140px
  var STYLE = [
    ':root { --dmt-caption-back: #ebebeb; --dmt-caption-symbol: #0a0a0a; --dmt-caption-hover: rgba(10, 10, 10, 0.1); --dmt-caption-press: rgba(10, 10, 10, 0.2); }',
    '@media (prefers-color-scheme: dark) { :root { --dmt-caption-back: #0d0d0d; --dmt-caption-symbol: #ebebeb; --dmt-caption-hover: rgba(235, 235, 235, 0.1); --dmt-caption-press: rgba(235, 235, 235, 0.2); } }',
    '#dmt-caption { position: fixed; top: 0; right: 0; z-index: 2147483647; display: flex; height: ' + HEADER_HEIGHT + 'px; background: var(--dmt-caption-back); -webkit-app-region: no-drag; app-region: no-drag; user-select: none; }',
    '#dmt-caption button { all: unset; box-sizing: border-box; width: 46px; height: 100%; display: flex; align-items: center; justify-content: center; color: var(--dmt-caption-symbol); }',
    '#dmt-caption button svg { width: 10px; height: 10px; display: block; overflow: visible; shape-rendering: crispEdges; }',
    '#dmt-caption button:hover { background: var(--dmt-caption-hover); }',
    '#dmt-caption button:active { background: var(--dmt-caption-press); }',
    '#dmt-caption button[data-action="close"]:hover { background: #e81123; color: #ffffff; }',
    '#dmt-caption button[data-action="close"]:active { background: #f1707a; color: #ffffff; }',
    '#dmt-caption.is-inactive button:not(:hover) svg { opacity: 0.45; }',
  ].join('\n');
  var SYMBOL = {
    minimize: '<path d="M0 5.5H10" stroke="currentColor" stroke-width="1" fill="none"/>',
    maximize: '<rect x="0.5" y="0.5" width="9" height="9" stroke="currentColor" stroke-width="1" fill="none"/>',
    restore: '<path d="M2.5 2.5V0.5H9.5V7.5H7.5M0.5 2.5H7.5V9.5H0.5Z" stroke="currentColor" stroke-width="1" fill="none"/>',
    close: '<path d="M0 0L10 10M10 0L0 10" stroke="currentColor" stroke-width="1" fill="none" shape-rendering="geometricPrecision"/>',
  };
  var LABEL = { minimize: 'Minimize', maximize: 'Maximize', restore: 'Restore', close: 'Close' };
  var DO = { minimize: 'minimize', maximize: 'maximize-toggle', restore: 'maximize-toggle', close: 'close' };
  var bar = null;
  var buttonOf = function (action) {
    var button = document.createElement('button');
    button.type = 'button';
    button.tabIndex = -1;
    button.dataset.action = action;
    button.setAttribute('aria-label', LABEL[action]);
    button.innerHTML = '<svg viewBox="0 0 10 10" aria-hidden="true">' + SYMBOL[action] + '</svg>';
    button.addEventListener('mousedown', function (event) { event.stopPropagation(); });
    button.addEventListener('click', function (event) {
      event.preventDefault();
      windowDo(DO[button.dataset.action]);
    });
    return button;
  };
  var stateShow = function (state) {
    if (!bar || !state) return;
    var button = bar.querySelector('[data-action="maximize"], [data-action="restore"]');
    var action = state.isMaximized ? 'restore' : 'maximize';
    if (button && button.dataset.action !== action) {
      button.dataset.action = action;
      button.setAttribute('aria-label', LABEL[action]);
      button.innerHTML = '<svg viewBox="0 0 10 10" aria-hidden="true">' + SYMBOL[action] + '</svg>';
    }
    bar.classList.toggle('is-inactive', state.isFocused === false);
  };
  var barMake = function () {
    if (bar || !document.body) return;
    var style = document.createElement('style');
    style.textContent = STYLE;
    document.head.appendChild(style);
    bar = document.createElement('div');
    bar.id = 'dmt-caption';
    bar.setAttribute('role', 'group');
    bar.setAttribute('aria-label', 'Window');
    bar.appendChild(buttonOf('minimize'));
    bar.appendChild(buttonOf('maximize'));
    bar.appendChild(buttonOf('close'));
    document.body.appendChild(bar);
    windowDo('state').then(stateShow, function () {});
  };
  on('window-state', stateShow);
  if (document.body) barMake();
  else document.addEventListener('DOMContentLoaded', barMake);
})();
