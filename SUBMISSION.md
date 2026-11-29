# P1A submission checklist

- [ ] Open the [hosted app](https://p1a-codeverse.streamlit.app/) and [preview branch](https://github.com/VaibhavSharma2008/P1A/tree/integration/berry-release) in a signed-out browser. Confirm reviewers can reach both.
- [ ] Record the approved commit and branch in the submission form. Link directly to the reviewed branch when the repository default differs.
- [ ] Run the walkthrough below. Keep Gemini secrets and authorization flags unset for the submission demo.
- [ ] Confirm the pitch and screenshots disclose the failed injected recovery and the passed null demonstration. Label the offline report as rule-based.
- [ ] Have the submission owner verify the final app, repository and presentation links in the submitted entry.

## Release gates

[GitHub repository](https://github.com/VaibhavSharma2008/P1A) · [Hosted demo](https://p1a-codeverse.streamlit.app/)

Project Control reviews the candidate before merging to main. The submission owner verifies signed-out access and supplies the final presentation link. Keep hosted Gemini disabled for anonymous visitors. Live access remains unverified and requires separate approval for a private free-tier test.

## Three-minute walkthrough

1. **Load the injected history.** Select **Injected synthetic fixture**, then **Enter the studio**. Trace cumulative realized P&L across all 70 sessions. The partition marker separates 49 discovery sessions from 21 held-out sessions. The session split includes exact trade counts for both partitions.
2. **Inspect the evidence.** Compare signed return differences and their nominal 95% intervals. Inspect the discovery heatmap cell counts, then compare matching and complementary return distributions within each partition. Select a rule and expand its detailed evidence to see failed gates. One of three audited rules met held-out support. Zero of two injections met the recovery rubric.
3. **Generate the report.** Click **Generate report** and check the label **Rule-based report · offline fallback · not AI-generated**. Expand a cited fact and check its units against the selected evidence.
4. **Show the null result.** Switch to **Return-null synthetic fixture**. Confirm the old analysis and report clear. Analyze again and show the no-sufficiently-supported-pattern result: three audited, zero supported.

For an upload demonstration, use [the frozen null CSV](evaluation_v04/null_patterns.csv). For local setup, architecture and scope, see the [project guide](README.md).
