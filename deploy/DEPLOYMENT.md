# Deploying and operating the ProQuest demo

The public demo (https://proquest.ngrok.app) runs on a local GPU server as three processes:

| Component | Command | Port | Health check |
|---|---|---|---|
| Backend (FastAPI) | `uvicorn main:app --host 127.0.0.1 --port 8000` in `backend/` | 8000 (local only) | `curl http://127.0.0.1:8000/health` |
| Frontend (React) | `npm start` in `frontend/` (proxies API calls to port 8000) | 3000 | `curl http://127.0.0.1:3000/` |
| Tunnel | `ngrok http --domain=proquest.ngrok.app 3000` | 4040 (agent API) | `curl http://127.0.0.1:4040/api/tunnels` |

Run the backend **without** `--reload` in production: with `--reload`, any change to a file under `backend/`
restarts the server, and a failed reload leaves it down.

## Automatic restart and monitoring
`deploy/proquest_watchdog.sh` checks the three components and restarts any that does not respond
(the backend after two failed checks 20 s apart; after a restart, a backend that is still loading its models is left
alone for `STARTUP_GRACE` seconds, default 900). Restarts are logged in `logs/watchdog.log`; component output goes
to `logs/backend.log`, `logs/frontend.log` and `logs/ngrok.log`. Paths are set at the top of the script and can be
overridden with environment variables (`PROQUEST_DIR`, `PYTHON_ENV_BIN`, `NODE_BIN`, `NGROK`, `NGROK_DOMAIN`,
`ALERT_EMAIL`).

On Anzu the backend uses the user systemd unit described in the README. The
watchdog skips backend recovery while that unit is enabled or active. It can
still check the frontend and tunnel. On systems without that unit the watchdog
manages all three components.

Install it for the account that runs the demo (`crontab -e`):
```
*/5 * * * * /home/g1-bbm-project/melike2/PROQUEST/deploy/proquest_watchdog.sh
@reboot sleep 60 && /home/g1-bbm-project/melike2/PROQUEST/deploy/proquest_watchdog.sh
```
For outside monitoring, add a free uptime monitor (for example UptimeRobot) for
`https://proquest.ngrok.app/health` with e-mail alerts.

## Assets
`backend/asset/` must contain `protein_index2.db` (SQLite: flat files, mappings, FTS5 index), `protein_embeddings_2.ann`
(Annoy, ProtT5 embeddings), `bm25_model_fromflatfiles.pkl`, `docs_sp.joblib`, `uniprot_sprot.fasta` (sequences for the
global re-ranking) and the dense index directory `chroma_uniprot_nomic/` (built with `config/buildDenseIndex.py`).
Prebuilt assets are available from the Zenodo record given in the README.

## Python dependencies added in the revision
`parasail` (global alignment re-ranking of SeqSim): `pip install parasail`.
