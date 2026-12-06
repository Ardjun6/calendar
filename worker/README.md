# Lokale AI voor de web-agenda

De website zet AI-vragen in een wachtrij in Supabase (`ai_requests`). Deze worker
draait op je eigen computer, beantwoordt ze met een lokale AI en zet het antwoord
terug. Er gaat niets naar een betaalde API.

| Keuze in de AI-balk | Wat er draait |
|---|---|
| Claude (lokaal) | `claude -p` zonder tools, op je abonnement |
| Codex (lokaal) | `codex exec` in een read-only sandbox |
| Ollama `<model>` | elk model uit `ollama list` (kleine modellen maken meer fouten) |

opencode doet bewust niet mee: het heeft geen sandbox, en agenda-tekst van anderen
mag een AI nooit opdrachten op je computer laten uitvoeren.

De worker beantwoordt alleen vragen van de e-mailadressen in `AGENDA_AI_USERS`.
Staat hij uit, dan zegt de website na 20 seconden dat je computer niet reageert.

## Starten

```sh
cd ~/Projects/calendar/worker
npm install
AGENDA_AI_USERS=jij@voorbeeld.nl node agenda-ai-worker.mjs
```

De worker leest `SUPABASE_URL` en `SUPABASE_SERVICE_ROLE_KEY` uit `../web/.env.local`
(of het bestand in `AGENDA_ENV`). Die sleutel geeft volledige toegang tot de database:
houd hem op deze computer en zet hem nooit in git.

## Altijd aan (systemd)

```sh
cp agenda-ai-worker.service ~/.config/systemd/user/
# zet je e-mailadres in AGENDA_AI_USERS in het gekopieerde bestand
systemctl --user daemon-reload
systemctl --user enable --now agenda-ai-worker
journalctl --user -u agenda-ai-worker -f   # log bekijken
```
