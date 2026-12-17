# Moatpicker (consumentenversie van Lazy Theta) — ontwerp

**Naam (besluit 2026-12-17): Moatpicker**, met een specht als logo/mascotte (geduldig tikken tot je onder de schors de waarde vindt; picker/pecker-knipoog zonder "pecker" in de naam). `moatpicker.com` was op 2026-12-17 niet geregistreerd (Verisign RDAP); de eigenaar koopt hem zelf. De naam Lazy Theta blijft voor de eigen wheel-app.

Status: concept, 2026-12-17. Gekozen aanpak: **B** (nieuwe omgeving, nieuwe snelle voorkant, bestaande rekenkern).

## Waarom

Lazy Theta loopt vast op vertrouwen: nieuwe gebruikers willen hun broker (Tastytrade, IBKR, Trading 212) niet koppelen aan een app die ze niet kennen, en de huidige app begint precies met die vraag ("Connect Tastytrade, IBKR or Trading 212 …"). Daarnaast voelt de Streamlit-app traag; meerdere meetrondes hebben dat niet opgelost, omdat elke klik het hele script (12.600 regels) opnieuw draait.

Moatpicker draait om **stockpicking**, niet om brokerbeheer. De gebruiker geeft Moatpicker geen toegang tot zijn geld, maar koppelt **zijn eigen AI (Claude of ChatGPT)** aan **zijn eigen, lege database**. In die chat laat hij aandelen analyseren; de AI schrijft de analyse weg; de app toont wat er staat.

## Doelen

- Een gebruiker kan zonder brokerkoppeling beginnen: account → lege lijst → AI koppelen → eerste analyse.
- De gebruiker bepaalt zelf welke tickers geanalyseerd worden.
- De analyse wordt gemaakt door de AI van de gebruiker (diens abonnement betaalt het rekenwerk), via een MCP-server die de Lazy Theta-methode afdwingt (prompts, DCF-opbouw, opslag).
- Werkt met Claude (custom connector). ChatGPT volgt als gepubliceerde plugin.
- De app voelt snel: navigeren tussen lijst en ticker zonder merkbare wachttijd.

## Niet-doelen (nu)

- Brokerkoppeling, portefeuille, Results, Holdings, opties/wheel.
- Analyses door de server zelf laten maken (geen Claude-API-kosten voor Moatpicker).
- Automatisch gegenereerde aannames in code (sinds 2026-07-09 bewust gestopt; blijft zo).
- Screener, Aspirant-pijplijn, prijsalerts, reminders.
- Migratie van bestaande Lazy Theta-gebruikers of -data.

## Anti-doelen

- Elke stap die weer voelt als "geef ons toegang tot je account/geld" in de eerste minuten.
- Een gebruiker die andermans data ziet (strikte scheiding per user, RLS).
- Een tweede trage app.

## Randvoorwaarden

