# Familieopgaver: separate dashboard til børn og forældre

Version **Home Assistant 1.3.0-beta.1**, backend **16.1-beta.1**.

## Køkkenskærmen: alle fire børn – ét kort pr. barn

Dette eksempel benytter navnene på børnene frem for database-ID'er. Brug en separat **Home Assistant-bruger uden administratorrettigheder** til køkkenskærmen.

1. Åbn køkkenskærmens dashboard i Home Assistant, og vælg **Rediger dashboard**.
2. Vælg **Manuelt kort** for hvert af de fire børnekort.
3. I et dashboard, der understøtter rå YAML, kan de indgå i et grid:

```yaml
type: grid
columns: 2
square: false
cards:
  - type: custom:familieopgaver-child-card
    child_name: Gloria
  - type: custom:familieopgaver-child-card
    child_name: Gabriel
  - type: custom:familieopgaver-child-card
    child_name: Gavin
  - type: custom:familieopgaver-child-card
    child_name: Garion
```

Hvert kort viser barnets navn, coins, **dagens** opgaver og belønninger. Opgaver markeres udført med barnets adgangskode, og belønninger indløses med bekræftelse og kontrol af coins. Opgaver med krav om godkendelse får status *Afventer forælder*.

## Forældrenes egne telefoner

Opret et **andet dashboard** eller en separat visning til forældrene. Log ind med deres **egne Home Assistant-brugere**, ikke køkkenskærmens konto.

```yaml
type: custom:familieopgaver-parent-card
```

Forældrekortet viser opgaver, der afventer godkendelse, og belønninger, der afventer udlevering. Handlinger er *Godkend*, *Afvis*, *Udleveret* og *Refundér*. Når forælderen godkender en opgave, tildeler appen automatisk barnets coins.

### Adgangskontrol til forældre

Home Assistant-administratorer har automatisk forældrerettigheder i Familieopgaver.

Hvis en forælder har en almindelig HA-bruger, åbnes **Indstillinger → Enheder og tjenester → Familieopgaver → Konfigurer**. I feltet **Forældrebrugeres Home Assistant-bruger-ID'er** indtastes den/de **præcise interne bruger-ID'er**, adskilt med komma. Brug et ID fra **Indstillinger → Personer → Brugere**, ikke brugernavnet eller et person-entity-ID. Lad feltet stå tomt, hvis begge forældre allerede er administratorer.

Home Assistant kontrollerer rettigheder på backend ved hver handling. En kioskbruger, som ikke er på forældrelisten og ikke er administrator, kan ikke godkende, heller ikke ved direkte API-kald.

En skjult dashboardfane er **ikke** adgangskontrol; backendens brugertjek er den egentlige sikring.

## Ressource

Det eksisterende resource-link bruges fortsat. Opret ikke en ekstra ressource:

```
/familieopgaver/kitchen-card.js
```

Hvis Home Assistant viser "Custom element doesn't exist", genindlæs browserens dashboard og kontrollér, at integrationen er opdateret.

## Afgrænsning

Oprettelse, redigering og sletning af opgaver, belønninger og familiemedlemmer er fortsat kun i Familieopgaver-appen.

**Teststatus:** Kode og syntaks kontrolleres automatisk, men end-to-end-flow i den konkrete Home Assistant-installation skal kontrolleres efter opdatering.
