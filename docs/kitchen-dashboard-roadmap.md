# Home Assistant – projektplan for køkkenskærm

Dette repository indeholder en beta-integration i `custom_components/familieopgaver`. Den eksisterende version læser `GET /api/v1/overview` hvert 30. sekund.

## Læsefunktioner (næste beta)

Hvert barn får separate sensorer for coins, antal dagens opgaver og status. Der oprettes derudover sensorer for de enkelte **opgaver** med status `open`, `pending`, `done`, samt de enkelte **belønninger** med status `available`, `insufficient_coins`, `inactive`, `not_eligible`. Opgaver og belønninger har stabile ID'er, ikon-sti og relevante attributter.

## Kommende handlinger

Børn må markere opgaver som udført og indløse belønninger fra køkkenets skærm efter sikker identifikation og bekræftelse. Forældre får separat adgang til godkendelse, afvisning, coin-justering og udlevering/refundering. **Ingen oprettelse, ændring eller sletning af personer, opgaver eller belønninger i Home Assistant.**

Alle handlinger skal udføres med server-side validering i Familieopgaver og gerne genbruge eksisterende transaktioner; adgang skal være rollebegrænset. Kiosk-brugeren må ikke have en global admin-token.

## Installation

Brug Markedsplads og det brugerdefinerede repository `https://github.com/Holmehave/familieopgaver`. Den nye kode i denne branch er endnu ikke frigivet; vent med at opdatere den kørende installation.

## Status

Kun læseændringer er implementeret i denne branch. Kode er endnu ikke testet på den kørende Home Assistant.
