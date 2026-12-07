# The GUI page reloaded once by itself shortly after a UI container restart

Status: open (needs a reproduction)
Found in: Stage 9 close, 2026-12-07, real-data step 3 on a throwaway stack.
Severity: low. The page came back with no Session loaded and the typed chat command was lost;
nothing on disk changed. Loading the Job again works.

## Evidence
- The UI container was restarted mid-dock. A headless browser (software WebGL) opened the page
  about a minute later and loaded a 25-ligand Job. Within the next 10 s the page was back at its
  first screen, without the Session, and `save results as during` got no answer.
- Three minutes later the same script on the same Job kept its page and got the expected refusal.
- The UI container's log shows no error. A mutation run and a dock were loading the CPU.
- Suspect (unverified): the websocket dropped for longer than NiceGUI's default
  `reconnect_timeout` (`ui_nice/app.py` sets none), so the server deleted the client and the page
  reloaded.

## Recommendation
If it happens to a user, log the disconnects, then try a longer `reconnect_timeout`.
