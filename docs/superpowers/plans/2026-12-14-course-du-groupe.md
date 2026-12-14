# Course du groupe — plan de réalisation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal :** relever chaque nuit les picks, scores, x2 et totaux des 6 membres de l'équipe TrashTalk #MNTBRLLS, et les montrer dans une page privée `/course` avec la nuit en direct.

**Architecture :**
- **Relevé :** un job Python (`engine/jobs/group_sync.py`) pilote Chromium par Playwright dans un profil dédié. Il lit le texte et les liens de la page équipe et des fiches des membres. Des parseurs purs en tirent des lignes, écrites dans 4 tables privées (migration 038).
- **Page `/course` (Next.js, propriétaire uniquement) :** elle lit ces tables avec `ownerDb()`. Pour le direct, elle réutilise la route existante `/api/live-box-score/[gameId]` (ESPN, score TTFL calculé, rafraîchie toutes les 15 s).

**Tech stack :** Python 3.14 (venv uv), Playwright (Chromium), Supabase/Postgres, Next.js (app router), vitest, pytest.

**Spec :** `docs/superpowers/specs/2026-12-14-course-du-groupe-design.md`

## Contraintes globales

- **Mode connecté uniquement :** `/course`, son lien dans la navigation, la nuit en direct du groupe et le score live sur `MyPickCard` ne sont visibles que pour le propriétaire connecté. En mode public : aucun lien ; `/course` redirige vers `/` ; aucune donnée du groupe n'est envoyée au client. Test vitest : `BottomNav` sans propriétaire ne rend pas « Course ».
- **Données privées :** les tables du groupe ont la RLS activée **sans policy**, plus `revoke all ... from anon, authenticated` (même schéma que la migration 028). Côté web, lecture **uniquement** via `ownerDb()`. Ajouter les tables à `web/src/lib/no-private-leak.test.ts` et `tests/sql/test_028_private.py` (`PRIVATE_SELECTS`).
- **Profil navigateur :** `~/.ttfl-tt-profile`, jamais dans le dépôt. Le job ne lit **jamais** le profil Chrome principal ni ses cookies.
- **Page équipe :** `https://fantasy.trashtalk.co/?tpl=team`. Fiche d'un membre : `https://fantasy.trashtalk.co/?tpl=halloffame&ttpl=<tt_id>` (exemple : LeMaritime = `33692`).
- **Membres attendus (6) :** LeMaritime, Tirouze, sowbiba, Flavablazer, fafane, Obskurt. `is_me` = sowbiba.
- **Affichage d'un pick sur TrashTalk :**
  - simple : « Joueur (N pts) » ;
  - x2 : « Joueur (N*2) » (à minuit « (0*2) »).
- **Total TrashTalk = somme des scores des picks, x2 compris.** Un Best Pick ne rapporte aucun point.
- **Créneaux** (heure de Paris), via `ops/ttfl-cron.sh group` :
  - **00h10** : relevé ;
  - **9h00** : relevé et contrôle du x2.
- **Cooldown :** J+30 dans les deux sens (R3). Les picks révélés à 00h00 Paris appartiennent à la soirée US de la veille ; la date exacte se lit dans la fiche du membre.
- **x2 de décembre déclaré** (14/12/2026) :
  - Flavablazer : utilisé ;
  - Obskurt : utilisé ;
  - Tirouze : probable ;
  - LeMaritime : non utilisé ;
  - fafane : non utilisé.
- **Le pick de l'utilisateur reste le n°1 du moteur.** Rien dans ce plan ne modifie le moteur ni le choix du pick.

## Points à vérifier en revue

1. **Page de connexion ou page vide lue comme un classement.** Si le texte ne contient pas les 6 pseudos attendus, le relevé lève `SessionExpired` et n'écrit rien. Testé dans la tâche 4.
2. **Joueur TrashTalk introuvable dans `players`** (nom exotique, joueur tout juste transféré ou signé). Le pick est enregistré avec `player_id = null` et `player_name_tt`, et un avertissement est levé, sans échec du relevé. Testé dans la tâche 4.
3. **Score corrigé après coup** sur une soirée déjà relevée. Le relevé met à jour `score` en upsert, sans dupliquer la ligne. Testé dans la tâche 4.
4. **Deuxième x2 dans le mois** chez un membre déclaré « utilisé » : la valeur relevée l'emporte et un avertissement est levé. Testé dans la tâche 3.
5. **Nuit en direct alors qu'un pick n'a pas de match ce soir-là** (DNP connu, joueur non apparié ou match reporté). La ligne affiche « — » et 0, sans casser le classement de la nuit. Testé dans la tâche 6.

