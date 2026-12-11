# Troldeikoner til køkken-dashboardet

Denne opdatering indeholder to fælles handlingsikoner, der ligger **i Familieopgaver-appen**, ikke i Home Assistant:

- `/pwa/thumb-troll.svg`: grøn troldetommeltot til **Udført**.
- `/pwa/redeem-troll.svg`: troldepung med gylden mønt til **Indløs**.

Appen annoncerer begge billeder gennem `GET /api/v1/overview` i feltet `action_icons`. Home Assistant-integrationen henter billederne via den eksisterende serverforbindelse og viser dem på knapperne. Den browser, der viser det HTTPS-baserede dashboard, behøver ikke direkte adgang til appens lokale HTTP-adresse.

**Versionskrav:** App v16.3-beta.1 og Home Assistant-integration v1.5.0-beta.1. Begge skal opdateres, for at billederne kommer frem. Med en ældre app vises de eksisterende tekstknapper som fallback.

**Adfærd:** Udført kræver fortsat kun ét tryk; hvis opgaven kræver forældregodkendelse, sker godkendelsen efterfølgende i Familieopgaver-appen. Indløsning kræver fortsat bekræftelse og barnets adgangskode, da det koster coins.

**Design:** Begge billedknapper får deres baggrund, kant og radius fra Fluvys designvariabler. Ikonerne er originalt troldeinspireret SVG-illustrationsmateriale, der kan vedligeholdes i appens `pwa`-mappe. Dashboardet skal ikke ændres; ressourcens versionering varetages af integrationen.
