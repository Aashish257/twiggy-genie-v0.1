# UI and UX audit

2026-12-23, with the real local model, in Chrome. Desktop at 1366 × 820 and an emulated phone, 37 screenshots. The interface was frozen, so nothing here has been fixed yet.

## Verdict

The interface is consistent, readable and accessible by automatic checks. The main weakness is about safety information: **allergens are shown on suggestions, but not in the cart or on the order check**, where the user makes the decision.

## Measurements

| Check | Desktop | Phone |
| --- | --- | --- |
| Accessibility violations found by axe (WCAG 2.2 AA) | 0 | 0 |
| Sideways scrolling, also at 320 pixels, 200% zoom and wide text spacing | None | None |
| Largest content visible on simulated slow 4G | 1.08 s | 1.08 s |
| Layout shift while loading | below 0.001 | below 0.001 |
| Downloaded on first load | 108 KB | 108 KB |
| Text below 14 pixels | None | Only the 12-pixel number on the cart icon |
| Fonts | One family | One family |

axe could not decide the contrast of some text and marked it for a person to check. In the screenshots these texts were clearly readable, but their contrast was not measured by hand.

## Findings, most important first

| # | Finding | Where | Suggestion |
| --- | --- | --- | --- |
| 1 | **High.** The cart and order check do not show allergens | [Cart](results/screenshots/mobile-10-cart.png), [order check](results/screenshots/mobile-11-preview.png) | Show "Contains tree nuts" under each dish, as the suggestions do |
| 2 | **High.** The app promises that Genie keeps to "anything to avoid". The critical bug in [REPORT.md](REPORT.md) breaks that promise | [Welcome](results/screenshots/desktop-03-welcome.png) | Fix the bug; keep the text |
| 3 | **Medium.** A dish without listed allergens shows nothing, so "none listed" and "not known" look the same | [Suggestions](results/screenshots/desktop-08-suggestions.png) | Say "No allergens listed" |
| 4 | **Medium.** Two cards can look the same: "Masala Dosa (Combo)" from Chaat Hub 1 appears at ₹343 and ₹286. The dataset really has both | [Suggestions](results/screenshots/desktop-08-suggestions.png) | Show another difference, such as spice level, or group them |
| 5 | **Medium.** With the keyboard open or in landscape, the fixed bars leave only about half of the visible height for messages (44% and 55%) | [Keyboard](results/screenshots/mobile-16-with-keyboard-open.png), [landscape](results/screenshots/mobile-17-landscape.png) | Hide the navigation while typing |
| 6 | **Medium.** The order check does not fit on a phone when there is a budget warning; its last line or "Not now" is partly hidden | [Budget approval](results/screenshots/mobile-12-budget-approval.png) | Reduce spacing, or put both buttons in one row |
| 7 | **Low.** "What Genie did" (24 pixels high) and "Add your address" (19 pixels) are small to tap. The app's other controls are at least 44 | [Order check](results/screenshots/mobile-11-preview.png) | Enlarge the tap area |
| 8 | **Low.** Every page has the same browser title, "Twiggy Genie" | All | "Your orders, Twiggy Genie", and so on |
| 9 | **Low.** "New chat" does not line up with the right edge of the messages, and a large gap separates two short sentences from Genie | [Suggestions](results/screenshots/desktop-08-suggestions.png) | Align it and reduce the gap |
| 10 | **Low.** The first visit logs a 401 in the browser console, from checking whether someone is signed in | Sign in | Answer "not signed in" with 200 |

## What works well

- "Not placed yet" and "Nothing is ordered until you confirm" leave no doubt about whether an order exists.
- The approval button names the amount: "Approve ₹343 and place order".
- Suggestions that differ from the request say so: "Not available as you asked. These come closest."
- Vegetarian marks use a familiar symbol, and errors appear next to the field.
- After a lost connection, the message stays with "Send again" and "Dismiss".
- Cancelling an order asks first and names the order.

## Main screens

| Desktop | Phone |
| --- | --- |
| ![Suggestions on desktop](results/screenshots/desktop-08-suggestions.png) | ![Suggestions on a phone](results/screenshots/mobile-08-suggestions.png) |
| ![Order check on desktop](results/screenshots/desktop-11-preview.png) | ![Order check on a phone](results/screenshots/mobile-11-preview.png) |
| ![Order placed on desktop](results/screenshots/desktop-13-order-placed.png) | ![Order placed on a phone](results/screenshots/mobile-13-order-placed.png) |

All screenshots are in `results/screenshots/`, and all measurements in `results/ui_desktop.json` and `results/ui_mobile.json`.

## Not covered

Firefox, Safari, a real phone, a screen reader, and tests with people. Automatic checks find only part of all accessibility problems.