---

### Tâche 1 : migration 038 (tables privées du groupe)

**Fichiers :**
- Créer : `supabase/migrations/038_group_race.sql`
- Tests : `tests/sql/test_038_group_race.py` ; modifier `tests/sql/test_028_private.py` (`PRIVATE_SELECTS`)

**Interfaces produites (tables) :**
- `group_members(tt_id int primary key, pseudo text unique not null, is_me boolean not null default false)`
- `group_picks(tt_id int references group_members, date date, player_id int null references players, player_name_tt text not null, game_id text null references games, score int null, is_x2 boolean not null default false, seen_at timestamptz not null default now(), updated_at timestamptz not null default now(), primary key (tt_id, date))`
- `group_snapshots(id bigserial primary key, tt_id int references group_members, taken_at timestamptz not null, season_total int not null, month_total int null, best_picks int null, national_rank int null)`
- `group_x2_month(tt_id int references group_members, month date, status text check (status in ('used','probable','unused')), source text check (source in ('declared','read')), updated_at timestamptz default now(), primary key (tt_id, month))`. `month` = 1er du mois.

- [ ] **Étape 1 : tests SQL.**
  - `test_tables_privees_anon_refuse` : `set local role anon`, puis `select` sur chacune des 4 tables. Chaque requête lève une erreur de permission ou renvoie 0 ligne alors que les données sont présentes ; même assertion que les tests 028.
  - `test_group_picks_upsert_unique` : deux inserts `(tt_id, date)` identiques avec `on conflict (tt_id, date) do update set score = excluded.score` donnent 1 ligne, au score de la seconde.
  - `test_x2_month_status_invalide_refuse` : `status = 'maybe'` lève une erreur de contrainte.
  - Ajouter les 4 tables à `PRIVATE_SELECTS` dans `test_028_private.py`.
- [ ] **Étape 2 :** `TEST_DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres ./venv/bin/python -m pytest tests/sql -q`. Résultat attendu : ÉCHEC (tables absentes).
- [ ] **Étape 3 :** écrire la migration (idempotente : `create table if not exists`, `alter table ... enable row level security`, `revoke all on ... from anon, authenticated`, aucune policy). En-tête : objet, lien vers le spec, « clé service uniquement ».
- [ ] **Étape 4 :** relancer `tests/sql`. Résultat attendu : tout PASSE, `test_migrations_rejouables` compris.
- [ ] **Étape 5 :** commit `feat(db): tables privées de la course du groupe (038)`.

### Tâche 2 : parseurs TrashTalk (purs)

**Fichiers :**
- Créer : `engine/group/__init__.py`, `engine/group/parse.py`
- Fixtures : `tests/group/fixtures/team_general.txt`, `team_month.txt`, `member_fiche.txt`
- Tests : `tests/group/test_parse.py`

**Interfaces produites :**
- `@dataclass(frozen=True) class MemberRow: pseudo: str; tt_id: int; national_rank: int; season_total: int; last_pick_name: str; last_pick_score: int; last_pick_x2: bool`
- `parse_team_general(text: str, links: dict[str, int]) -> list[MemberRow]` ; `links` associe un pseudo à son `tt_id` (tiré des `href` contenant `ttpl=`).
- `parse_team_month(text: str) -> dict[str, tuple[int, int]]` : pseudo → (total du mois, nombre de Best Picks ; 0 sans badge).
- `@dataclass(frozen=True) class FichePick: date: date; player_name: str; score: int | None; is_x2: bool | None`
- `parse_member_fiche(text: str) -> list[FichePick]` (les 5 derniers picks).
- `class SessionExpired(Exception)`
- `assert_team_page(text: str, expected: set[str]) -> None` : lève `SessionExpired` s'il manque un pseudo attendu.