- **Aparte omgeving**: nieuw Supabase-project, nieuwe MCP-service, nieuwe voorkant, eigen domein. Raakt de bestaande Lazy Theta (lazytheta.io, `lazytheta-mcp` op Cloud Run, Supabase-project) niet.
- **ChatGPT** (OpenAI-docs, dec 2026): een eigen MCP-URL toevoegen kan officieel alleen op Business/Enterprise/Edu. Consumenten bereik je via een **gepubliceerde plugin** in de directory: identiteitsverificatie, privacy policy/voorwaarden/support-URL's, testcases, demovideo, demo-account zonder MFA, review. Geen abonnementen verkopen via de plugin. **Een OpenAI-platformproject met EU-dataresidentie kan geen MCP-plugin indienen** (gaat over de instelling van het OpenAI-project, niet over waar Supabase draait). Tools moeten `readOnlyHint`/`destructiveHint`/`openWorldHint` zetten.
- **MCP-eisen** (beide AI's): remote HTTPS, streamable HTTP op `/mcp`, OAuth 2.1 volgens de MCP-auth-spec (PKCE S256, DCR of CIMD, `/.well-known/oauth-protected-resource`, 401 + `WWW-Authenticate`, `offline_access` voor refresh). De bestaande Supabase-OAuth-brug (`mcp_auth.py`) doet dit grotendeels al.
- Feiten mogen automatisch: EDGAR-financials, koers, risicovrije rente, belasting, sectornaam (zie bestaand beleid).
- Discontovoet = vaste hurdle 9 % (bestaand beleid), DCF op nominale basis.

## Aanpak (gekozen: B)

| | Aanpak | Afweging |
|---|---|---|
| A | Huidige Streamlit-app + MCP kopiëren, brokerdelen eruit | Snel live (dagen), maar blijft traag en sleept 12.600 regels mee |
| **B** | **Nieuw Supabase-project + slanke MCP (hergebruikt rekencode) + nieuwe Next.js-voorkant op Vercel** | **Weken werk, maar snel en schoon; rekenkern blijft** |
| C | Alleen MCP, resultaten alleen in de chat | Geen eigen plek om je lijst terug te zien — en die plek is het product |

B gekozen door de gebruiker: snelheid én een schone consumentenomgeving.

## Architectuur

```
Claude / ChatGPT  ──OAuth + MCP──▶  consumer-MCP (Cloud Run, Python)
                                        │  hergebruikt: dcf_calculator, gather_data (EDGAR),
                                        │  valuation_lenses, prescan_prompts, config-schema
                                        ▼
                                  Supabase (nieuw project): auth + per-user tabellen (RLS)
                                        ▲
Browser ──▶ Next.js-app (Vercel) ───────┘  leest via Supabase-client (RLS), schrijft alleen
                                           gebruikersacties (ticker toevoegen/verwijderen, categorie)
```

- **De app rekent niet.** Alle waarderingen zijn opgeslagen resultaten die de MCP heeft berekend en weggeschreven. Daardoor is de voorkant snel en hoeft er geen Python achter de app.
- **De MCP is de enige schrijver van analyses** en past dezelfde regels toe als nu (`save_to_watchlist` merge-gedrag, verplichte velden, sector_betas-gewichten).

## Onderdelen

### 1. Database (nieuw Supabase-project)
- Tabellen minimaal: `watchlist_configs` (per user per ticker, config + opgeslagen waarderingsresultaat), `prescan_sections` of de bestaande vorm binnen de config, `user_prefs`.
- RLS op alles: `user_id = auth.uid()`.
- Nieuwe gebruiker = lege lijst.

### 2. Consumer-MCP (Cloud Run)
Slanke toolset, alleen stockpicking. Voorstel:
- Lezen: `get_watchlist`, `get_config`, `get_fundamentals`, `get_prescan_prompts`, `get_prescan_sections`, `tickers_missing_section`
- Schrijven: `build_dcf_config`, `save_to_watchlist`, `save_prescan_section`, `update_valuation_inputs`, `update_dcf_scenario_adjustments`, `update_lens_weights`, `refresh_peer_multiples`, `calculate_valuation`, `calculate_multi_lens_valuation`, `set_category`, `set_premortem`, `set_robustness`
- Weg: alle `t212_*`, screener/aspirant, alerts, reminders, `refresh_all_valuations`.
- Elke tool krijgt de hint-annotaties die OpenAI eist.
- Eén "begin hier"-tool of serverinstructie die de AI vertelt hoe een volledige analyse verloopt (volgorde: fundamentals → DCF → prescan-secties → opslaan), zodat Claude en ChatGPT dezelfde werkwijze volgen.

### 3. Voorkant (Next.js op Vercel)
- Login (Supabase Auth).
- **Onboarding**: stap-voor-stap "koppel je AI": connector-URL kopiëren, instructie voor Claude, (later) link naar de ChatGPT-plugin, voorbeeldzin om je eerste ticker te laten analyseren.
- **Mijn lijst**: tickers met fair value vs koers, marge van veiligheid, categorie, status (feiten klaar / analyse bezig / compleet).
- **Tickerpagina**: samenvatting + de bestaande vraagkaart-tabs (Valuation, Growth, Moat, Thesis, Management, …), gevuld uit opgeslagen data.
- Ticker toevoegen in de app = lege rij met feiten (EDGAR/koers); de analyse vraagt de gebruiker daarna in zijn AI.

### 4. ChatGPT-plugin (fase 3)
- Indienen via platform.openai.com/plugins met alle reviewmaterialen.
- Vereist publieke privacy policy, voorwaarden, supportpagina, demo-account zonder MFA.

## Beslissingen van de ontwerper (te controleren)

- **Feiten en koersen aan de app-kant**: de consumer-MCP-service krijgt naast `/mcp` een klein, met Supabase-JWT beveiligd HTTP-endpoint `POST /tickers` dat bij "ticker toevoegen" in de app de EDGAR-feiten en koers ophaalt en de rij aanmaakt. Koersen blijven actueel via een Cloud Run Job naar het voorbeeld van de bestaande prijsjob (`Dockerfile.prices`, Nasdaq → Frankfurt-keten, géén Yahoo: geblokkeerd op cloud-IP's), bijvoorbeeld elk uur tijdens beursuren. De app leest koers en fair value uit Supabase en rekent marge van veiligheid zelf uit (simpele deling, geen model).
- **Fase 1 is intern**: alleen de eigenaar gebruikt de consumer-MCP in Claude; aanmelden van nieuwe gebruikers (e-mail/magic link via Supabase) komt met fase 2, samen met privacy policy en voorwaarden.
- **Prompts liggen vast**: één gedeelde, door Moatpicker beheerde promptbibliotheek (niet per gebruiker bewerkbaar), zodat Claude en ChatGPT dezelfde methode volgen.
- **Correcties wel toegestaan**: `update_fundamentals` gaat mee in de toolset (per-ticker overrides als EDGAR iets mist of fout heeft), anders strandt een analyse op slechte data.

## Lancering op gratis tiers (besluit gebruiker, 2026-12-17)

Eerst gratis lanceren en op gratis tiers blijven tot er betaald wordt of limieten vollopen:
- **Supabase Free**: actief gehouden door de uurlijkse koersjob; nachtelijke export als eigen back-up (Free heeft geen back-ups); controleren dat er ruimte is voor een extra gratis project (max. 2 actief); Resend (gratis) als SMTP voor inlogmails.
- **Vercel Hobby** zolang er geen betaling of advertenties zijn; bij betaald → Pro.
- **Cloud Run** binnen het gratis tegoed, min-instances 0 (koude start van enkele seconden geaccepteerd); GCP-project moet aan een open betaalaccount hangen.
- **Domein**: `moatpicker.com` (≈ €10–15/jaar, door de eigenaar zelf te kopen); app op `moatpicker.com`, MCP later op `mcp.moatpicker.com`. Fase 1 gebruikt de run.app-URL.
- Verdienmodel v1: gratis, met een limiet per gebruiker (voorstel: 10 tickers) tegen misbruik.

## Ontwerperskeuzes voor de nog open punten (gebruiker kan corrigeren)
- **Markten v1: alleen VS (EDGAR-filers)**; andere tickers krijgen een nette melding.
- **Tickerpagina v1: alleen opgeslagen inhoud** (waardering + vraagkaarten); grafieken met financials/historie later.

## Fasering
1. Database + consumer-MCP; werkt end-to-end in Claude (analyse maken en teruglezen in de chat).
2. Next.js-voorkant: login, onboarding, lijst, tickerpagina.
3. ChatGPT-plugin indienen.

## Open voor de bouwer
- Precieze tabelvorm (bestaand `watchlist_configs`-schema overnemen vs normaliseren).
- Hoe de rekencode gedeeld wordt tussen het oude en nieuwe project (kopie vs gedeeld pakket).
- Welke vraagkaart-tabs in v1 meegaan.
