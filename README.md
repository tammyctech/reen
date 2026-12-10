# Reen

Reen is a creator workspace for discovering story ideas, drafting original videos, and planning YouTube publishing.

## Project structure

- `frontend/` contains the browser UI (`index.html` and `app.js`).
- `backend/` contains the Python HTTP server, API, SQLite database, and authentication logic.

## Run Reen locally

Requires Python 3.9 or newer. From this directory, run:

```sh
python3 backend/app.py
```

Then open <http://127.0.0.1:8765>. Stop the app with Ctrl+C. Reen stores settings, story leads, and drafts in `backend/reen.sqlite3`. It uses only Python's standard library.

## What works

- Sign-up and sign-in with a private workspace per account.
- Workspace-scoped settings, stories, drafts, and schedules; the server checks ownership on every workspace data request.
- Password hashes and opaque, HttpOnly, SameSite session cookies.
- Dashboard and story queue backed by local SQLite storage.
- Fixed bottom navigation with Overview, Discover, Studio, Schedule, and a More menu for Analytics, Settings, Premium, and sign-out.
- Workspace settings and a Premium plan preview; billing is not connected.
- Niche and audience settings, with a starter niche catalog and AI-generated niche ideas when `OPENAI_API_KEY` is configured.
- Story discovery through Google News RSS, with source names, dates, snippets, and links.
- Selecting a story lead creates a workspace story and requests a script based on the chosen niche, audience, language, format, and source.
- Story studio with editable script, cast choices, voice style, local calendar planning, and a one-click video render flow.
- AI narration through ElevenLabs and a browser-rendered WebM preview with animated scene cards. Video and voice files are saved per workspace. Review and download controls appear after rendering.
- Generated scripts require `OPENAI_API_KEY`; Reen now reports when it is missing instead of returning placeholder script text. Optionally set `OPENAI_MODEL`; the default is `gpt-6.2-sol`.
- Generate an AI voiceover for a complete narration with ElevenLabs. Set `ELEVENLABS_API_KEY` on the backend; optionally configure `ELEVENLABS_VOICE_ID` and `ELEVENLABS_MODEL`.
- Render a narrated WebM preview in the browser from animated, story-specific scene cards and captions. Reen stores the voice track and video under the workspace and serves them only to signed-in workspace members. The creator can play the video in Story studio before publishing.

For example, start Reen with AI drafting enabled by setting your API key in the shell before launch: `OPENAI_API_KEY="your-key" python3 backend/app.py`. The key stays on the backend and is not sent to the browser.

To enable generated voiceover too, set `ELEVENLABS_API_KEY` in that same shell before starting the server. The video renderer currently creates animated typography and scene cards; it does not yet generate or source photographic footage. Keep the browser tab open while it renders the preview. AI voiceover is labeled in the video.

Discovery currently returns recent news matches. It does not measure YouTube views or search volume, and the feed may be unavailable offline. Reen labels these as research leads; check the linked reporting and verify claims before publishing. The video uses generated typography and scene cards, not stock or AI-generated footage. Calendar dates are saved locally; YouTube OAuth and actual publishing are not implemented yet.

The account flow is a local MVP, not production-ready identity management: email verification, password reset, team invitations, workspace switching, abuse controls, and a managed identity provider still need to be added before public launch. For HTTPS deployment, set `REEN_SECURE_COOKIE=1`; do not expose the development server directly to the public internet.

## Next implementation steps

1. Add YouTube OAuth and upload project setup, then upload approved videos as private drafts.
2. Add licensed media, narration, captions, and video rendering with a final preview.
3. Add robust scheduling jobs, retries, and notifications before enabling unattended publishing.
4. Add richer trend sources and a transparent ranking users can tune.

Keep approval in the publishing loop while the product is being validated. Generated stories should add original reporting, context, or commentary rather than repackage source material.
