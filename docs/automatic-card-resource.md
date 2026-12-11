# Automatisk Lovelace-ressource efter Marketplace-opdateringer

Fra **Home Assistant-integration v1.4.2-beta.1** registrerer og vedligeholder Familieopgaver selv dashboardressourcen.

## Sådan virker det

Ved start læser integrationen sit versionsnummer fra `manifest.json` gennem Home Assistants integration loader og registrerer:

```
/familieopgaver/kitchen-card.js?v=<integrationsversion>
```

Derfor skifter ressourceadressen automatisk, når en ny integration er installeret og Home Assistant er genstartet. Browseren indlæser den nye JavaScript-fil ved næste almindelige genindlæsning af siden.

Eksisterende manuelle ressourcer med en URL, der starter på nøjagtigt `/familieopgaver/kitchen-card.js`, også de tidligere `?v=1401` og `?v=1411`, **opdateres på samme ressource-ID**. Eventuelle ekstra dubletter til samme eksakte fil fjernes; andre ressourcer røres ikke.

## Fremtidig opdatering

1. Installer den nye Familieopgaver-version i Home Assistant **Markedsplads**.
2. Genstart Home Assistant, hvis installationen kræver det.
3. Genindlæs køkken-dashboardet normalt.

**Du skal ikke længere ændre JavaScript-ressourceadressen manuelt.**

### Bemærk om YAML-ressourcer

Automatisk opdatering understøttes kun, når Home Assistant bruger **Lovelace resource mode: storage** (standarden, hvis Ressourcer styres fra brugergrænsefladen). Har du i stedet konfigureret `lovelace: resource_mode: yaml` i `configuration.yaml`, er ressourcerne skrivebeskyttede og skal fortsat håndteres i YAML.

Dashboardet selv må gerne være redigeret i rå YAML; det er **ressource-tilstanden**, ikke dashboardets redigeringsmetode, der afgør det.

Ingen ændring i Docker-appens API, børneavatarer, Fluvy-design eller godkendelsesforløb.
