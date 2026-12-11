# Familieopgaver

Dansk, selvhostet familieapp til opgaver, coins og belønninger. Børn har egne logins; voksne administrerer familiemedlemmer, opgaver og belønninger. Appen er en installerbar PWA og leveres til Docker.

> **Status:** Import af v16.0 fra eksisterende installation. Kildekoden skal tilføjes og kontrolleres, før branchen flettes ind i `main`.

## Funktioner

- Opgaver med tilknyttede børn, datoer, gentagelser, rotation, tidspunkter og kommentarer.
- Forældregodkendelse og historik over udførte opgaver.
- Coins pr. familiemedlem og indløsning af belønninger.
- Dansk brugerflade med avatarer og ikoner.
- Læse-API til Home Assistant under `/api/v1/` med Bearer-token.

## Installation

1. Kopiér `.env.example` til `.env`.
2. Angiv en stærk `ADMIN_PASSWORD` og eventuelt `HA_TOKEN`.
3. Sæt `BIND_IP` til serverens relevante lokale IP-adresse, hvis appen skal tilgås fra andre enheder.
4. Start med `docker compose up -d --build`.

```bash
cp .env.example .env
chmod 600 .env
nano .env
docker compose up -d --build
docker compose ps
```

Standardport: `8097` (kan ændres i `.env`). Appens data gemmes i et navngivet Docker-volume. Tag backup af volumen før opdatering; brug ikke `docker compose down -v`, medmindre du ønsker at slette data.

### Home Assistant API

Angiv `HA_TOKEN` i `.env` og genopret containeren. Brug headeren `Authorization: Bearer <token>`:

```bash
curl -H "Authorization: Bearer DIN_API_NØGLE" \
  http://DIN-SERVER:8097/api/v1/overview
```

API'et giver aktuelt læseadgang. Der er endnu ikke en udgivet dedikeret Home Assistant-integration.

## Sikkerhed

**Upload aldrig `.env`, familiedatabaser, sikkerhedskopier, personlige oplysninger eller private certifikater.** Kun `.env.example` med tomme værdier hører til i Git. Brug HTTPS via en betroet reverse proxy, hvis appen tilgås uden for dit lokale netværk.

## Udvikling

Planen er at gøre både Docker-appen og Home Assistant-integrationen til vedligeholdte open source-projekter. En licens tilføjes først, når rettighederne til kode og grafik er gennemgået.