- [ ] **Étape 1 : fixtures.** Les copier depuis le texte réel de la page (`inner_text("main")`), capturé sur l'onglet Général le 14/12/2026 à 10h46. Exemple de bloc : `776\nLeMaritime\n1 997 pts\nDarius Acuff Jr. (54 pts)\n+221\nPick`. Ajouter une variante x2 : `Cooper Flagg (0*2)`. Pour l'onglet du mois, reprendre les lignes « 1 sowbiba 524 pts BP x2 », etc. Pour la fiche, reprendre le tableau « Historique des picks », avec ses colonnes Date / Joueur / TTFL.
- [ ] **Étape 2 : tests.**
  - `test_general_6_membres` : 6 lignes ; LeMaritime : `national_rank == 776`, `season_total == 1997` (espace fine et espace insécable retirés), `last_pick_name == "Darius Acuff Jr."`, `last_pick_score == 54`, `last_pick_x2 is False`.
  - `test_general_x2` : `"Cooper Flagg (0*2)"` donne `last_pick_x2 is True` et `last_pick_score == 0` ; `"Cooper Flagg (48*2)"` donne un score de 48 et x2.
  - `test_month` : `parse_team_month(...)["sowbiba"] == (524, 2)` et `["fafane"] == (404, 0)`.
  - `test_fiche_5_picks` : 5 `FichePick`, triés par date décroissante ; le premier vaut `date(2026,12,13)` et `"Darius Acuff Jr."`.
  - `test_page_connexion_session_expiree` : `assert_team_page("Connexion\nMot de passe", {...6 pseudos})` lève `SessionExpired`.
- [ ] **Étape 3 :** `./venv/bin/python -m pytest tests/group/test_parse.py -q`. Résultat attendu : ÉCHEC.
- [ ] **Étape 4 :** implémenter. Lecture ligne à ligne : un nombre seul, puis un pseudo connu, ouvrent un bloc. Expressions régulières : pick `^(.+) \((\d+)(?: pts|\*2)\)$` ; total `^([\d\s  ]+) pts$`. Pour la fiche, si la colonne TTFL vaut `48×2=96` ou `48*2`, le score vaut 48 et `is_x2` vaut True ; si elle est absente, `None`.
- [ ] **Étape 5 :** les tests PASSENT. Commit `feat(group): parseurs des pages équipe et fiche TrashTalk`.

### Tâche 3 : règles de la course (pures)

**Fichiers :**
- Créer : `engine/group/race.py`
- Tests : `tests/group/test_race.py`

**Interfaces :**
- Consomme : `FichePick`, `MemberRow` (tâche 2).
- Produit :
  - `check_x2(prev_total: int, new_total: int, score: int, is_x2: bool, tolerance: int = 3) -> bool` : True si la variation vaut `score × (2 si x2, sinon 1)` à ± `tolerance` près ;
  - `month_x2_status(declared: str | None, read_x2_dates: list[date]) -> tuple[str, str, list[str]]` → (status, source, warnings).
- Règles :
  - au moins une date relevée → `('used', 'read')` ;
  - un 2ᵉ x2 relevé dans le même mois lève l'avertissement « deux x2 relevés en <mois> » ;
  - aucun x2 relevé et une déclaration → `(declared, 'declared')` ;
  - ni l'un ni l'autre → `('unused', 'read')`.

- [ ] **Étape 1 : tests.**
  - `test_check_x2_ok` : `check_x2(1997, 2093, 48, True)` → True.
  - `test_check_x2_desaccord` : `check_x2(1997, 2045, 48, True)` → False.
  - `test_check_x2_simple` : `check_x2(1941, 1976, 35, False)` → True.
  - `test_status_releve_prime_sur_declare` : `month_x2_status('unused', [date(2026,12,20)])` → `('used', 'read', [])`.
  - `test_deux_x2_avertit` : `month_x2_status('used', [date(2026,12,16), date(2026,12,22)])` → status `used`, et un avertissement contenant « deux x2 ».
  - `test_declare_sans_releve` : `month_x2_status('probable', [])` → `('probable', 'declared', [])`.
- [ ] **Étape 2 :** ÉCHEC. **Étape 3 :** implémenter. **Étape 4 :** PASSE.
- [ ] **Étape 5 :** commit `feat(group): contrôle du x2 et statut mensuel`.

### Tâche 4 : job de relevé, dépôt, cron

**Fichiers :**
- Créer : `engine/jobs/group_sync.py`
- Modifier : `engine/io/repo.py` (méthodes du groupe) ; `tests/jobs/fakes.py` (`FakeRepo` : mêmes méthodes, en mémoire) ; `ops/ttfl-cron.sh` (job `group`) ; `ops/crontab.ttfl` (`10 0 * * *` et `0 9 * * *` → `group`) ; `requirements.txt` (`playwright`) ; `docs/operations.md` (section « Relevé du groupe » : installation, `--login`, reconnexion).
- Tests : `tests/jobs/test_group_sync.py`

