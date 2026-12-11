# Familieopgaver

Dansk, selvhostet familieapp med opgaver, coins, belønninger og Home Assistant-integration.

## Funktioner

- Opgaver til børn, gentagelser, ugentlig rotation, kommentarer og tidsrum.
- Opgavegodkendelse, coins, belønninger og indløsningshistorik.
- PWA til mobiltelefoner og tablets.
- Docker-installation og REST API.
- Custom integration til Home Assistant gennem Markedsplads.

## Docker-installation

1. Kopiér `.env.example` til `.env`.
2. Indstil `ADMIN_PASSWORD`, `BIND_IP` og eventuelle API-nøgler.
3. Kør:

```bash
cp .env.example .env
chmod 600 .env
nano .env
docker compose up -d --build
docker compose ps
```

Standardport er `8097`. Brugerdata opbevares i det navngivne Docker-volume `familiedata`. Brug **ikke** `docker compose down -v` ved almindelige opdateringer.

## Home Assistant – Markedsplads

Tilføj `https://github.com/Holmehave/familieopgaver` som et brugerdefineret integrationsrepository i Markedsplads, og installér **Familieopgaver**. Under **Indstillinger → Enheder og tjenester** angives serveradresse og `HA_TOKEN` fra `.env`.

Læseintegrationen viser coins, opgaver og belønninger. Den interaktive køkkenskærm er under udvikling.

## API

Læse-API'et er tilgængeligt med `Authorization: Bearer <HA_TOKEN>`:

```bash
curl -H "Authorization: Bearer DIN_API_NØGLE" \
  http://DIN-SERVER:8097/api/v1/overview
```

Den udvidede v16.1-kode indeholder særskilte skrivehandlinger med egne børne- og forældrenøgler. Se [API-dokumentation](docs/api-v16.1-actions.md). Aktiver ikke skriveadgang på en offentligt tilgængelig eller ukontrolleret kiosk uden adgangskontrol.

## Sikkerhed

Læg **aldrig** `.env`, API-nøgler, adgangskoder, databaser, backupfiler eller private certifikater på GitHub. Sørg for HTTPS på netværk uden for husstanden.

## Projektstatus

Appen og Home Assistant-integrationens nye funktioner afprøves fortsat. Oprettelse og redigering af opgaver, belønninger og medlemmer skal ske i selve appen – ikke fra Home Assistant. Licens tilføjes efter kontrol af rettighederne til kode og grafik.
