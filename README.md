# Harbor Voice — AI property assistant

A portfolio-ready real estate voice agent and operations dashboard. The local demo uses **sample property listings in Udupi**. The agent is designed for English, Hindi, and Kannada conversations, property search, viewing bookings, and human handoff. Real voice quality and phone transfer must be verified after connecting LiveKit and a SIP provider.

## What works locally

- Search and filter eight sample properties.
- View available appointment slots and book them from the dashboard.
- Prevent duplicate bookings with a unique database constraint and transaction.
- View call outcomes, callback details, transcripts, usage records, and measured response latency after live agent sessions.
- Use the same SQLite data layer from the API and voice worker.

## Stack

- Python 3.11, FastAPI, SQLite, LiveKit Agents
- LiveKit Inference: OpenAI GPT-Live Transcribe (automatic language detection), OpenAI GPT-5 mini, Inworld Realtime TTS 2.0 Flash
- React 19, TypeScript, Vite, Lucide icons

The model identifiers and voice can be changed in `agent.py` and `.env.local`. Model availability and prices can change; use the [LiveKit model catalog](https://docs.livekit.io/agents/models/) when connecting your account.

## Start the local dashboard (Windows PowerShell)

Install Python 3.11 and Node.js, then run these commands from the repository folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm ci --prefix frontend
npm run build --prefix frontend
.\.venv\Scripts\python.exe -m uvicorn server.api:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. The build command creates the dashboard files served by the Python API. The API docs are at <http://127.0.0.1:8000/docs>. The database is created at `data/voice_agent.db` on first API start.

To edit the React frontend, install its dependencies and start the development server in a second PowerShell window:

```powershell
npm install --prefix frontend
npm run dev --prefix frontend
```

The development dashboard opens at <http://127.0.0.1:5173>. Run `npm run build --prefix frontend` to refresh the packaged version.

## Connect LiveKit voice

1. Create a [LiveKit Cloud project](https://cloud.livekit.io/).
2. Install the [LiveKit CLI](https://docs.livekit.io/reference/developer-tools/livekit-cli/), sign in with `lk cloud auth`, and select your project.
3. Copy `.env.example` to `.env.local`, then add your `LIVEKIT_URL`, `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET`. Keep `.env.local` private. LiveKit's `lk app env -w` can write the project credentials for you.
4. For a microphone test in the terminal, run `.\.venv\Scripts\python.exe agent.py console`. To talk inside this dashboard, use the steps below.

## Talk to Harbor inside the dashboard

1. Start the local dashboard as described above. If it is already running, restart it once so the new `/api/voice/session` route loads.
2. Stop any `agent.py console` session with `Ctrl+C`. In a second PowerShell window, from this folder, run `.\.venv\Scripts\python.exe agent.py dev`. Leave that worker running while you use the dashboard.
3. Refresh <http://127.0.0.1:8000>, choose **Talk to Harbor**, and press **Start conversation**. Allow microphone access. Harbor's audio and a live transcript appear in the page. You can mute or end the conversation there.
4. Ask about a property, request viewing times, and confirm a booking. The booking should appear in **Viewings**. After you end the conversation, refresh **Call history** for its saved transcript and metrics.

The dashboard asks its local Python API for a short-lived, room-specific token. The LiveKit API secret stays in `.env.local` on the server. Each browser conversation gets a new room and explicitly dispatches `harbor-property-agent`. The browser conversation uses LiveKit Cloud and model usage from your account; the `dev` worker still runs locally until you deploy it.

The worker dispatch name is `harbor-property-agent`. Match that name in any LiveKit dispatch rule.

## Hosted demo

The repository also supports a hosted deployment. Vercel serves the FastAPI API and built React dashboard, LiveKit Cloud runs the voice worker, and both processes use one hosted Postgres database. The local setup continues to use SQLite when `DATABASE_URL` is unset.

1. Provision a Postgres database and obtain its connection URL. Set `DATABASE_URL` for both the Vercel project and the LiveKit Cloud agent. A Vercel Function cannot persist a SQLite database.
2. Import the repository into Vercel from its root directory. `app.py` is the FastAPI entrypoint and `vercel.json` builds the frontend. Set `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `DATABASE_URL`, and a strong `DEMO_ACCESS_CODE` as Vercel environment variables. Deploy the project after setting them.
3. Deploy the repository's `Dockerfile` to the **same LiveKit Cloud project**. Set `DATABASE_URL` as a LiveKit agent secret. LiveKit Cloud injects the agent's LiveKit credentials; do not bake them into the image. The worker name remains `harbor-property-agent`.
4. Open the Vercel URL, enter the demo access code, start a browser conversation, book a sample viewing, and verify that it appears in Viewings and Call history. Keep the access code private; it protects the token endpoint and stored customer details.

The demo access code is required whenever `DATABASE_URL` is set. Do not expose a hosted database without it. This single shared code is suitable for a controlled portfolio demo, not for a real multi-user business. Add individual accounts, permissions, rate limits, and data retention rules before public customer traffic. The optional `HANDOFF_NUMBER` and a SIP provider are still needed for real phone calls.

## Real inbound phone calls

A SIP provider supplies a callable number and routes it into LiveKit. Configure an inbound trunk and dispatch rule following the [LiveKit inbound call guide](https://docs.livekit.io/telephony/accepting-calls/workflow-setup/). For transfer, set `HANDOFF_NUMBER` in `.env.local` to the human agent's E.164 number such as `+919876543210`. The SIP provider must support call transfer. LiveKit managed US numbers currently do not support forwarding through `TransferSIPParticipant`.

Phone numbers, SIP accounts, and any associated charges are external to this repository. The local dashboard binds to `127.0.0.1` and has no login; its voice token endpoint must be protected with authentication before making the dashboard public. Property records are sample data and must not be presented as real inventory.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm run build --prefix frontend
```

The automated tests cover property search, a successful booking, duplicate booking rejection, property-slot mismatch, and call summary storage. Live speech, multilingual quality, and SIP transfer need connected account tests.

## Cost reporting

The dashboard stores raw per-model usage emitted by LiveKit after a session. Set all four optional rate-card values in `.env.local` to calculate a USD **estimate** for the current STT, LLM, and TTS models. Until rates are supplied, the dashboard shows a dash instead of inventing a cost. The estimate does not include telephony, hosting, taxes, or other charges. Use LiveKit Cloud's billing view for actual spend.
