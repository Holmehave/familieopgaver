# REST API v16.1 – sikre skrivehandlinger (udviklingsversion)

Dette er **ikke endnu frigivet til produktion**. Tilføjelserne er lavet på branchen `api-v16-1-actions`. Ingen handlinger kan bruges, medmindre særskilte nøgler er konfigureret.

## Adgang og sikkerhed

- `HA_TOKEN`: uændret nøgle til læsning af API-data.
- `HA_CHILD_ACTION_TOKEN`: særskilt token til `complete` og `redeem`. Begge kræver **også barnets egne adgangsoplysninger** (`child_id` og `child_password`).
- `HA_PARENT_ACTION_TOKEN`: administrator-token til godkendelse, justering af coins, belønningers udlevering/refundering samt handlinger på vegne af børn. **Må aldrig lægges ind på en åben køkkenskærm.**
- Udfyld aldrig disse nøgler i GitHub, YAML-eksempler eller screenshots.
- Brug HTTPS til API'et, hvis data sendes over ikke-betroede netværk. Ved HTTP på et lokalt netværk er trafikken ikke krypteret.
- Undgå at gemme barnets adgangskode i Home Assistant-automationer, scripts, servicekald eller logfiler. Kiosk-login kræver separat, sikker brugerflade, før køb slås til.
- Udførelse/godkendelse og køb genbruger den eksisterende forretningslogik og database-transaktioner.

## API-endpoints

Alle kræver `POST`, `Content-Type: application/json` og `Authorization: Bearer <RELEVANT_TOKEN>`.

| Endpoint | Tilladelse | JSON |
|---|---|---|
| `/api/v1/actions/complete` | Barn + egen adgangskode, eller forælder | `{"child_id":4,"task_id":6,"child_password":"..."}` |
| `/api/v1/actions/redeem` | Barn + egen adgangskode, eller forælder | `{"child_id":4,"reward_id":2,"request_id":"32-hex-tegn","child_password":"..."}` |
| `/api/v1/actions/parent-complete` | Forælder | `{"child_id":4,"task_id":6}` |
| `/api/v1/actions/approve` | Forælder | `{"child_id":4,"task_id":6,"day":"2026-12-11"}` |
| `/api/v1/actions/reject` | Forælder | Samme som approve |
| `/api/v1/actions/adjust-coins` | Forælder | `{"child_id":4,"delta":5}` |
| `/api/v1/actions/deliver` | Forælder | `{"redemption_id":1}` |
| `/api/v1/actions/refund` | Forælder | `{"redemption_id":1}` |

Brug altid en **ny tilfældig 32-tegns hexadecimal `request_id` per bevidst køb**. Genbrug præcis samme ID ved genforsøg på grund af netværksfejl; et gentaget ID resulterer ikke i endnu en opkrævning.

`complete` anvender dagens dato og eksisterende tidsregler, og `parent-complete` tillader forældrenes direkte gennemførsel. `approve` og `reject` virker kun på afventende godkendelser. Ved indløsning kontrolleres aktiv belønning, målgruppe og saldo atomisk.

## Eksempel på read-only API

```bash
curl -H "Authorization: Bearer DIN_LÆSE_NØGLE" \
  http://DIN-SERVER:8097/api/v1/overview
```

Der er **ingen oprettelse/redigering/sletning** af opgaver, belønninger eller familiemedlemmer gennem dette API.

## Udestående

- Integration i Home Assistant med sikker kiosk-login og tydelig bekræftelse af køb.
- Regressionstests og manuel afprøvning på en kopi af databasen.
- Evt. separate børneprofiler og interaktive dashboardkort.
