# Fluvy-styret design – Familieopgaver

Fra Home Assistant-integration **1.3.2-beta.1** følger børnekortene det aktive Home Assistant-tema, især **Fluvy**.

- Fluvys accentfarve bestemmer **coins, interaktive elementer og fremhævelser**.
- Fluvys overflade, kantfarver og dæmpede flader bruges i kortenes baggrund, rækker og avatarer.
- Fluvys statusfarver bruges til advarsler og fejl, og dens egne lys-/mørkeindstillinger virker via CSS-variabler.
- Knapper har god kontrast via `--fluvy-accent-on-fill` og `--fluvy-accent-fill`.
- Home Assistants standard CSS-variabler bruges som fallback, hvis Fluvy ikke er aktiv.
- Temaændringer i Fluvy kræver ikke ændringer i YAML eller appserveren.

Det er **Fluvy i Home Assistant**, der skal vælge farvetema, accent og lyst/mørkt udseende, ikke Familieopgaver-appen.

## Køkkenskærmen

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

Hvert kort viser barnets avatar og saldo samt dagens opgaver og belønninger.
Et tryk på en opgave sender handlingen til **Familieopgaver API**. Kun opgaver med **Kræv forældregodkendelse** slået til afventer forælder; godkendelsen foretages i **Familieopgaver-appen** og aldrig i Home Assistant.

Designet læser de offentliggjorte Fluvy-designvariabler beskrevet i `acosta290/fluvy/docs/theme.md`; API-kald, sikkerhed og database er uændrede.

Bemærk: Der er endnu ikke foretaget manuel visuel kontrol på den konkrete touchskærm.
