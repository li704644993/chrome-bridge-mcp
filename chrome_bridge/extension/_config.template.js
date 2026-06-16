// chrome-bridge-mcp config bootstrap.
//
// The CLI generates a runtime `config.js` next to this file at first launch.
// It contains a single line `const TID = '__cbm_<6 hex>';` — the random id is
// what the content script listens for via MutationObserver, so do NOT commit
// the generated file (already excluded by .gitignore).
//
// If config.js is missing the content script will not load. Run any
// `chrome-bridge-mcp` command once (or `chrome-bridge-mcp where-extension`)
// to generate it, then reload the extension in chrome://extensions.

// Placeholder so a fresh checkout still type-checks; never used at runtime.
const TID = '__CBM_PLACEHOLDER__';
