# Home Assistant – Familieopgaver (beta)

Integrationens filer ligger i `custom_components/familieopgaver` i dette repository.

## Installation (manuel, endnu ikke Markedsplads)

Kopiér mappen `custom_components/familieopgaver` til Home Assistants `/config/custom_components/familieopgaver`. Genstart Home Assistant.

Gå til **Indstillinger → Enheder og tjenester → Tilføj integration**, søg efter **Familieopgaver**, og udfyld:
- Serveradresse, fx `http://DIN-SERVER:8097` – uden `/api/v1`
- Den hemmelige `HA_TOKEN` fra Familieopgavers `.env`

Integrationens første udgave henter `GET /api/v1/overview` hvert 30. sekund. Den opretter fem sensorer pr. barn: coins, dagens opgaver i alt, åbne, afventende godkendelse og udførte. Sensoren "Opgaver i dag" indeholder dagens opgaver og kommentarer som attributter (op til 100); vær opmærksom på privatliv ved dashboards og historik. Nye børn registreres automatisk.

### Begrænsninger

- Kun læseadgang i denne udgave; ingen mulighed for at markere eller godkende opgaver fra Home Assistant endnu.
- Ingen WebSocket eller realtidsopdatering; data indlæses periodisk.
- Opgaver og belønninger er endnu ikke individuelle Home Assistant-entiteter.
- Ikke testet på brugerens Home Assistant-installation eller publiceret til Markedsplads.
- Installer kun mod en betroet server; HTTPS anbefales ved adgang uden for et isoleret hjemmenetværk.

Du må aldrig lægge en udfyldt `.env` eller API-nøglen på GitHub.
