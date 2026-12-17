# Ollama, published on the host, may answer a rebound DNS name

Status: open (needs triage; unverified)
Severity: low (opt-in service; model pulls, deletes and generations, no data of the platform)
Found in: review R6, 2026-12-17 (security pass, N4).

## Evidence
- `docker-compose.yml` runs the opt-in `ollama` service on `0.0.0.0` inside its container and
  publishes `127.0.0.1:11434`.
- Unverified (from the reviewer's recollection of Ollama's source, not checked in this session):
  Ollama skips its own Host allow-list when it is not bound to loopback, so a page reaching
  127.0.0.1:11434 through a rebound DNS name is not refused. `docs/security.md`'s rebinding
  sentence covers only the GUI and the four services.

## Recommendation
Check Ollama's `allowedHostsMiddleware` first. If it holds: drop the host port publish (the GUI
reaches `ollama:11434` on the compose network) or set `OLLAMA_ORIGINS`, and name Ollama in the
threat model.
