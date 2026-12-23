# Screenshots: Windows capture guide

The main `README.md` shows the five screenshots below. Hover cards are shown in the README as their exact text
(generated from `extension/src/hoverText.ts`) instead of images; capturing them is optional (§5–6).

| File | Sample | Shows | Status |
|---|---|---|---|
| `dashboard.png` | `choco-sandwich-cookies.json` | Grade E 32/100, chips, score breakdown, top of the ingredient table | ✅ in README |
| `dashboard-alert.png` | `hebrew-hazelnut-cocoa-spread.ingredients` | Red **HIGH** sugar + palm-fat badge, grade D 42, Hebrew RTL rows | ✅ in README |
| `dashboard-hebrew.png` | `hebrew-whole-wheat-crackers.ingredients` | Grade A 100, whole-food bonus, Hebrew locale synonyms | ✅ in README |
| `ingredient-table.png` | `choco-sandwich-cookies.json` | Scrolled table: nested groups, `CLASS` rows, E-numbers, flags | ✅ in README |
| `alternatives.png` | `hazelnut-cocoa-spread.json` | Bottom of the panel: *Cleaner choices*, catalog products, fingerprint footer | ✅ in README |
| `hover.png` | `hazelnut-cocoa-spread.json` | Hover card over `palm oil` with the Problems panel visible | optional (text in README) |
| `hover-unmatched.png` | `chewy-granola-bar.md` | Hover card over `sorbitol` showing UNMATCHED / "not guessed" | optional (text in README) |

**File names:** use lowercase `.png` with no spaces, exactly as listed. Windows ignores case, but GitHub and the
VS Code Marketplace do not: `dashboard.PNG` shows up as a broken image when the README asks for `dashboard.png`.

## 0. One-time setup

1. In a terminal: `cd IngredientGuard\extension`, then `npm install` and `npm run compile`.
2. In VS Code: **File → Open Folder… → `IngredientGuard\extension`**, then press **F5**.
   A second window, **[Extension Development Host]**, opens on `data\samples\products\`.
3. In that window, make the shots look clean:
   - Theme: **Ctrl+K Ctrl+T → Dark Modern** (the existing shots use it).
   - Maximize the window, and press **Ctrl+=** once for crisper text.
   - Close the left sidebar with **Ctrl+B** so the editor and panel have room.
4. If a "Python interpreter not found" error appears, open **Ctrl+,**, search `ingredientGuard.pythonPath`
   and set it to the full path of your `python.exe`.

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

## 1. `dashboard.png` and 2. `ingredient-table.png` ✅

Open **`choco-sandwich-cookies.json`** → **Ctrl+Shift+P** → `IngredientGuard: Analyze Ingredients`.
Snip the top of the panel (grade badge through the first table rows) as `dashboard.png`, then scroll down and
snip the table (sub-ingredients, *leavening* `CLASS` row, E-numbers) as `ingredient-table.png`.

## 3. `dashboard-alert.png` ✅

Open **`hebrew-hazelnut-cocoa-spread.ingredients`** → `IngredientGuard: Analyze Ingredients`. The panel shows
grade **D 42/100** with the red **HIGH · Dominated by added sugar and refined/palm fat** badge under the header.
Snip the header, badge, breakdown and the first Hebrew rows. Keep it about 1150 px wide: the README shows it
at half width.

## 4. `dashboard-hebrew.png` and `alternatives.png` ✅

Open **`hebrew-whole-wheat-crackers.ingredients`** → `IngredientGuard: Analyze Ingredients`. Grade **A 100/100**
with the green whole-food bonus. Snip the same area as above.

For `alternatives.png`, open **`hazelnut-cocoa-spread.json`**, analyze, scroll to the bottom of the panel and snip
from *Cleaner choices* down to the fingerprint footer.

## 5. `hover.png` (optional)

1. Open **`hazelnut-cocoa-spread.json`** and press **Ctrl+S** once so diagnostics are fresh.
2. Open the Problems panel with **Ctrl+Shift+M** so IngredientGuard entries are visible at the bottom.
3. Start a **delayed snip (10 s)**, then hover the words **`palm oil`** inside `"ingredients_text_en"`.
4. The card shows `MATCHED (exact · 100%)`, `palm oil → palm oil (ig:palm-oil)`, `NOVA 2`, the flags and
   the estimated share. Capture the card, the JSON line and the Problems panel.
5. Save as **`IngredientGuard\docs\images\hover.png`**.

## 6. `hover-unmatched.png` (optional)

1. Open **`chewy-granola-bar.md`** and press **Ctrl+S** once.
2. Start a **delayed snip (10 s)**, then hover **`sorbitol`** inside the ```` ```ingredients ```` block
   (an Info squiggle marks it).
3. The card shows `UNMATCHED`, "…is not in the dataset. It was **not** guessed…" and the nearest candidates
   marked *not applied*. Capture the card and the surrounding lines.
4. Save as **`IngredientGuard\docs\images\hover-unmatched.png`**.

## 7. Check and hand off

```powershell
cd IngredientGuard
dir docs\images\*.png   # the five ✅ files, plus hover.png / hover-unmatched.png if captured
```

Aim for PNG files about 1150–1800 px wide and under ~500 KB each (`tools/prepush_check.py` rejects files over 1 MB).

If you capture the hover cards, tell the agent: **"Hover screenshots saved in docs/images — add them to the README
next to the hover text, commit and push."**
