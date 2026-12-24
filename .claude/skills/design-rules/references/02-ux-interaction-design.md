# 02 — UX & Interaction Design Rules

## 1. Nielsen's 10 usability heuristics
1. **Visibility of system status** — always show what's happening (loading, saved, syncing).
2. **Match the real world** — users' words, not system jargon ("Invoice", not "BillingEntity").
3. **User control & freedom** — undo, cancel, back; escape hatches from every flow.
4. **Consistency & standards** — follow platform conventions; same thing, same name, same place.
5. **Error prevention** — constraints, confirmations for destructive acts, good defaults.
6. **Recognition over recall** — show options; don't make users remember codes or previous screens.
7. **Flexibility & efficiency** — shortcuts, bulk actions, saved filters for experts.
8. **Aesthetic & minimalist design** — every extra element competes with the essential ones.
9. **Help users recover from errors** — plain-language error, cause, and the fix.
10. **Help & documentation** — contextual, searchable, task-focused.

## 2. Laws worth knowing (and their limits)
- **Fitts's law** — targets that are bigger and closer are faster to hit: big primary buttons, actions near the content they affect, screen edges/corners on desktop.
- **Hick's law** — more choices, slower decisions: reduce, group, or progressively disclose options.
- **Jakob's law** — users expect your product to work like the others they use; innovate on value, not on navigation.
- **Miller's "7±2"** — about short-term memory, *not* a rule for menu lengths; the real lesson is chunking.
- **Doherty threshold** — responses under ~400 ms keep users in flow; show optimistic UI or progress beyond that.
- **Tesler's law** — complexity can't be removed, only moved; move it to the system, not the user.
- **Peak-end rule** — people judge experiences by the peak and the ending: make success moments and endings good.
- **Postel's law** — be liberal in what you accept (phone formats, spaces in card numbers), strict in what you output.

## 3. Navigation & information architecture
- Users should always know: where am I, where can I go, how do I get back.
- Primary nav ≤ ~7 top-level items, labelled with nouns users understand; card-sort and tree-test if unsure.
- Mobile: bottom tab bar (3–5 items) for apps; hamburger only for secondary destinations.
- Breadcrumbs for deep hierarchies; persistent search for content-heavy products.
- URLs reflect state (filters, tabs, pagination) so pages can be shared and refreshed.

## 4. Forms
- Ask only what you need; every field costs completions.
- One column; labels above fields; logical order; group related fields.
- Correct input types and `autocomplete` attributes (email, tel, one-time-code, street-address).
- Validate inline on blur, not on every keystroke; never clear the user's input on error.
- Error messages: what's wrong + how to fix, next to the field, also announced to screen readers.
- Mark optional fields (or required ones — whichever is rarer), never both.
- Multi-step forms: progress indicator, save progress, allow going back.
- Primary button label states the outcome ("Create account", "Pay ₦25,000").

## 5. Feedback & states
- Every action gets feedback within 100 ms (pressed state), completion within 1 s or a progress indicator.
- **Optimistic UI** for low-risk actions (like, reorder), with rollback on failure.
- Every data view designs **loading (skeletons), empty (explain + action), error (cause + retry), partial, and success** states.
- Toasts for non-blocking confirmations; inline messages for errors related to specific content; modals only for decisions that block.
- Destructive actions: confirm with the object named, or better, allow **undo** for a few seconds.

## 6. Content & microcopy
- Sentence case. Short sentences. Active voice. Second person ("your invoices").
- Buttons: verb + noun. Links describe destination ("View pricing", never "click here").
- Error messages never blame the user and never show raw codes alone.
- Empty states teach: what this is, why it's empty, the first action.
- Numbers formatted for locale (₦1,250,000.00; dates unambiguous: 10 Dec 2026).

## 7. Accessibility (WCAG 2.2 AA — non-negotiable)
- Perceivable: text alternatives, captions, contrast (4.5:1 text, 3:1 UI), resizable to 200%/reflow at 320 px wide.
- Operable: full keyboard access, visible focus, no keyboard traps, skip link, no time limits without extension, no flashing > 3/s.
- WCAG 2.2 additions: **focus not obscured** (2.4.11), **dragging movements** have a single-pointer alternative (2.5.7), **target size** ≥ 24×24 px (2.5.8), **consistent help** location (3.2.6), **redundant entry** avoided (3.3.7), **accessible authentication** — no memory/puzzle tests; allow paste and password managers (3.3.8).
- Understandable: predictable behaviour, labelled inputs, clear errors.
- Robust: semantic HTML first; ARIA only when HTML can't express it ("no ARIA is better than bad ARIA").
- Test with keyboard only, a screen reader (VoiceOver/NVDA/TalkBack), 200% zoom and axe.

## 8. Mobile & touch
- Touch targets ≥ 44×44 pt (Apple) / 48×48 dp (Material); spacing between targets.
- Thumb zone: primary actions in the lower half; destructive actions away from frequent ones.
- Respect platform conventions (back gesture on Android, swipe-back on iOS, system share sheets).
- Design for interruptions: save state, resume where the user left off; offline and poor-network states.

## 9. Onboarding & engagement
- Get users to the first moment of value fast; defer account creation and permissions until needed.
- Ask for permissions in context with a reason ("Allow location to show branches near you").
- Progressive disclosure over upfront tours; checklists over carousels.
- No dark patterns: no confirm-shaming, hidden costs, forced continuity, roach-motel cancellation, pre-ticked consent boxes (also illegal under GDPR/NDPA consent rules).

## 10. Research & validation
- Talk to 5 users per round to find most usability problems; iterate and test again.
- Validate with real tasks and success criteria, not opinions ("Can you renew a membership?").
- Measure: task success rate, time on task, error rate, SUS/UMUX-Lite, and product metrics (activation, retention).
- Instrument events deliberately (event names, properties, ownership) before launch.

## Sources
Jakob Nielsen / NN/g heuristics; *Laws of UX* (Jon Yablonski); WCAG 2.2 (W3C, 2023); Apple HIG; Material Design 3; GOV.UK Design System (forms and content patterns).
