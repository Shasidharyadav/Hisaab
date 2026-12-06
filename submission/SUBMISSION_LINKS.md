# Submission links and release gates

- Repository: https://github.com/Shasidharyadav/Hisaab (private as last verified; public release pending).
- Integrated code: https://github.com/Shasidharyadav/Hisaab/tree/develop
- Working reviewer URL: **Pending** — deploy Cloud Run, configure Firebase Auth, Firestore, Gemini access and ADC; provision isolated reviewer shop and verify signed-out access.
- Demo video URL: **Pending** — record actual working prototype and verify a viewable link.
- Prototype PDF: **Pending repository upload** — upload the prepared Hisaab_Prototype_Submission.pdf and update status slides after live validation.
- Editable PowerPoint: **Pending repository upload** — upload the reviewed presentation file.

## Release gates
- [x] Combined release merged into develop; six CI jobs passed.
- [x] Prototype brief, build journey and video script.
- [ ] Original PDF and editable deck files uploaded to this directory.
- [ ] Review repository history, assets and licenses; remove/rotate exposed credentials if any.
- [ ] Configure authorized Google Cloud project and budgets/quotas.
- [ ] Verify actual provider workflow, reviewer access and real-device behavior.
- [ ] Collect real latency, noise, accuracy, transaction safety and cost measurements.
- [ ] Publish reviewed repository and verify public access.
- [ ] Record and host demo video.
- [ ] Refresh deck and submit the six deliverables.

No placeholders should be submitted as working URLs. Do not publish personal emails or credentials.

## Reviewer access notice

The signed-out web application directs hackathon reviewers to slide 15 of the submitted presentation for the designated Shop login and separate Admin access instructions. Only a privately shared, reviewer-only copy may contain temporary demo-shop credentials. Do not upload that copy to GitHub or expose login secrets in the sign-in page, public links, source, screenshots or logs. Provision and verify an isolated demo shop; rotate or disable its credentials after judging. Provide privileged admin access separately, using a dedicated restricted demo environment rather than a shared platform administrator. The notice is informational, not an authentication control. Existing server-side authentication, tenant isolation, AI quotas and session limits remain unchanged. Live deployment and reviewer login still require verification.
