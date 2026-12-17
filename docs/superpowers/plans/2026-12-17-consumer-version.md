# Moatpicker — overstapplan + fase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Een aparte consumentenomgeving waarin een gebruiker zijn eigen AI (eerst Claude) koppelt aan een eigen, lege database en daar Amerikaanse aandelen laat analyseren volgens de Lazy Theta-methode, onder de naam **Moatpicker**. Dit document geeft de hele overstap in fasen en werkt fase 1 (database + consumer-MCP) uit tot taken.

**Architecture:** Nieuw Supabase-project (alleen `watchlist_configs` en `user_prefs`, RLS per user). Nieuwe Cloud Run-service `moatpicker-mcp` uit deze repo, die de bestaande rekencode (`mcp_server.py`-impl's, `gather_data`, `dcf_calculator`, `valuation_lenses`) hergebruikt maar een eigen, slanke toollijst, eigen OAuth-signing key en eigen branding heeft. De bestaande Lazy Theta (lazytheta.io, `lazytheta-mcp`) blijft ongewijzigd draaien.

**Tech Stack:** Python 3.13, Starlette + uvicorn, Supabase (Postgres + Auth), Google Cloud Run (europe-west4, project `stock-analysis-489016`), pytest, ruff. Fase 2: Next.js op Vercel.

**Spec:** `docs/superpowers/specs/2026-12-17-consumer-version-design.md`

## Overstap in fasen

| Fase | Wat | Klaar als | Plan |
|---|---|---|---|
| **1** | Nieuw Supabase-project + consumer-MCP op Cloud Run | Eigenaar koppelt de MCP in Claude, voegt MSFT toe, laat een volledige analyse maken en leest die terug; niet-VS-ticker en 11e ticker worden netjes geweigerd | **Dit document** |
| 2 | Next.js-app op Vercel (`moatpicker.com`; MCP op `mcp.moatpicker.com`): login + aanmelden, onboarding "koppel je AI", lijst, tickerpagina (alleen opgeslagen inhoud); `POST /tickers`-endpoint op consumer-mcp; uurlijkse koersjob; nachtelijke export; Resend als SMTP; privacy policy + voorwaarden | Een nieuwe gebruiker kan zich zelf aanmelden en zonder hulp tot zijn eerste analyse komen | Apart plan, na fase 1 |
| 3 | ChatGPT-plugin indienen (verificatie, reviewmateriaal, demo-account zonder MFA) | Plugin gepubliceerd in de directory | Apart plan |

Lazy Theta (lazytheta.io) blijft al die tijd draaien voor de eigenaar. Er wordt niets gemigreerd; wat er met de oude app gebeurt is een besluit na fase 2.

## Global Constraints

- Alleen VS: een ticker wordt alleen toegevoegd als hij in EDGAR's tickerlijst staat **en** het bedrijf 10-K's indient (geen 20-F/40-F-filers).
- Maximaal **10 tickers per gebruiker** (gratis v1).
- Prompts: één gedeelde bibliotheek (`prescan_prompts`-defaults), nooit per gebruiker opgeslagen of bewerkt.
- Discontovoet = vaste hurdle 9 %, DCF nominaal — bestaand gedrag van de rekencode, niet aanpassen.
- Geen Yahoo-aanroepen op de kritieke route (geblokkeerd op cloud-IP's); koersen via de bestaande `quotes`-keten.
- Gratis tiers: Supabase Free, Cloud Run `--min-instances 0`, regio `europe-west4`.
- Consumer-MCP heeft een **eigen** `JWT_SIGNING_KEY` (niet die van `lazytheta-mcp` of notes-mcp) en eigen `SUPABASE_*`-variabelen van het nieuwe project.
- Wijzigingen aan gedeelde modules (`mcp_server.py`, `mcp_auth.py`, `lazytheta-mcp-cloudrun/mcp_handler.py`) laten het gedrag van de bestaande `lazytheta-mcp` gelijk: alle bestaande tests blijven groen.
- Voor elke commit: `python3 -m ruff check .` en `python3 -m pytest test_tastytrade_api.py test_ibkr_api.py lazytheta-mcp-cloudrun/test_app.py consumer-mcp-cloudrun/ -q` groen.

## Review Focus

1. **Gebruiker A ziet nooit data van gebruiker B** — elke tool-aanroep gebruikt de `user_id` uit de JWT, en RLS blokkeert directe toegang. Test in Task 1 (RLS) en Task 5 (dispatch geeft de juiste `user_id` door).
2. **Niet-VS-ticker of tikfout** (`ASML`, `ENX.PA`, `XXXX`) → duidelijke melding, niets opgeslagen. Test in Task 4 en Task 5.
3. **11e ticker** → geweigerd met uitleg; een ticker die al op de lijst staat opnieuw toevoegen telt niet mee en overschrijft niets. Test in Task 4 en Task 5.
4. **Tools van de oude app** (`t212_positions`, `add_aspirant`, `refresh_all_valuations`, `add_price_alert`) zijn niet aan te roepen op de consumer-endpoint. Test in Task 5.
5. **Gedeelde prompts schrijven nooit naar `user_prefs`** en werken ook als een gebruiker nog geen `user_prefs`-rij heeft. Test in Task 3.

---

### Task 1: Nieuw Supabase-project met schema en RLS

**Files:**
- Create: `consumer-mcp-cloudrun/supabase/0001_init.sql`
- Create: `consumer-mcp-cloudrun/supabase/check_rls.sql`

**Interfaces:**
- Produces: Supabase-project "moatpicker" (regio EU, Free) met tabellen `watchlist_configs` en `user_prefs` en de view `watchlist_configs_no_notes` (gebruikt door `config_store.load_all_configs(include_ai_notes=False)`), kolommen identiek aan het huidige project zodat `config_store.py` ongewijzigd werkt. Env-waarden `SUPABASE_URL`, `SUPABASE_ANON_KEY` (publishable), `SUPABASE_SERVICE_KEY` (secret) voor Task 7.

- [ ] **Step 1: Lees het huidige schema uit** (Supabase MCP `execute_sql` op het bestaande Lazy Theta-project):
  ```sql
  select table_name, column_name, data_type, is_nullable, column_default
  from information_schema.columns
  where table_schema='public' and table_name in ('watchlist_configs','user_prefs')
  order by table_name, ordinal_position;
  ```
  plus de unieke constraints/indexen op die tabellen (`pg_indexes`) en de definitie van de view: `select pg_get_viewdef('public.watchlist_configs_no_notes', true);`.
- [ ] **Step 2: Schrijf `0001_init.sql`**: beide tabellen plus de view `watchlist_configs_no_notes` (met `security_invoker = true`, zodat RLS ook via de view geldt) met exact die kolommen, constraints en indexen; `user_id uuid not null references auth.users(id) on delete cascade`; `alter table … enable row level security`; per tabel policies `select/insert/update/delete using (user_id = auth.uid())` / `with check (user_id = auth.uid())`.
- [ ] **Step 3: Controleer of er ruimte is voor een extra gratis project** (max. 2 actieve Free-projecten per organisatie). Geen ruimte → stoppen en aan de eigenaar voorleggen.
- [ ] **Step 4: Maak het project aan en pas de migratie toe** (Supabase MCP `create_project` na bevestiging door de eigenaar — het is een accountactie; daarna `apply_migration` met `0001_init.sql`).
- [ ] **Step 5: Schrijf `check_rls.sql`** en draai het:
  ```sql
  select relname, relrowsecurity from pg_class
  where relname in ('watchlist_configs','user_prefs');
  ```
  Expected: beide `relrowsecurity = true`. En met de publishable key zonder login: `select count(*) from watchlist_configs` → `0` rijen zichtbaar (via REST: `curl "$SUPABASE_URL/rest/v1/watchlist_configs?select=ticker" -H "apikey: $ANON"` → `[]`).
- [ ] **Step 6: Laat de eigenaar zijn account aanmaken** in het nieuwe project (Dashboard → Authentication → Add user; wachtwoord door de eigenaar zelf). Fase 1 heeft geen publieke aanmelding.
- [ ] **Step 7: Commit**
  ```bash
  git add consumer-mcp-cloudrun/supabase/
  git commit -m "Consumer: Supabase schema (watchlist_configs, user_prefs) with per-user RLS"
  ```

### Task 2: Inlogpagina van de OAuth-brug instelbaar per omgeving

**Files:**
- Modify: `mcp_auth.py:140-185` (login-HTML)
- Test: `consumer-mcp-cloudrun/test_consumer_auth.py`

**Interfaces:**
- Produces: env `MCP_BRAND_NAME` (default `"LazyTheta MCP"`), `MCP_ACCOUNT_HINT` (default `"Log in met je lazytheta.io account."`), `MCP_SIGNUP_HTML` (default de huidige regel met de link naar lazytheta.io). Ongezette variabelen → exact de huidige tekst.

- [ ] **Step 1: Schrijf de falende tests**
  ```python
  def test_login_page_default_text_unchanged(client):  # geen env gezet
      html = client.get("/oauth/authorize", params=VALID_AUTHORIZE_PARAMS).text
      assert "<h1>LazyTheta MCP</h1>" in html
      assert "lazytheta.io account" in html

  def test_login_page_uses_brand_env(client, monkeypatch):
      monkeypatch.setenv("MCP_BRAND_NAME", "Moatpicker")
      monkeypatch.setenv("MCP_ACCOUNT_HINT", "Log in met je Moatpicker-account.")
      monkeypatch.setenv("MCP_SIGNUP_HTML", "")
      html = client.get("/oauth/authorize", params=VALID_AUTHORIZE_PARAMS).text
      assert "<h1>Moatpicker</h1>" in html
      assert "lazytheta.io" not in html
  ```
  (`VALID_AUTHORIZE_PARAMS` en de `client`-fixture naar het voorbeeld van `lazytheta-mcp-cloudrun/test_app.py`.)
- [ ] **Step 2: Draai ze**: `python3 -m pytest consumer-mcp-cloudrun/test_consumer_auth.py -v` → de tweede FAILT.
- [ ] **Step 3: Lees de drie waarden bij het renderen** (niet bij import) via `os.environ.get(..., default)` en zet ze in de HTML; `html.escape` op naam en hint, `MCP_SIGNUP_HTML` ongeëscaped (eigenaar-geconfigureerd).
- [ ] **Step 4: Draai** de nieuwe tests en `lazytheta-mcp-cloudrun/test_app.py` → PASS.
- [ ] **Step 5: Commit** `git commit -m "MCP auth: brand name, account hint and signup line configurable per deployment"`

### Task 3: Gedeelde promptbibliotheek voor de consumentenversie

**Files:**
- Modify: `mcp_server.py:1341` (`_get_prescan_prompts_impl`)
- Test: `consumer-mcp-cloudrun/test_consumer_prompts.py`

**Interfaces:**
- Produces: `_get_prescan_prompts_impl(ticker, user_id=None, shared_library: bool = False) -> list[dict] | dict`. Met `shared_library=True`: bibliotheek = `prescan_prompts.merge_defaults([])[0]`, geen `load_user_prefs`, geen `save_user_prefs`. Default `False` = huidig gedrag.

- [ ] **Step 1: Schrijf de falende tests** (Supabase en `config_store` gemockt zoals in `test_mcp_server.py`):
  ```python
  def test_shared_library_never_touches_user_prefs(mock_store):
      mock_store.load_config.return_value = {"company": "Microsoft", "ai_notes": {}}
      out = mcp_server._get_prescan_prompts_impl("MSFT", user_id="u1", shared_library=True)
      mock_store.load_user_prefs.assert_not_called()
      mock_store.save_user_prefs.assert_not_called()
      assert [e["title"] for e in out] == [e["title"] for e in prescan_prompts.merge_defaults([])[0]]

  def test_shared_library_ignores_edited_user_prompt(mock_store):
      mock_store.load_config.return_value = {"company": "Microsoft", "ai_notes": {}}
      mock_store.load_user_prefs.return_value = {"ai_prompts": [{"title": "Moat Analysis", "prompt": "EDITED"}]}
      out = mcp_server._get_prescan_prompts_impl("MSFT", user_id="u1", shared_library=True)
      assert all("EDITED" not in e["prompt"] for e in out)
  ```
- [ ] **Step 2: Draai** → FAIL (onverwacht keyword `shared_library`).
- [ ] **Step 3: Implementeer** de parameter; bestaande tak ongewijzigd laten.
- [ ] **Step 4: Draai** de nieuwe tests + `python3 -m pytest test_mcp_server.py -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "MCP: prescan prompts can come from the shared library only (consumer version)"`

### Task 4: Regels voor toevoegen — alleen VS, maximaal 10

**Files:**
- Create: `consumer_rules.py` (repo-root, naast `aspirant.py`; pure functies + één EDGAR-lookup)
- Test: `consumer-mcp-cloudrun/test_consumer_rules.py`

**Interfaces:**
- Consumes: `gather_data.get_cik(ticker) -> str` (ValueError als onbekend), `gather_data.fetch_company_submissions(cik) -> dict` (SEC submissions-JSON met `filings.recent.form`).
- Produces:
  - `TICKER_LIMIT: int = 10`
  - `us_filer_error(ticker: str) -> str | None` — `None` als de ticker een 10-K-filer is; anders een Nederlandstalige-neutrale Engelse melding (de AI vertaalt) die zegt dat v1 alleen Amerikaanse bedrijven met 10-K's ondersteunt.
  - `limit_error(existing_tickers: list[str], ticker: str) -> str | None` — `None` als `ticker` al in de lijst staat of `len(existing_tickers) < TICKER_LIMIT`.

- [ ] **Step 1: Schrijf de falende tests**
  ```python
  def test_10k_filer_is_accepted(monkeypatch):
      monkeypatch.setattr(gather_data, "get_cik", lambda t: "0000789019")
      monkeypatch.setattr(gather_data, "fetch_company_submissions",
                          lambda cik: {"filings": {"recent": {"form": ["10-Q", "10-K", "8-K"]}}})
      assert consumer_rules.us_filer_error("MSFT") is None

  def test_20f_filer_is_refused(monkeypatch):
      monkeypatch.setattr(gather_data, "get_cik", lambda t: "0000937966")
      monkeypatch.setattr(gather_data, "fetch_company_submissions",
                          lambda cik: {"filings": {"recent": {"form": ["20-F", "6-K"]}}})
      assert "US" in consumer_rules.us_filer_error("ASML")

  def test_unknown_ticker_is_refused(monkeypatch):
      def boom(t): raise ValueError("not found")
      monkeypatch.setattr(gather_data, "get_cik", boom)
      assert consumer_rules.us_filer_error("ENX.PA") is not None

  def test_limit():
      ten = [f"T{i}" for i in range(10)]
      assert consumer_rules.limit_error(ten[:9], "NEW") is None
      assert "10" in consumer_rules.limit_error(ten, "NEW")
      assert consumer_rules.limit_error(ten, "T3") is None  # al aanwezig telt niet
  ```
- [ ] **Step 2: Draai** → FAIL (module bestaat niet).
- [ ] **Step 3: Implementeer** `consumer_rules.py`; ticker altijd `.upper()`; een netwerkfout bij submissions → melding "could not verify", niet stil accepteren.
- [ ] **Step 4: Draai** → PASS.
- [ ] **Step 5: Commit** `git commit -m "Consumer rules: US 10-K filers only, at most 10 tickers per user"`

### Task 5: Consumer-toolset en dispatcher

**Files:**
- Modify: `lazytheta-mcp-cloudrun/mcp_handler.py:880-1023` — haal de JSON-RPC-afhandeling uit in `make_mcp_endpoint(tools, handlers, server_name, instructions=None)`; `mcp_endpoint = make_mcp_endpoint(TOOLS, TOOL_HANDLERS, SERVER_NAME)` zodat de bestaande service ongewijzigd werkt.
- Create: `consumer-mcp-cloudrun/consumer_handler.py`
- Test: `consumer-mcp-cloudrun/test_consumer_handler.py`

**Interfaces:**
- Consumes: `mcp_handler.TOOLS`, `mcp_handler.TOOL_HANDLERS`, `consumer_rules` (Task 4), `_get_prescan_prompts_impl(..., shared_library=True)` (Task 3), `mcp_server._add_aspirant_impl`-patroon: `gather_data.build_base_config(ticker)` + `config_store.save_config`.
- Produces:
  - `CONSUMER_TOOL_NAMES`: `get_started, add_ticker, get_watchlist, get_config, get_fundamentals, update_fundamentals, get_prescan_prompts, get_prescan_sections, save_prescan_section, tickers_missing_section, build_dcf_config, save_to_watchlist, update_valuation_inputs, update_dcf_scenario_adjustments, update_lens_weights, refresh_peer_multiples, calculate_valuation, calculate_multi_lens_valuation, set_category, set_premortem, set_robustness`
  - `CONSUMER_TOOLS: list[dict]` — de bestaande definities voor die namen, elk met `"annotations": {"readOnlyHint": bool, "destructiveHint": False, "openWorldHint": bool}` (`readOnlyHint=True` voor `get_*`, `tickers_missing_section`, `calculate_valuation`; `openWorldHint=True` voor tools die EDGAR/koersen ophalen: `add_ticker`, `get_fundamentals`, `refresh_peer_multiples`, `calculate_multi_lens_valuation`, `get_watchlist`).
  - Tool `add_ticker(ticker: str)`: `us_filer_error` → `limit_error` → bestaat al? melden, niet overschrijven → `build_base_config(ticker)` + `category="Uncategorized"`, `dcf_placeholder=True` → opslaan. Retourneert tekst met wat er nu moet gebeuren ("run get_started for the analysis steps").
  - Tool `get_started()`: vaste tekst met de analysevolgorde: `add_ticker` → `get_fundamentals` → `get_prescan_prompts` en per prompt het antwoord opslaan met `save_prescan_section` → groei- en margecurves invullen via `save_to_watchlist` → `calculate_multi_lens_valuation` → `set_category`. Dezelfde tekst gaat als `instructions` mee in de `initialize`-response.
  - `consumer_mcp_endpoint = make_mcp_endpoint(CONSUMER_TOOLS, CONSUMER_HANDLERS, "moatpicker-mcp", instructions=GET_STARTED_TEXT)`.

- [ ] **Step 1: Schrijf de falende tests**
  ```python
  async def test_tools_list_is_exactly_the_consumer_set():
      names = {t["name"] for t in await list_tools(consumer_mcp_endpoint)}
      assert names == set(CONSUMER_TOOL_NAMES)
      assert all("annotations" in t for t in await list_tools(consumer_mcp_endpoint))

  @pytest.mark.parametrize("name", ["t212_positions", "add_aspirant", "refresh_all_valuations", "add_price_alert"])
  async def test_old_app_tools_are_unknown(name):
      r = await call_tool(consumer_mcp_endpoint, name, {}, user_id="u1")
      assert r["error"]["code"] == -32602

  async def test_add_ticker_refuses_non_us(monkeypatch, mock_store):
      monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: "US only")
      r = await call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "ASML"}, user_id="u1")
      assert "US only" in text_of(r)
      mock_store.save_config.assert_not_called()

  async def test_add_ticker_refuses_eleventh(monkeypatch, mock_store):
      monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: None)
      mock_store.load_all_configs.return_value = {f"T{i}": {} for i in range(10)}
      r = await call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "MSFT"}, user_id="u1")
      assert "10" in text_of(r)
      mock_store.save_config.assert_not_called()

  async def test_add_ticker_saves_for_the_calling_user(monkeypatch, mock_store, mock_base_config):
      monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: None)
      mock_store.load_all_configs.return_value = {}
      mock_store.load_config.return_value = None
      await call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "msft"}, user_id="user-A")
      args, kwargs = mock_store.save_config.call_args
      assert args[1] == "MSFT" and kwargs["user_id"] == "user-A"

  async def test_existing_ticker_not_overwritten(monkeypatch, mock_store):
      monkeypatch.setattr(consumer_rules, "us_filer_error", lambda t: None)
      mock_store.load_all_configs.return_value = {"MSFT": {}}
      mock_store.load_config.return_value = {"company": "Microsoft"}
      r = await call_tool(consumer_mcp_endpoint, "add_ticker", {"ticker": "MSFT"}, user_id="u1")
      assert "already" in text_of(r)
      mock_store.save_config.assert_not_called()

  async def test_initialize_carries_instructions():
      r = await rpc(consumer_mcp_endpoint, "initialize", {})
      assert "add_ticker" in r["result"]["instructions"]

  async def test_prompts_use_shared_library(monkeypatch):
      seen = {}
      monkeypatch.setattr(mcp_server, "_get_prescan_prompts_impl",
                          lambda t, user_id=None, shared_library=False: seen.update(s=shared_library) or [])
      await call_tool(consumer_mcp_endpoint, "get_prescan_prompts", {"ticker": "MSFT"}, user_id="u1")
      assert seen["s"] is True
  ```
  (`list_tools`, `call_tool`, `rpc`, `text_of` zijn kleine helpers in de testfile die een Starlette `TestClient` rond het endpoint gebruiken met `scope["state"]["user_id"]`, naar het voorbeeld van `lazytheta-mcp-cloudrun/test_app.py`.)
- [ ] **Step 2: Draai** → FAIL.
- [ ] **Step 3: Refactor `mcp_handler.py`** naar `make_mcp_endpoint`; draai `python3 -m pytest lazytheta-mcp-cloudrun/test_app.py -q` → alle 32 PASS (gedrag bestaande service gelijk).
- [ ] **Step 4: Implementeer `consumer_handler.py`.**
- [ ] **Step 5: Draai** `python3 -m pytest consumer-mcp-cloudrun/ lazytheta-mcp-cloudrun/test_app.py -q` → PASS; `python3 -m ruff check .` → schoon.
- [ ] **Step 6: Commit** `git commit -m "Consumer MCP: slim tool set with annotations, add_ticker and get_started"`

### Task 6: Service, container en lokale rooktest

**Files:**
- Create: `consumer-mcp-cloudrun/main.py` (zoals `lazytheta-mcp-cloudrun/main.py`, met `consumer_mcp_endpoint` en health `{"status":"ok","service":"moatpicker-mcp"}`)
- Create: `consumer-mcp-cloudrun/conftest.py` (zorgt dat `import main` deze service pakt, naar voorbeeld van de bestaande conftest)
- Create: `consumer-mcp-cloudrun/requirements.txt` (kopie van `lazytheta-mcp-cloudrun/requirements.txt`)
- Create: `Dockerfile.consumer-mcp` (kopieert dezelfde root-modules als de bestaande MCP-Dockerfile plus `consumer_rules.py`, `consumer-mcp-cloudrun/*.py`)
- Create: `consumer-mcp-cloudrun/README.md` (env-variabelen, lokaal draaien, deploy-commando)
- Test: `consumer-mcp-cloudrun/test_consumer_main.py`

**Interfaces:**
- Consumes: `consumer_mcp_endpoint` (Task 5), OAuth-routes uit `mcp_auth` (Task 2).
- Produces: container die op `$PORT` luistert; routes identiek aan `lazytheta-mcp` (`/health`, `/.well-known/*`, `/oauth/*`, `/mcp`).

- [ ] **Step 1: Schrijf de falende tests**
  ```python
  def test_health(client):
      assert client.get("/health").json() == {"status": "ok", "service": "moatpicker-mcp"}

  def test_mcp_without_token_is_401_with_resource_metadata(client):
      r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
      assert r.status_code == 401
      assert "oauth-protected-resource" in r.headers["www-authenticate"]
  ```
- [ ] **Step 2: Draai** → FAIL; **Step 3: implementeer** de bestanden; **Step 4: draai** → PASS.
- [ ] **Step 5: Bouw de container lokaal** `docker build -f Dockerfile.consumer-mcp -t consumer-mcp .` en `docker run -e PORT=8080 -e JWT_SIGNING_KEY=x -e SUPABASE_URL=… -p 8080:8080 consumer-mcp`; `curl localhost:8080/health` → `{"status":"ok","service":"moatpicker-mcp"}`.
- [ ] **Step 6: Commit** `git commit -m "Consumer MCP: Cloud Run service, Dockerfile and README"`

### Task 7: Deploy en eind-tot-eind in Claude

**Files:**
- Modify: `consumer-mcp-cloudrun/README.md` (gedeployde URL + datum)

- [ ] **Step 1: Controleer dat GCP-project `stock-analysis-489016` aan een open betaalaccount hangt** (`gcloud billing projects describe stock-analysis-489016` → `billingEnabled: true`).
- [ ] **Step 2: Maak dedicated secrets aan** in Secret Manager, uitsluitend met de namen `MOATPICKER_JWT_SIGNING_KEY` (nieuwe `secrets.token_urlsafe(48)`), `MOATPICKER_SUPABASE_URL` (`https://pkikwcafzbyonuugtbvj.supabase.co`), `MOATPICKER_SUPABASE_SERVICE_KEY` en `MOATPICKER_SUPABASE_ANON_KEY` (waarden van het Moatpicker-project). **Hergebruik nooit de LazyTheta-namen** (`JWT_SIGNING_KEY`, `SUPABASE_*`): dat zijn de live LazyTheta-database en -signeersleutel in hetzelfde GCP-project. `main.py` weigert te starten als `SUPABASE_URL` naar het LazyTheta-project wijst.
- [ ] **Step 3: Bouw en deploy**: `gcloud builds submit` met `Dockerfile.consumer-mcp` (cloudbuild-config uit de README; `--source` pakt alleen een bestand genaamd `Dockerfile`), daarna `gcloud run deploy moatpicker-mcp --image <IMAGE> --region europe-west4 --min-instances 0 --set-env-vars 'MCP_BRAND_NAME=Moatpicker,MCP_ACCOUNT_HINT=Log in met je Moatpicker-account.,MCP_SIGNUP_HTML=,MCP_ALLOW_SIGNUP=false' --set-secrets="JWT_SIGNING_KEY=MOATPICKER_JWT_SIGNING_KEY:latest,SUPABASE_URL=MOATPICKER_SUPABASE_URL:latest,SUPABASE_SERVICE_KEY=MOATPICKER_SUPABASE_SERVICE_KEY:latest,SUPABASE_ANON_KEY=MOATPICKER_SUPABASE_ANON_KEY:latest"` (volledig commando in de README).
- [ ] **Step 3b: Zet aanmelden uit**: in Supabase-project `pkikwcafzbyonuugtbvj`: Authentication → Sign In / Providers → zet "Allow new users to sign up" UIT (fase 1 is alleen voor de eigenaar).
- [ ] **Step 4: Rooktest live**: `curl $URL/health` → ok; `curl -X POST $URL/mcp` → 401.
- [ ] **Step 5: Eigenaar koppelt in Claude** (Settings → Connectors → Add custom connector → `$URL/mcp`), logt in met het account uit Task 1.
- [ ] **Step 6: Eind-tot-eind in Claude**: "Analyseer MSFT met Moatpicker." Verwacht: `add_ticker` → … → `calculate_multi_lens_valuation`; daarna `get_watchlist` toont MSFT met fair value en categorie. "Voeg ASML toe" → nette weigering. In Supabase: `select ticker from watchlist_configs` toont alleen MSFT, onder de `user_id` van de eigenaar.
- [ ] **Step 7: Commit** README-update; push naar `main` na akkoord van de eigenaar.
