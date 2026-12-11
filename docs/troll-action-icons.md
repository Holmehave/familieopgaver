# Troldeikoner til køkken-dashboardet

Denne opdatering indeholder to nye avatarinspirerede handlingsikoner, der ligger **i Familieopgaver-appen**, ikke i Home Assistant:

- `/pwa/thumb-troll.png`: grøn troldetommeltot til **Udført**.
- `/pwa/redeem-troll.png`: troldepung med gylden mønt til **Indløs**.

Appen annoncerer begge billeder gennem `GET /api/v1/overview` i feltet `action_icons`. Home Assistant-integrationen henter billederne via den eksisterende serverforbindelse og viser dem på knapperne. Den browser, der viser det HTTPS-baserede dashboard, behøver ikke direkte adgang til appens lokale HTTP-adresse.

**Versionskrav:** App v16.3-beta.2 og Home Assistant-integration v1.5.1-beta.1. Begge skal opdateres, for at billederne kommer frem. Med en ældre app vises de eksisterende tekstknapper som fallback.

**Adfærd:** Begge knapper kræver kun ét tryk, uden adgangskoder eller ekstra dialoger. Opgaver følger fortsat deres **Kræv forældregodkendelse**-indstilling i Familieopgaver. En belønning oprettes som **Afventer forældregodkendelse**, og coins trækkes **først**, når en forælder godkender anmodningen i Familieopgaver-appen. Afvisning trækker ingen coins.

**Design:** Begge billedknapper får deres baggrund, kant og radius fra Fluvys designvariabler. Ikonerne er originalt troldeinspireret PNG-illustrationer med gennemsigtig baggrund, der kan vedligeholdes i appens `pwa`-mappe. Dashboardet skal ikke ændres; ressourcens versionering varetages af integrationen.
