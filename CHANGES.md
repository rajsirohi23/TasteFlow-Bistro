# Changes
## v8: AI Lab v2
1. `feat(ai-lab): plain-English report, honest-score card, accuracy by job and language, readable failures`
2. `feat(ai-lab): measure the WHOLE assistant (what guests get) vs the free AI alone; saved runs + progress chart`
3. `feat(ai-lab): side-by-side rules vs AI playground; save wrong answers as your own test sentences; downloadable report`
4. `fix(llm): clean up small-model output before executing (repeated actions, forgotten dish, missed budget, stray unknown)`
5. `refactor: one shared planning step (agents/planning.py) used by the live assistant and by the lab`
6. `test: 11 new tests (196 total)`
## v7: free local AI (Ollama)
1. `feat(llm): Ollama provider (no API key), structured JSON output, few-shot prompt, hybrid mode (rules first, model when unsure)`
2. `feat(ai-lab): connection test with plain-language fixes; measure your own model on labelled sentences`
3. `docs: OLLAMA_SETUP.md; free-stack table`
4. `test: 8 new tests with a simulated Ollama server (185 total)`
## v6 (this release): suggested commits
1. `feat(nlu): offline understanding engine v2: Hinglish/Hindi/slang normalisation, typo tolerance, fuzzy dish resolution, multi-request splitting`
2. `feat(assistant): menu Q&A from data, descriptive search, ambiguity questions, chit-chat, helpful unknown handling`
3. `feat(owner): owner assistant: menu changes by chat with confirmation, owner tools and business summary`
4. `feat(llm): optional validated LLM planner (OpenAI/Anthropic) with rule-engine fallback`
5. `feat(eval): labelled evaluation harness, held-out sets, AI Lab page and endpoints`
6. `fix: typo-correction no longer turns "finish" into "fish"; notes keep the guest's exact words; owner Hinglish "haan" confirms`
7. `test: 30 new tests (177 total)`
## v5 (this release): suggested commits
1. `feat(roles): staff login page, page guards, role-specific navigation; guests never see staff links`
2. `feat(menu): owner Menu Manager (add/edit/archive/restore dishes) + /api/owner/menu`
3. `fix(init_db): never overwrite owner edits (insert-only; --reset-menu to reset)`
4. `feat(voice): rebuilt voice engine (voice-core.js) with diagnostics, robust restart, chunked speech, clear errors`
5. `feat(site): customer assistant page, menu page uses the new assistant/voice; old scripts moved to legacy/`
6. `fix: remove debug console logging from menu.js; fatal mic error message no longer overwritten`
7. `test: 16 backend tests (147 total) + headless role/menu/voice checks`
## v4 (this release): suggested commits
1. `feat(analytics): command-center engine (pulse, heatmap, forecast, alerts, menu engineering, combos, floor, activity, briefing)`
2. `feat(simulation): rush simulator (repeatable queue simulation + stations needed)`
3. `feat(copilot): plain-language business questions answered by audited analytics functions`
4. `feat(nlu): Devanagari Hindi normaliser for voice input`
5. `feat(agents): add-on suggestions from real market-basket statistics; owner analytics via copilot`
6. `feat(frontend): command.html (Command Center) and voice.html (Voice Studio)`
7. `fix(frontend): KPI formatter crash found by headless test`
8. `test: 27 new tests (131 total)`
## v3 (this release): suggested commits
1. `feat(db): order tracking, status events, feedback, stock, order type/table/notes; additive migration`
2. `feat(orders): tracking code + ETA at placement, stock reservation/restore, single set_status()`
3. `feat(tracking): public /api/track (countdown data, delay detection, cancel, feedback)`
4. `feat(agents): Order Tracking, Feedback & Recovery, Inventory agents; reorder, dine-in/table/notes intents`
5. `feat(kitchen): board endpoint, stale-order handling, late-order counts`
6. `feat(ops): measured kitchen speed, feedback summary, inventory summary, owner endpoints`
7. `feat(frontend): track.html, kitchen board, console live tracker + staff panels`
8. `feat(demo): seed_demo.py (labelled simulated data)`
9. `test: 18 new tests (104 total)`
## v2
Auth, config, sessions, multi-agent orchestrator, Agent Console, test isolation (see git history).
## Breaking changes
- Orders now include `tracking_code`, `eta_minutes`, `order_type`, `table_number`, `notes` (additive).
- `kitchen.html` is now the board; the old page is `kitchen-classic.html`.
