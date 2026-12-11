# Troldefejringer – fælles for app og Home Assistant

App **16.4-beta.1**, Home Assistant-integration **1.5.4-beta.1**.

## Billeder

De tre godkendte avatarinspirerede troldeillustrationer ligger i appen:

- `/pwa/celebration-complete.webp`: glad trold med tommeltot og konfetti.
- `/pwa/celebration-requested.webp`: trold med gylden besked.
- `/pwa/celebration-approved.webp`: større trold med åben skattekiste.

Alle har transparent baggrund. Appen oplyser deres URL'er som `celebration_icons` fra `GET /api/v1/overview`. Home Assistant henter billederne server-side, validerer deres paths og MIME-type, cacher dem og sender data-URI'er til køkkendashboardet. Browseren åbner aldrig Docker-appens private HTTP-adresse direkte.

## Hændelser

| Hændelse | Fejring | Udløsning |
|---|---|---|
| Opgave udført | Godt klaret! | Når `complete` er gemt |
| Belønning ønsket | Ønske sendt! | Når barnet har sendt `redeem`-anmodning |
| Belønning godkendt | Belønning godkendt! | Når forælder godkender i appen |

I appen vises animationen efter vellykket handling og redirect. I Home Assistant vises de to første efter API-succes og den store skattekiste ved overgang fra `requested` til `pending` i live data. **Godkendte historiske belønninger udløser ikke fejring på første indlæsning.** Home Assistant viser fejring på det relevante barns kort, ikke på hele skærmen.

Appens børnevisning bruger nu samme forældregodkendelsesflow til belønninger som HA-dashboardet: ved `redeem` skabes en `requested`-anmodning, som ikke trækker coins. Først når forælder godkender, trækkes coins. Forældres direkte indløsning i appen er fortsat tilladt.

Animationerne varer ca. 2,8 sekunder, virker uden eksterne biblioteker, og respekterer `prefers-reduced-motion`.

## Udrulning

Begge dele skal opdateres:

1. Opdater Docker-appens kildefiler og hele `pwa/`-mappen fra GitHub, genbyg containeren.
2. Opdater HA-integrationen til **1.5.4-beta.1** i Markedsplads og genstart Home Assistant.
3. Genindlæs browserens dashboard. HA-ressourcen versionsopdateres automatisk.
