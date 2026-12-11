# Familieopgaver

Dansk, selvhostet familieapp til opgaver, coins og belønninger.

## Home Assistant – Marketplace

Integrationen kan installeres som et **brugerdefineret repository** i Home Assistant 2026.11 eller nyere:

1. Åbn **Indstillinger → Markedsplads → Tilføj fra link**.
2. Indsæt `https://github.com/Holmehave/familieopgaver`.
3. Vælg **Integration**, hvis du bliver bedt om typen, og tryk **Tilføj**.
4. Åbn Familieopgaver i Markedsplads og vælg **Installér**.
5. Hvis Home Assistant beder om genstart, så genstart. Tilføj derefter integrationen under **Indstillinger → Enheder og tjenester**.
6. Angiv Familieopgavers URL (for eksempel `http://DIN-SERVER:8097`) og den `HA_TOKEN`, der er konfigureret på app-serveren.

**Beta:** Første udgave er ikke testet på brugerens Home Assistant. Den er kun til læsning og opdaterer coins og status for dagens opgaver hvert 30. sekund.

## API

Integrationen anvender `GET /api/v1/overview` med `Authorization: Bearer <token>`. Den originale Docker-app udvikles i samme projekt; kildekodeimporten ligger foreløbig på branchen `import-v16.0`.

## Sikkerhed

Læg aldrig `.env`, API-nøgler, loginoplysninger, databasefiler eller sikkerhedskopier på GitHub. Brug helst lokal netværksadgang mellem Home Assistant og app-serveren.

## Status

Version 1.0.0-beta.1 af Home Assistant-integrationen. Planlagte udvidelser omfatter flere entiteter, handlinger (godkend, indløs, redigér) og realtidsopdatering.
