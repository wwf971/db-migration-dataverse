// The line at the top of the window (doc/dmt_impl_ui.md#the-header-line): the window has no title bar of
// the system, so a line of the page is what drags it, and leaves the room of the window's buttons free
// (drawn over its right end on Windows, at its left end on macOS). The header line is one; a view as
// large as the window (a viewport of scenes opened out: diagram/DiagramHost.jsx) has one of its own.
// electron/main.js draws the buttons of the window at this height, in the colors of the line
export const HEADER_HEIGHT = 40;
export const DRAG = { WebkitAppRegion: 'drag' };
export const NO_DRAG = { WebkitAppRegion: 'no-drag' };
const platform = typeof window === 'undefined' ? '' : window.dmtApp?.platform ?? '';
// the room of the buttons of the window: the system says it (titlebar-area), with a floor where it should
export const PAD_LEFT = platform === 'darwin' ? '78px' : '10px';
export const PAD_RIGHT = `max(${platform && platform !== 'darwin' ? '140px' : '8px'}, calc(100vw - env(titlebar-area-x, 0px) - env(titlebar-area-width, 100vw) + 4px))`;
