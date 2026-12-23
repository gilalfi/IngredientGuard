# Screenshots: Windows capture guide

`README.md` has four commented-out image slots. Capture them from a live VS Code **Extension Development
Host**, save them here with the exact names below, then ask the agent to enable them (last section).

| File | Shows |
|---|---|
| `docs/images/dashboard.png` | Dashboard for the cookie sample: grade E 32/100, expanded *Added sugars* row, ingredient table |
| `docs/images/dashboard-alert.png` | Red **HIGH** "Short list dominated by added sugar and refined/palm fat" badge |
| `docs/images/hover.png` | Hover card over `palm oil` with the Problems panel visible |
| `docs/images/hover-unmatched.png` | Hover card over `sorbitol` showing UNMATCHED / "not guessed" |

## 0. One-time setup

1. In a terminal: `cd IngredientGuard\extension`, then `npm install` and `npm run compile`.
2. In VS Code: **File → Open Folder… → `IngredientGuard\extension`**, then press **F5**.
   A second window, **[Extension Development Host]**, opens on `data\samples\products\`.
3. In that window, make the shots look clean:
   - Theme: **Ctrl+K Ctrl+T → Dark Modern** (or Light Modern; use the same one for all four).
   - Maximize the window, and press **Ctrl+=** once for crisper text.
   - Close the left sidebar with **Ctrl+B** so the editor and panel have room.
4. If a "Python interpreter not found" error appears, open **Ctrl+,**, search `ingredientGuard.pythonPath`
   and set it to `…\IngredientGuard\.venv\Scripts\python.exe`.

## How to capture and save on Windows

- **Quick snip (dashboards):** press **Win + Shift + S**, choose **Rectangular snip** (or **Window snip**),
  and drag around the area. The image goes to the clipboard, and a notification appears at the bottom
  right. Click it to open **Snip & Sketch** (Windows 11: **Snipping Tool**), press **Ctrl+S**, and save
  as PNG into `IngredientGuard\docs\images\` with the exact file name.
  If you missed the notification, open Snip & Sketch from Start and paste with **Ctrl+V**, then **Ctrl+S**.
- **Delayed snip (hovers):** pressing keys can close a VS Code hover. Open **Snip & Sketch** from Start →
  click the arrow next to **New** → **Snip in 10 seconds**. Within those 10 seconds, move the mouse over
  the word and keep it still until the hover card appears. When the screen dims, drag a rectangle around
  the card and the code. Save with **Ctrl+S** as above.
  (Windows 11 Snipping Tool: click the **clock icon → 10 seconds**, then **New**.)
- Keep personal paths or account names out of the frame. The window title should show only `products`.

## 1. `dashboard.png`

1. In the Development Host Explorer (Ctrl+Shift+E), open **`choco-sandwich-cookies.json`**.
2. **Ctrl+Shift+P** → type `IngredientGuard: Analyze Ingredients` → **Enter**.
3. The **IngredientGuard: E (32)** panel opens beside the editor. Click the **Added sugars** row to expand it.
4. Quick snip (Window or Rectangle) around the panel: the grade badge **E 32/100**, the chips, the expanded
   breakdown and the top of the ingredient table.
5. Save as **`IngredientGuard\docs\images\dashboard.png`**.

## 2. `dashboard-alert.png`

1. **Ctrl+N** (new untitled file) → type `sugar, palm oil, citric acid` → **Ctrl+A** to select it.
2. **Ctrl+Shift+P** → `IngredientGuard: Analyze Ingredients`.
3. The panel shows grade **E 34/100** with the red **HIGH · Short list dominated by added sugar and
   refined/palm fat** badge directly under the header.
4. Quick snip around the header, badge and breakdown.
5. Save as **`IngredientGuard\docs\images\dashboard-alert.png`**. Close the untitled tab without saving.

## 3. `hover.png`

1. Open **`hazelnut-cocoa-spread.json`** and press **Ctrl+S** once so diagnostics are fresh.
2. Open the Problems panel with **Ctrl+Shift+M** so IngredientGuard entries are visible at the bottom.
3. Start a **delayed snip (10 s)**, then hover the words **`palm oil`** inside `"ingredients_text_en"`.
4. The card shows `MATCHED (exact · 100%)`, `palm oil → palm oil (ig:palm-oil)`, `NOVA 2`, the flags and
   the estimated share. Capture the card, the JSON line and the Problems panel.
5. Save as **`IngredientGuard\docs\images\hover.png`**.

## 4. `hover-unmatched.png`

1. Open **`chewy-granola-bar.md`** and press **Ctrl+S** once.
2. Start a **delayed snip (10 s)**, then hover **`sorbitol`** inside the ```` ```ingredients ```` block
   (an Info squiggle marks it).
3. The card shows `UNMATCHED`, "…is not in the dataset. It was **not** guessed…" and the nearest candidates
   marked *not applied*. Capture the card and the surrounding lines.
4. Save as **`IngredientGuard\docs\images\hover-unmatched.png`**.

## 5. Check and hand off

```powershell
cd IngredientGuard
dir docs\images\*.png      # expect exactly: dashboard.png, dashboard-alert.png, hover.png, hover-unmatched.png
```

Aim for PNG files about 1200–1800 px wide and under ~500 KB each (`tools/prepush_check.py` rejects files over 1 MB).

Then tell the agent: **"Screenshots saved in docs/images — uncomment the README image slots, commit and push."**