**Interfaces :**
- Consomme :
  - les parseurs (tâche 2) ;
  - `check_x2` et `month_x2_status` (tâche 3) ;
  - `engine.io.espn.match_injury_to_player(name, players) -> int | None`, pour apparier un nom à un joueur.
- Produit :
  - `class TTPages(Protocol)` : `team(tab: str) -> tuple[str, dict[str, int]]`, où `tab` vaut `'general'` ou `'month'` ; `fiche(tt_id: int) -> str`.
  - `PlaywrightPages(profile: Path, headless: bool = True)` : implémentation réelle ; ouvre l'onglet en cliquant sur le bouton « Général » ou sur celui du mois.
  - `run(repo, pages: TTPages, now: datetime, expected: set[str]) -> RunResult(picks: int, warnings: list[str])`.
  - CLI : `python -m engine.jobs.group_sync [--login] [--declare-x2 2026-12 Flavablazer=used Obskurt=used Tirouze=probable LeMaritime=unused fafane=unused]`.
  - Méthodes de dépôt :
    - `upsert_group_members(rows)` ;
    - `upsert_group_picks(rows)`, avec `on_conflict="tt_id,date"` ;
    - `insert_group_snapshots(rows)` ;
    - `last_group_snapshot(tt_id, before: datetime) -> dict | None` ;
    - `group_x2_month(month) -> dict[int, dict]` ;
    - `upsert_group_x2_month(rows)` ;
    - `group_picks_between(start, end) -> list[dict]`.
