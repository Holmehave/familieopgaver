# Køkkenskærm med avatar og godkendelser i Familieopgaver

Hvert barn får sit eget kort på køkkenskærmen, som henter navn, troldeavatar, saldo, dagens opgaver og belønninger direkte fra **Familieopgaver-appen via dens API**.

Opgaver markeres udført i Home Assistant-grænsefladen, men **Home Assistant registrerer ikke selv godkendelser eller coins**: alle handlinger udføres i Familieopgavers database gennem API'et.

- Har opgaven **Kræv forældregodkendelse** slået til i Familieopgaver, får den status *Afventer forælder*. Coins gives først, når en forælder godkender i **Familieopgaver-appen** på sin telefon.
- Har opgaven **ikke** krav om godkendelse, registrerer Familieopgaver den straks som udført og giver coins automatisk.
- Ved køb kontrollerer Familieopgaver belønningens målgruppe og saldo, trækker coins og gemmer indløsningen.
- Børnenes handlinger kræver deres egne adgangskoder. Forældrekontoens API-nøgle er ikke påkrævet til børnekortene.
- Der er ingen forældregodkendelsesknap eller forældredashboard i Home Assistant. Forældre logger direkte på den eksisterende Familieopgaver PWA på deres telefoner.

Børnekortet `custom:familieopgaver-child-card` kan eksempelvis bruges fire gange:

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

Kortets billeder hentes fra `/pwa/art/` via Home Assistant-serveren og leveres til Lovelace som sikre billeddata. Hvis et billede mangler, vises barnets initial.

**Opdatering:** Home Assistant-integration v1.3.1-beta.1. Backendens oprindelige godkendelsesindstilling er uændret; den nødvendige handling `POST /api/v1/actions/complete` findes allerede i Familieopgaver v16.1.

**Teststatus:** Kontrol af Python/JavaScript-kode og API-tests på GitHub; afprøvning på den faktiske køkkenskærm mangler.
