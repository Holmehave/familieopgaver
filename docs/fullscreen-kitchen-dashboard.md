# Køkkenskærm – Familieopgaver i fuld skærm

Home Assistant integration **v1.4.0-beta.1**, backend **Familieopgaver v16.2-beta.1**.

## Dashboard

Dette **erstatter** det gamle grid med fire enkeltkort. Opret et *Panel*-dashboard med **ét** kort:

```yaml
kiosk_mode:
  user_settings:
    - kiosk: true
      users:
        - dashboard
title: Familie
views:
  - title: Familie
    path: familie
    type: panel
    cards:
      - type: custom:familieopgaver-family-card
        children:
          - Gloria
          - Gabriel
          - Gavin
          - Garion
```

Kortet bruger hele den tilgængelige panelbredde. Det har fire ens kolonner på store skærme, to på mellemstore og én på telefoner; børnene får automatisk lige høje kort i hver række. Belønninger placeres nederst, så opgaver og belønninger står pænt over for hinanden.

Farver, kanter, baggrund og knapper følger Fluvy-temaet; hver avatar hentes fra Familieopgaver API. Teksten er gjort større for læsning på afstand, og særligt avatar og barnets navn er forstørret. På den store 27-tommers touchskærm bruges fire kolonner, på mindre skærme to eller én.

## Tryk på opgaver

På den betroede køkkenskærm sender **Markér udført** nu opgaven til Familieopgaver med præcis ét tryk – **ingen adgangskode og ingen ekstra bekræftelse**.

- Kræver opgaven forældregodkendelse i Familieopgaver, får den status *Afventer forælder*. Coins gives først, når forældrene godkender i **Familieopgaver-appen**.
- Uden krav om godkendelse tildeler Familieopgaver coins automatisk.
- Et dobbelttryk udbetaler ikke coins to gange.
- Belønningskøb kræver fortsat adgangskode og bekræftelse.

Opgaver oprettes/redigeres stadig i appen. Home Assistant har ingen forældregodkendelser.

## Installation – begge versioner er nødvendige

1. Opdater Docker-appen til **v16.2-beta.1** fra GitHub `main` (app.py ændret).
2. Opdater HA-integrationen til **v1.4.0-beta.1** i Markedsplads.
3. Dashboardressourcen skal være et JavaScript-modul:
   `/familieopgaver/kitchen-card.js?v=1401`.
4. Erstat det gamle fire-korts-grid med `custom:familieopgaver-family-card` som ovenfor.

**Sikkerhed:** Da opgaver nu kan markeres uden password, skal køkkenskærmen bruge en betroet, ikke-administrativ HA-bruger. `HA_CHILD_ACTION_TOKEN` skal holdes hemmelig og må ikke ligge i dashboard-YAML.

**Teststatus:** Automatiske tests og syntakskontrol er ikke en erstatning for test på den rigtige touchskærm.
