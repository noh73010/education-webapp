# First visit: experience, then save

The free exercise remains usable without an account. After five answers, the result shows the learner's actual selected answer, the correct answer, a reviewed distinguishing condition, and the exact wrong/uncertain questions that saving will retain. A related question compares conditions only after submission.

The account card previews the real destination: saved attempts in the learner's account and review scheduling. Wrong and uncertain answers are due from the day after saving; correct answers follow the existing schedule. A perfect exercise shows record retention and review timing without inventing weaknesses. Existing learning history may influence scheduling.

The save button records an explicit session/run-scoped intent before authentication. After login or signup returns to the exercise, the normal authenticated CSRF-protected POST saves the exercise. GET alone never creates attempts. The manual save button remains available if JavaScript is unavailable. Existing idempotency and question version checks remain in force.

## Design references

- [Baymard: Save Account Creation for the Confirmation Step](https://baymard.com/research-articles/delayed-account-creation): keep the guest task uninterrupted and make optional account benefits concrete after completion. This is adapted from ecommerce research; it is not a measured conversion result for this learning app.
- [Nielsen Norman Group: Progressive Disclosure](https://www.nngroup.com/articles/progressive-disclosure/): show the primary action and useful summary first; keep complete explanations and source details available on demand.

The warm neutral background, restrained green accent, clear text contrast, and limited decoration are design choices for this interface. No particular color is claimed to guarantee trust or conversion. Keep guest access visible and avoid fabricated testimonials, scarcity messages, or guaranteed mastery claims.

## Maintaining the exercise

`guest_focus.DETAILS` contains reviewed prompt hashes and corresponding conditions/references for the curated exercise and its alternatives. If a prompt changes, its specific condition is withheld. Read and review the revised question before updating that metadata. Do not diagnose a learner's reason for an incorrect answer solely from their chosen option.

Checks cover exact preview counts (including optional extra answers), perfect scores, stale metadata, answer disclosure, explicit login/save continuation, no GET saves, and agreement between the preview and the saved review schedule. Browser verification covers mobile and desktop layout and an actual login-to-save round trip.
