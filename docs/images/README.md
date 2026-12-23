# Screenshot slots

The main README references these files. Capture them from the Extension Development Host (see
`docs/manual-verification.md`), save them here as PNG at 2x scale (~1600 px wide), then uncomment the
matching `<img>` lines in `README.md`.

| File | What to capture |
|---|---|
| `dashboard.png` | Webview for `choco-sandwich-cookies.json`: grade badge, alert area, expanded *Added sugars* breakdown row, top of the ingredient table |
| `dashboard-alert.png` | Webview for a selection of `sugar, palm oil, citric acid`, showing the red HIGH *sugar + fat* badge |
| `hover.png` | Hover card over `palm oil` in `hazelnut-cocoa-spread.json`, with the Problems panel visible below |
| `hover-unmatched.png` | Hover card over `sorbitol` in `chewy-granola-bar.md`, showing UNMATCHED and "not applied" candidates |
| `hebrew.png` *(optional)* | Dashboard for a Hebrew label, showing right-to-left rows and `label language: en+he` |

Avoid personal file paths or account names in the captured window title.