- Comportement de `run` :
  1. `assert_team_page` ;
  2. upsert des membres ;
  3. pour chaque membre, lecture de la fiche, puis upsert des 5 derniers picks (`player_id` apparié sur `players`, `game_id` = match du jour de l'équipe du joueur, `is_x2` tiré de la fiche ou, pour le dernier pick, de la page Général) ;
  4. un snapshot par membre (total saison, total du mois, Best Picks, rang) ;
  5. au créneau de 9h, `check_x2` par rapport au snapshot du matin précédent, avec un avertissement en cas de désaccord ;
  6. mise à jour de `group_x2_month` du mois courant.
- Journal : `start_log("group_sync")` / `finish_log` ; `status='error'` et message « TrashTalk déconnecté : lancer python -m engine.jobs.group_sync --login » sur `SessionExpired` (code de sortie 1, ce qui déclenche la notification de `ttfl-cron.sh`).

- [ ] **Étape 1 : tests** (avec une fausse `TTPages` sur les fixtures de la tâche 2, et `FakeRepo`).
  - `test_run_ecrit_membres_picks_snapshots` : 6 membres, 6 × 5 picks, 6 snapshots ; le pick de LeMaritime du 13/12 : `player_name_tt == "Darius Acuff Jr."`, score 54.
  - `test_session_expiree_n_ecrit_rien` : la page renvoie « Connexion » ; `run` lève `SessionExpired`, `FakeRepo` reste vide.
  - `test_joueur_inconnu_avertit_sans_echouer` : un nom absent de `players` donne un pick avec `player_id is None` et un avertissement contenant le nom.
  - `test_score_corrige_met_a_jour` : 2 runs, la fiche passe de 31 à 33 pour la même date ; 1 seule ligne, au score 33.
  - `test_x2_lu_a_minuit_marque_le_mois` : la page Général contient « Cooper Flagg (0*2) » pour LeMaritime ; `group_x2_month` de LeMaritime pour décembre passe à `used` / `read`.
  - `test_declare_x2` : la CLI `--declare-x2 2026-12 Tirouze=probable` donne `('probable', 'declared')`.
- [ ] **Étape 2 :** ÉCHEC. **Étape 3 :** implémenter (`PlaywrightPages` n'est pas testée unitairement). **Étape 4 :** `./venv/bin/python -m pytest -q`, toute la suite PASSE.
- [ ] **Étape 5 :** commit `feat(group): relevé nocturne de l'équipe TrashTalk (Playwright, profil dédié)`.

### Tâche 5 : page `/course`

**Fichiers :**
- Créer : `web/src/lib/course.ts`, `web/src/lib/course.test.ts`, `web/src/lib/course-data.ts`, `web/src/app/course/page.tsx`
- Modifier :
  - `web/src/components/BottomNav.tsx` : lien « Course », visible seulement pour le propriétaire, comme le Deck ;
  - `web/src/lib/no-private-leak.test.ts` : `PRIVATE_TABLES` += `group_members`, `group_picks`, `group_snapshots`, `group_x2_month`.

**Interfaces :**
- Consomme : les 4 tables (tâche 1), via `ownerDb()`.
- Produit (pur, `course.ts`) :
  - `type Standing = { ttId: number; pseudo: string; isMe: boolean; total: number; rank: number; gapToMe: number }` ;
  - `standings(rows: { ttId; pseudo; isMe; total }[]): Standing[]` : tri décroissant par total, puis par pseudo ; `gapToMe` = total − total de « moi » ;
  - `monthProjection(monthTotal: number, last14: number[], nightsLeft: number, x2Left: boolean): number` = `monthTotal + avg(last14) × nightsLeft + (x2Left ? avg(last14) : 0)`, arrondi à l'unité, avec `avg([]) = 0` ;
  - `blockedFor(picks: { ttId; playerId: number | null; date: string }[], night: string): Map<number, Set<number>>` : joueurs pickés à moins de 30 jours de `night`, dans les deux sens.
- Page :
  - **bandeau** saison et mois : rang, écart au 1er, avance sur le suivant ;
  - **tableau du mois** : pseudo, total, écart, Best Picks, x2 (`utilisé` / `probable` / `disponible`, avec la mention « déclaré » si `source='declared'`), projection ;
  - **picks de la veille** ;
  - **qui a grillé qui** : 7 prochaines soirées × joueurs des `recommendations` (top 10) ou du `plan_latest` bloqués chez chaque membre ; mention « historique incomplet avant le 15/01/2027 » ;
  - **courbe des totaux** : SVG simple, une ligne par membre, à partir des snapshots.

- [ ] **Étape 1 : tests vitest.**
  - `standings` sur les totaux du 14/12 (LeMaritime 1997, Tirouze 1972, sowbiba 1941, Flavablazer 1884, fafane 1835, Obskurt 1805) → sowbiba `rank 3`, LeMaritime `gapToMe 56`, Flavablazer `gapToMe -57`.
  - `monthProjection(524, [40, 30], 10, false) === 874` ; avec x2 restant → `909`.
  - `blockedFor` : un pick du 2026-12-04 bloque le joueur le 2027-01-02, pas le 2027-01-03 ; un pick futur du 2026-12-27 bloque le joueur le 2026-12-20.
  - Test anti-fuite mis à jour.
- [ ] **Étape 2 :** `cd web && npx vitest run src/lib/course.test.ts`. Résultat attendu : ÉCHEC. **Étape 3 :** implémenter `course.ts`, puis `course-data.ts` (requêtes `ownerDb()`), puis la page (redirection vers `/` si l'utilisateur n'est pas propriétaire, comme `deck/page.tsx`). **Étape 4 :** vitest PASSE (hors l'échec déjà connu de `viewer.test.ts`) ; `npx tsc --noEmit -p .` propre.
- [ ] **Étape 5 :** commit `feat(web): page Course du groupe`.

### Tâche 6 : la nuit en direct

**Fichiers :**
- Créer : `web/src/lib/live-night.ts`, `web/src/lib/live-night.test.ts`, `web/src/app/course/LiveNight.tsx` (client)
- Modifier : `web/src/app/course/page.tsx` (monte `LiveNight` avec les picks de la soirée en cours) ; `web/src/components/MyPickCard.tsx` (score live du pick de l'utilisateur, avec le même hook)

**Interfaces :**
- Consomme :
  - la route existante `GET /api/live-box-score/{gameId}` → `{ status: 1|2|3, status_text, period, game_clock, home_score, away_score, players: { player_id: number|null; player_name; minutes; ttfl_score; on_court }[] }` ;
  - `group_picks` de la soirée : `ttId`, `playerId`, `gameId`, `isX2`.
- Produit :
  - `type NightPick = { ttId: number; pseudo: string; isMe: boolean; playerId: number | null; playerName: string; gameId: string | null; isX2: boolean; seasonTotal: number; monthTotal: number }` ;
  - `liveNightRanking(picks: NightPick[], boxes: Record<string, LiveBox>): { ttId; pseudo; isMe; live: number; minutes: number; state: 'pre'|'in'|'post'|'none'; projectedSeason: number; projectedMonth: number }[]`, où `live` = `ttfl_score × (x2 ? 2 : 1)` ; tri par `live` décroissant ;
  - `useLiveBoxes(gameIds: string[]): Record<string, LiveBox>` (hook) : interroge les matchs distincts toutes les **15 s** (`POLL_INTERVAL_MS = 15_000`, comme `LiveBoxScore.tsx`) tant qu'au moins un match est `status 2` ou pas encore commencé dans les 6 h ; s'arrête quand tous sont `status 3`.
- Affichage :
  - **par ligne :** pseudo, joueur, match (score, QT, temps restant), minutes, score TTFL live et pastille « live » ;
  - **en bas :** totaux projetés « si ça s'arrête là » ;
  - **statut :** « provisoire » quand tous les matchs sont finis, jusqu'au relevé de 9h.

- [ ] **Étape 1 : tests vitest.**
  - `liveNightRanking` : un pick x2 à 30 live → `live 60`, classé devant un pick simple à 45 ; `projectedSeason = seasonTotal + live`.
  - Pick avec `gameId: null` → `state 'none'`, `live 0`, toujours présent dans la liste.
  - Joueur absent du box score (DNP) → `live 0`, `minutes 0`, `state` = celui du match.
- [ ] **Étape 2 :** ÉCHEC. **Étape 3 :** implémenter. **Étape 4 :** vitest et `tsc` PASSENT.
- [ ] **Étape 5 :** commit `feat(web): nuit en direct du groupe (ESPN, 15 s)`.

### Tâche 7 : bilan « Face au groupe »

**Fichiers :**
- Modifier : `data/journal/bilan.py` (section `## 4. Face au groupe`)
- Tests : `tests/journal/test_bilan_groupe.py` (créer)

**Interfaces :**
- Consomme : `repo.group_picks_between(start, end)` (tâche 4).
- Produit : `face_au_groupe(rows: list[dict]) -> list[str]` (lignes markdown). Pour chaque soirée où sowbiba a un score : mon score, le meilleur score du groupe (pseudo), la médiane des 5 autres, l'écart cumulé au meilleur et l'écart cumulé à la médiane. Scores x2 comptés doublés.

- [ ] **Étape 1 : test.** Une soirée (moi 35 ; autres 54, 31, 35, 54, 35) donne une ligne contenant `meilleur 54 (LeMaritime)` et `médiane 35`, et un cumul « vs médiane : 0 ».
- [ ] **Étape 2 :** ÉCHEC. **Étape 3 :** implémenter et brancher dans `bilan.py`. **Étape 4 :** PASSE ; `PYTHONPATH=. ./venv/bin/python data/journal/bilan.py --md` s'exécute sans erreur.
- [ ] **Étape 5 :** commit `feat(journal): bilan face au groupe`.

### Tâche 8 : mise en production

- [ ] **Étape 1 :** appliquer la migration 038 en prod via l'API de gestion Supabase, **avec l'accord explicite de l'utilisateur**. Vérifier avec `has_table_privilege('anon','group_picks','select') = false`.
- [ ] **Étape 2 :** `./venv/bin/python -m pip install playwright && ./venv/bin/python -m playwright install chromium`.
- [ ] **Étape 3 :** l'utilisateur lance `! ./venv/bin/python -m engine.jobs.group_sync --login` et se connecte **lui-même** à TrashTalk dans la fenêtre ouverte. Ne jamais saisir son mot de passe à sa place.
- [ ] **Étape 4 :** `./venv/bin/python -m engine.jobs.group_sync --declare-x2 2026-12 Flavablazer=used Obskurt=used Tirouze=probable LeMaritime=unused fafane=unused`, puis un relevé manuel. Vérifier : 6 membres, 30 picks, 6 snapshots, totaux égaux au tableau de la page équipe.
- [ ] **Étape 5 :** fusion `--no-ff` dans `main`, push. Mettre à jour le crontab avec `crontab -` depuis `ops/crontab.ttfl` (cf. mémoire). Déployer avec `cd web && vercel --prod`, avec l'accord de l'utilisateur.
- [ ] **Étape 6 :** après le relevé de 00h10, vérifier `/course` : picks de la soirée, marque x2 « (0*2) » lue si présente, nuit en direct qui se met à jour. Ajuster le parseur si le format réel diffère de la fixture.
