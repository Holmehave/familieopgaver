# Køkkenskærm – interaktive handlinger i Home Assistant (udviklingsversion)

Dette er **v1.2.0-beta.1**, udviklingsbranch `ha-actions-kitchen-v1`. Ikke frigivet til Markedsplads og endnu ikke testet på en faktisk HA-installation.

## Kræver først API v16.1 på appserveren

REST-handlingerne `/api/v1/actions/complete`, `redeem`, `approve`, `reject`, m.fl. findes kun i API-udviklingsbranchen `api-v16-1-actions`. **Opdater ikke Home Assistant-integration til denne version, før API-serveren også er opdateret.**

På appserveren skal tre forskellige adgangsnøgler bruges:
- `HA_TOKEN`: den eksisterende læsenøgle.
- `HA_CHILD_ACTION_TOKEN`: særskilt token til børn.
- `HA_PARENT_ACTION_TOKEN`: særskilt token til forældrefunktioner.

Brug unikke, stærke, tilfældige tokens. Forældrenøglen er følsom og må aldrig placeres i et offentligt dashboard eller på en browserenhed. Børnenes almindelige password indtastes ved handlingen; det gemmes ikke af kortet.

## Home Assistant: konfiguration

Efter opdatering af integrationen:
1. Åbn **Indstillinger → Enheder og tjenester → Familieopgaver → Konfigurer**.
2. Udfyld **API-nøgle til børnehandlinger** fra `HA_CHILD_ACTION_TOKEN`. Parent-token er valgfrit.
3. Ved forældrefunktioner udfyldes desuden **API-nøgle til forældrehandlinger**. Disse kræver en administratorkonto i Home Assistant.

## Køkkenkort

1. Under Home Assistant dashboards → ressourcer tilføjes URL'en `/familieopgaver/kitchen-card.js`, ressourcetype **JavaScript-modul**.
2. Opret et nyt manuelt kort i det relevante dashboard:

```yaml
type: custom:familieopgaver-kitchen-card
```

Kortet viser familiemedlemmer, coins, dagsopgaver med kommentarer og tilgængelige belønninger.
Børn kan udføre opgaver eller indløse belønninger med deres egen app-adgangskode. Bekræftelsesdialogen viser den valgte handling og pris.
Forældre med administratorrolle i HA kan godkende/afvise ventende opgaver (kræver separat forældrenøgle).

## Sikkerhed

Køkkenskærmen bør benytte en separat HA-bruger **uden administratorrettigheder**. Handlinger valideres altid af app-serveren; klienten kan ikke oprette eller redigere opgaver, belønninger eller familiemedlemmer. Brug HTTPS mellem HA og appserveren, hvis du vil beskytte barnets adgangskode på netværket.

**Kendt begrænsning:** Nuværende design bruger browserens adgangskodeprompt for hver handling og er en funktionsbeta. Historik, belønningsudlevering og coinjustering er endnu ikke bygget ind i kortet. Der er endnu ikke udført en end-to-end-installationstest.

## Kilder

Kildekode: `custom_components/familieopgaver/kitchen.py` (WS-bro), `kitchen-card.js` (kort), samt API v16.1 i appen.
