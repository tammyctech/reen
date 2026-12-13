# Reen

Reen is a creator workspace for discovering story ideas, drafting original videos, and planning YouTube publishing.

## Project structure

- `frontend/` contains the browser UI (`index.html` and `app.js`).
- `backend/` contains the Python HTTP server, API, SQLite database, and authentication logic.

## Run Reen locally

Requires Python 3.9 or newer. Install backend dependencies, then start Reen:

```sh
python3 -m pip install -r backend/requirements.txt
python3 backend/app.py
```

Then open <http://127.0.0.1:8765>. Stop the app with Ctrl+C. Local Reen stores data in `backend/reen.sqlite3` and media in `backend/media`.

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
- Story studio with editable script, cast choices, voice style, and local calendar planning.
- AI footage generation through Runway's Python SDK, narration through ElevenLabs, and final video assembly through JSON2Video. Reen creates short live-action clips from the story beats, joins them with the saved narration, and stores both preview clips and the finished MP4 privately.
- Video generation runs asynchronously. Reen polls each Runway task, saves each completed scene, sends it to JSON2Video for assembly, and resumes an active job when its story is reopened. Scene previews appear as they finish.
- Generated scripts use OpenRouter by default. Set `OPENROUTER_API_KEY`; optionally set `REEN_OPENROUTER_MODEL` (defaults to `nvidia/nemotron-3.5-super-vl:free`). Set `REEN_SCRIPT_PROVIDER=openai` to use OpenAI instead, with `OPENAI_API_KEY` and optional `OPENAI_MODEL`.
- Generate an AI voiceover for a complete narration with ElevenLabs. Set `ELEVENLABS_API_KEY` on the backend; optionally configure `ELEVENLABS_VOICE_ID` and `ELEVENLABS_MODEL`.
For example, start Reen with AI drafting and video enabled by setting the backend keys in the shell before launch: `OPENROUTER_API_KEY="your-key" ELEVENLABS_API_KEY="your-key" RUNWAYML_API_SECRET="your-key" JSON2VIDEO_API_KEY="your-key" python3 backend/app.py`. Keys stay on the backend and are not sent to the browser. Runway generates the moving footage; JSON2Video assembles generated clips, narration, and the final MP4. Each service bills its own account usage.

Discovery currently returns recent news matches. It does not measure YouTube views or search volume, and the feed may be unavailable offline. Reen labels these as research leads; check the linked reporting and verify claims before publishing. Reen supports per-user YouTube authorization and publishing a reviewed video; unattended scheduled upload is not implemented yet.

Google sign-in uses an OpenID Connect authorization-code flow. Password accounts still need email verification and password reset; team invitations, workspace switching, and abuse controls also remain before public launch. The local HTTP server is for development only; do not expose it directly to the public internet.

## Deploy the frontend and backend on Vercel

The root `vercel.json` configures two Vercel Services: the static app in `frontend/` and the FastAPI API in `backend/main.py`. In the Vercel project settings, set **Framework Preset** to **Services** and **Root Directory** to the repository root (`.`). Vercel Services access may need to be enabled for your account.

Connect a Neon PostgreSQL database and a **private** Vercel Blob store to the project, then configure these Vercel environment variables:

- `DATABASE_URL` — Neon PostgreSQL connection string.
- Vercel Blob adds `BLOB_STORE_ID` and OIDC credentials when you connect the private store to the project. The Python SDK uses these automatically. A static `BLOB_READ_WRITE_TOKEN` is optional.
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` — Google sign-in credentials; the production callback is `https://reenstudios.vercel.app/api/auth/google/callback`.
- `GOOGLE_YOUTUBE_REDIRECT_URI` — YouTube OAuth callback: `https://reenstudios.vercel.app/api/youtube/callback`.
- `TOKEN_ENCRYPTION_KEY` — Fernet key for encrypting each user's YouTube access and refresh tokens. Generate one with `python3 -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`; add it as a Vercel environment variable and keep it private. Rotating it requires reconnecting channels or migrating the stored tokens.
- `OPENROUTER_API_KEY` — used for script generation by default. Add it as a private backend environment variable; optionally choose a model with `REEN_OPENROUTER_MODEL`.
- `REEN_SCRIPT_PROVIDER` — optional, `openrouter` (default) or `openai` for story script generation.
- `OPENAI_API_KEY` — optional, used for AI niche ideas and for script generation when `REEN_SCRIPT_PROVIDER=openai`.
- `OPENAI_MODEL` — optional OpenAI script model override (default `gpt-6.2-sol`).
- `ELEVENLABS_API_KEY` — optional, for voiceover generation.
- `JSON2VIDEO_API_KEY` — required for video generation. Create an API key in the JSON2Video dashboard and store it as a backend environment variable. The account’s render credits and plan determine usage; free-tier output may include a watermark.
- `RUNWAYML_API_SECRET` — required to generate live-action scene clips. Create a key in the Runway Developer Portal and store it as a backend environment variable. Runway API generations use account credits; current developer onboarding lists a $10 minimum credit purchase. Optionally set `RUNWAY_VIDEO_MODEL` (default `seedance2_5`).
- `GA4_MEASUREMENT_ID` — optional Google Analytics 4 web stream ID (`G-…`). Reen exposes only this public identifier to its frontend; analytics tracks authenticated in-app page views without sending account emails or story content.
- `ELEVENLABS_VOICE_ID` and `ELEVENLABS_MODEL` — optional voice settings.

The API creates its PostgreSQL tables at startup. Never commit connection strings or service keys. After saving the Vercel settings, redeploy the project. Local development continues to use SQLite and the local media folder.

### Google Cloud setup for YouTube

1. In Google Cloud, select Reen's project, enable **YouTube Data API v3**, and configure the OAuth consent screen for an external app.
2. Create an OAuth client with application type **Web application**. Add `https://reenstudios.vercel.app` as an authorized JavaScript origin. Add both callback URLs as authorized redirect URIs: `https://reenstudios.vercel.app/api/auth/google/callback` (Reen sign-in) and `https://reenstudios.vercel.app/api/youtube/callback` (YouTube channel access).
3. Add the client ID and client secret to Vercel as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. Set `GOOGLE_REDIRECT_URI=https://reenstudios.vercel.app/api/auth/google/callback`, `GOOGLE_YOUTUBE_REDIRECT_URI=https://reenstudios.vercel.app/api/youtube/callback`, and a generated `TOKEN_ENCRYPTION_KEY`. Apply them to Production (and Preview if needed), then redeploy.
4. In the OAuth consent screen, add the YouTube scopes `https://www.googleapis.com/auth/youtube.upload` and `https://www.googleapis.com/auth/youtube.readonly`. While the consent screen is in Testing, add each tester's Google account to the test users. Google may limit refresh-token lifetime for apps that remain in Testing; complete Google's verification and publish the consent screen before relying on long-term unattended access.
5. Sign into Reen and select **Connect YouTube**. Each creator authorizes their own Google account and channel. Reen stores the credentials encrypted and server-side. After reviewing a generated video, choose its visibility and publish it from the story workspace.

## Next implementation steps

1. Complete Google OAuth consent verification and validate the upload flow with a private video first.
2. Add character reference images and editable, fact-aware storyboards to improve character continuity.
3. Add robust scheduling jobs, retries, and notifications before enabling unattended publishing.
4. Add richer trend sources and a transparent ranking users can tune.

Keep approval in the publishing loop while the product is being validated. Generated stories should add original reporting, context, or commentary rather than repackage source material.
