# Exploitation (sync, structure, commandes)

## Sources de données

| Besoin | Source | Auth |
|--------|--------|------|
| Scoreboard du jour (statuts, scores), box score en direct | ESPN `site.api.espn.com` (scoreboard + summary) | Aucune |
| Calendrier (35 jours à venir), historique de la saison (box scores) | `nba_api` (Python wrapper de stats.nba.com), depuis le PC local uniquement | Aucune |
| Blessures et statuts joueurs | ESPN `/nba/injuries` (endpoint global) | Aucune |

`cdn.nba.com` n'est plus appelé par aucun job (`daily_sync`, `local_nightly`) depuis 2026-09 : il renvoie 403 partout (PC comme GitHub Actions). Le code (`engine/io/nba.py`) reste dans le repo mais n'est plus utilisé. Voir `docs/reactivation-saison.md`.

---

## Rythme de synchronisation (cron)

**Le PC (toujours allumé) est la synchro principale** depuis le 14/11/2026 ; GitHub Actions n'est qu'un filet de sécurité (ses runs planifiés sont souvent retardés de 1 à 3 h ou sautés : 4 à 6 runs sur 10 par jour constatés, et la dernière synchro passait plus de 2 h avant la fermeture 10 soirs sur 24).

Cron local, heures de Paris — source versionnée : `ops/crontab.ttfl`, lanceur `ops/ttfl-cron.sh` (un seul job à la fois par verrou, sortie dans `/tmp/ttfl-local.log`, échec dans `~/ttfl-sync-failures.log` avec notification bureau). Pour réinstaller : remplacer le bloc TTFL de `crontab -e` par le contenu de `ops/crontab.ttfl`.

| Heure | Job | Rôle |
|---|---|---|
| 23 h 50 | `nightly` | effectifs, calendrier, stats des 3 dernières semaines (corrections NBA), matchups |
| 00 h 05 | `daily` | recos et plan de la nouvelle soirée dès que le deck change de date |
| 7 h 30, 9 h 00 | `morning` | stats de la nuit (sans matchups, indisponibles le matin), scores des picks, recos |
| 9 h 30 → 12 h 00 | `retry` | matchs dont le box score était encore incomplet |
| 10 h 20 → 15 h 20 | `daily` | blessures ESPN et recos, toutes les heures |
| 16 h 00 → 23 h 45 | `daily` | toutes les 15 minutes jusqu'à la fermeture |

GitHub Actions (`.github/workflows/daily-sync.yml`, UTC) : `23 5,10,15 * * *` et `37 16-22 * * *`, jamais à la minute 0 (créneau le plus chargé). Aucun changement au passage d'heure. Hors saison, cron local et workflow sont désactivés.

Blessures : une panne ESPN remonte en avertissement dans `sync_log` (elle passait pour une synchro réussie). Quand ESPN retire un joueur de sa liste, `players.injury_last_status` / `injury_last_seen` (migration 034) gardent son dernier statut daté : la période de sécurité de 7 jours s'applique depuis cette date.

## Structure du code

```
nba-fantasy/
├── engine/                             # Backend Python
│   ├── config.py                      # Env vars, constantes
│   ├── rules/                         # Règles TTFL pures (cooldown, scoring, calendrier)
│   ├── stats/                         # Projection, P(joue), agrégats, team_defense
│   ├── strategy/                      # Optimiseur d'affectation (planner), horizon SR
│   ├── explain/                       # Argumentaires et libellés
│   ├── io/                            # Supabase, cdn.nba.com, stats.nba.com, ESPN (fetch/push)
│   └── jobs/
│       ├── daily_sync.py              # Passage complet (GitHub Actions)
│       ├── local_nightly.py           # Effectifs + LeagueGameLog + matchups (PC local)
│       └── backtest.py                # Backtest lecture seule + rapport Markdown (voir § Backtest)
├── tests/                             # tests unitaires (pytest)
├── web/                               # Frontend Next.js 16
│   ├── src/app/                       # Pages (App Router)
│   │   ├── page.tsx                   # "Ce soir"
│   │   ├── player/[id]/page.tsx       # Fiche joueur
│   │   ├── games/                     # Matchs (calendrier, résultats, matchups défensifs)
│   │   ├── series/                    # Détail d'une série playoffs
│   │   ├── picks/                     # Mes picks (2 onglets)
│   │   ├── strategy/page.tsx          # Stratégie + plan hebdo
│   │   ├── injuries/                  # Blessés par équipe
│   │   └── api/                       # Route handlers (server-side : reminders, live-box-score)
│   ├── src/components/                # RecommendationCard, BottomNav, etc.
│   ├── src/lib/supabase/              # Clients Supabase (public/server/admin)
│   └── src/types/index.ts             # Types TypeScript partagés
├── supabase/
│   ├── schema.sql                     # Schema initial
│   └── migrations/                    # Migrations additionnelles
├── ttfl-stats/                        # Mini-site bookmarklet TTFL (standalone)
└── docs/superpowers/                  # Spec + plan d'implémentation
```

### Design system frontend

- **Typography** : Bebas Neue (display) + Space Grotesk (body)
- **Accent** : ember-orange (#ff5b1f) + gold (#f7c948)
- **Surface** : noir profond avec glow radial + grain
- Tokens CSS dans `web/src/app/globals.css` (`--color-flame`, `--radius-card`, `--shadow-elite`...)
- Classes utilitaires : `.flame-text`, `.gold-text`, `.stagger`, `.animate-pulse-red`, etc.

---

## Commandes utiles

### Setup

```bash
# Backend Python
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Frontend
cd web && npm install
```

### Variables d'environnement

`.env` à la racine :
```
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_SERVICE_KEY=sb_secret_xxx
```

`web/.env.local` :
```
NEXT_PUBLIC_SUPABASE_URL=https://xxx.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=sb_publishable_xxx
```

**Attention : `web/.env.local` pointe la prod. En `npm run dev`, un pick ou une correction écrit en production.**

Une soirée fermée dès le premier tip-off (avant minuit Paris) ne peut être corrigée qu'après minuit Paris : `correct_pick` s'applique aux soirées passées, et la page Picks n'offre "Corriger" que pour les dates antérieures à aujourd'hui (M9, revue finale L2a).

### Exécution

```bash
# Sync manuel (tel que GitHub Actions) — écrit aussi team_elo/game_predictions
# (L3a §3, colonne Force du classement et probabilités de victoire en mode
# connecté) : nécessite la migration 030 appliquée, sinon l'étape Elo échoue
# et n'écrit rien (isolée par `_step`, le reste du job — recommandations,
# plan — continue quand même, voir « Lecture seule » plus bas).
source venv/bin/activate && python -m engine.jobs.daily_sync

# Job local (effectifs, calendrier stats.nba.com, LeagueGameLog, tel que le cron local)
python -m engine.jobs.local_nightly

# Chargement d'une saison complète (une fois) :
./venv/bin/python -m engine.jobs.local_nightly --backfill-season 2025-26

# Tests
python -m pytest tests/ -v

# Frontend dev — écrit en prod (voir l'avertissement ci-dessus)
cd web && npm run dev

# Deploy Vercel : automatique depuis le 18/12/2026
#   push sur main        → production (ttfl-advisor.vercel.app)
#   push d'une autre branche → déploiement de prévisualisation
#   commit sans changement dans web/ → build ignoré (git diff --quiet HEAD^ HEAD -- .)
# Projet Vercel « web », dossier racine « web ». Migrations : à appliquer AVANT le push.
# Secours manuel (depuis la racine du dépôt, à cause du dossier racine) : npx vercel --prod
```

### Crontab local (complément du GitHub Action)

Deux runs locaux par jour (stats.nba.com bloque les IPs GitHub) : effectifs, calendrier et surtout box scores (`LeagueGameLog`), seule source des scores des picks. Le run de 23 h 50 passe avant la fin des matchs US de la nuit ; celui de 9 h 00 (ajouté le 2026-10-31) les charge et score les picks le matin même, au lieu du soir suivant.

```
50 23 * * * cd /home/isow/workspace/perso/nba-fantasy && ./venv/bin/python -m engine.jobs.local_nightly >> /tmp/ttfl-local.log 2>&1 || { echo "$(date '+\%F \%T') TTFL local KO" >> /home/isow/ttfl-sync-failures.log; DISPLAY=:0 notify-send -u critical "TTFL local KO" "voir /tmp/ttfl-local.log" 2>/dev/null; }
0 9 * * * (même commande)
```

Pick non scoré dans la journée : lancer `./venv/bin/python -m engine.jobs.local_nightly` à la main (idempotent).

## Backtest

`engine/jobs/backtest.py` simule `best_available` et `plan` (dans les deux modes de blessures, et un ou plusieurs `decay` pour `plan`) sur une fenêtre passée, et compare le résultat aux vrais picks de l'utilisateur sur les mêmes soirées. Rapport Markdown en sortie, pas d'interface web.

```bash
./venv/bin/python -m engine.jobs.backtest --season 2025-26 --from 2026-02-01 --to 2026-04-12
# --decay 0.97,0.985,1.0   : variantes de decay pour `plan` (diagnostic, en plus du décay par défaut)
# --out docs/backtest/2025-26-sr.md   : chemin du rapport (défaut : docs/backtest/<saison>-sr.md)
# --elo-k 30 --elo-hca 55 --elo-eps 200   : paramètres Elo pour la ligne « best_available + écart de
#   force » (défaut : PRODUCTION_ELO — k=50, home_advantage=20, elo_per_share=300) ; le rapport les
#   imprime toujours dans les Limites, pour que le rapport dise avec quels paramètres il a tourné
#   (review finale L3a, Important 3)
```

**Lecture seule** : le job n'appelle que les méthodes `load_*` de `SupabaseRepo` — aucune écriture, aucune ligne `sync_log` (contrairement à `daily_sync`/`local_nightly`). Testé par `tests/jobs/test_backtest_job.py` avec un faux repo dont seules les méthodes de lecture nécessaires sont déléguées ; tout le reste (écritures, `sync_log`, futures méthodes) lève une `AssertionError`.

**Limites** :
- Aucun historique des statuts de blessures en base : le rapport donne deux bornes plutôt qu'une vérité unique — `none` (personne n'est jamais déclaré blessé : pessimiste) et `dnp_oracle` (un joueur ayant DNP le soir même après avoir joué au moins un de ses 5 derniers matchs est déclaré « Out » : optimiste). L'utilisateur, lui, avait l'information du jour : la comparaison équitable est entre les deux bornes, pas contre l'une des deux isolément.
- La saison 2024-25 n'est pas chargée en base → fenêtre par défaut février-avril de la saison en cours (peu d'historique de profils avant février).
- Chaque simulation démarre amorcée par les vrais picks de l'utilisateur des 30 jours avant le début de la fenêtre (cooldown R3 et x2 du mois en cours, R10) : la comparaison démarre sous les mêmes contraintes. Au-delà, l'historique simulé de chaque stratégie diverge du sien au fil des soirées — voulu, c'est ce qu'on compare.
- Si la fenêtre se termine avant la fin d'un mois x2 : asymétrie en faveur de `plan` pour ce mois — `best_available` (référence naïve, x2 sur la dernière soirée du mois) perd le x2 hors fenêtre, alors que `plan` (planificateur MILP, S3) peut le poser plus tôt dans le mois s'il voit la fin du mois dans son horizon de 35 jours — signalé dans le rapport quand c'est le cas.
- Comparaison restreinte à la saison régulière (R14, R10 : pas de x2 en playoffs).
- Le rapport montre la moyenne réelle de l'utilisateur deux fois : via `picks.actual_score` (officiel, ce que l'app a enregistré) et via les logs (`user_result`, notée comme les simulations) — avec le nombre de soirées où les deux diffèrent.

## Rapport Elo

`engine/jobs/elo_report.py` rejoue une saison déjà jouée match par match (Elo maison, `engine/stats/elo.py`) pour choisir les paramètres (`k`, `home_advantage`, `elo_per_share`) et mesurer l'apport de la correction blessures. Rapport Markdown en sortie, pas d'interface web.

```bash
./venv/bin/python -m engine.jobs.elo_report --season 2025-26
# --from 2025-12-01   : début de la fenêtre d'évaluation (défaut : 1er décembre de la saison)
# --out docs/backtest/elo-2025-26.md   : chemin du rapport (défaut : docs/backtest/elo-<saison>.md)
# --k 15,20,25,30 --hca 40,70,100,130 --eps 0,150,300,450,600   : grilles k / home_advantage /
#   elo_per_share séparées par des virgules, pour élargir la recherche au-delà de la grille par
#   défaut du module (chaque option omise garde sa grille par défaut)
```

**Lecture seule** : le job n'appelle que les méthodes `load_*` de `SupabaseRepo` (via `engine.backtest.data.load_season`) — aucune écriture. Testé par `tests/jobs/test_elo_report.py` avec un faux repo dont seules les méthodes de lecture nécessaires sont déléguées ; tout le reste lève une `AssertionError`.

**Rejeu** : les vrais matchs (saison régulière, finale NBA Cup `cup_final` comprise bien qu'elle ne soit pas une soirée TTFL, playoffs ; terminés, scores connus — `is_competitive`) sont rejoués en ordre chronologique depuis le début de la saison, notes de départ 1500 pour chaque équipe — pas de fuite du futur (même filtre que `ratings_before`). Seuls les matchs de la fenêtre d'évaluation (défaut à partir du 1er décembre) comptent dans les métriques ; les matchs antérieurs ne servent qu'à faire chauffer les notes. Les notes sont mises à jour de proche en proche (`apply_game`, helper incrémental partagé avec `ratings_before`) : une seule passe par combinaison `(k, home_advantage)` plutôt qu'un appel à `ratings_before` par soirée (O(n) plutôt que O(n²)). La mise à jour des notes ne dépend jamais de `elo_per_share` (qui ne corrige que la probabilité prédite, pas le résultat observé) : les 4 valeurs de la grille `elo_per_share` sont évaluées sans rejouer les notes, un seul passage par `(k, home_advantage)` suffit pour les 4.

**Grille** : par défaut `k ∈ {15, 20, 25}`, `home_advantage ∈ {40, 70, 100}`, `elo_per_share ∈ {0, 150, 300, 450}` (36 combinaisons) — élargissable sans toucher au code via `--k`/`--hca`/`--eps` (voir la commande ci-dessus). Métriques par combinaison : taux de victoires à domicile réel sur la fenêtre, précision (favori prédit gagnant), score de Brier, perte logarithmique. Référence naïve : probabilité constante = fréquence de victoires à domicile observée sur la fenêtre. Une combinaison sans aucun match dans la fenêtre (`n = 0`, grille trop large pour une fenêtre courte) a une perte logarithmique infinie : jamais choisie comme « meilleur jeu » ; si TOUTES les combinaisons sont dans ce cas, le rapport ne montre aucun « meilleur jeu » plutôt qu'un faux gagnant à 0.

**Absent de production 0.05** : le seuil « joueur de rotation » (`ABSENT_MIN_SHARE`, `engine.stats.elo`) est le même en calibration (`elo_report`) et en production (`engine.strategy.inputs.absent_shares`, utilisé par `daily_sync` et par le facteur « écart de force ») — un seul seuil partagé, pour que la correction appliquée en production corresponde à celle mesurée par le rapport qui a choisi `elo_per_share` (review finale L3a, Important 2).

**Correction blessures (calibration)** : absents = joueurs de rotation de l'équipe (part de production `team_shares` ≥ 5 %, sur les logs strictement antérieurs au match) sans minutes ce soir-là (log absent ou 0 minute) — pas les statuts d'indisponibilité réels (aucun historique en base) : contrairement au backtest L2, pas besoin d'oracle `dnp_oracle`, le rejeu regarde après coup si le joueur a effectivement joué.

**Rapport** : meilleur jeu de paramètres (perte logarithmique minimale sur la grille), apport de la correction blessures (meilleur jeu avec `elo_per_share` possiblement > 0 vs meilleur jeu à `elo_per_share = 0`), avertissement si le meilleur k ou home_advantage tombe sur une borne de la grille cherchée (⚠, signe que la vraie plage optimale est peut-être hors grille), pente des moindres carrés de l'écart réel sur l'écart attendu avant-match (vérifie `points_per_elo`, ≈1 attendu), tableau complet trié par perte logarithmique.

**Choix de k — ne pas prendre le minimum brut de la grille** : sur 2025-26 (démarrage à froid depuis 1500, pas de saison antérieure en base), le minimum de perte logarithmique dérive vers un k élevé (plateau 50-80) pour deux raisons qui ne tiendront pas en production 2026-27 (notes reportées d'une vraie saison précédente, régressées 25 % — un k élevé y ferait suivre le tanking de fin de saison précédente) : convergence depuis 1500 et volatilité de fin de saison (tank/repos). Choisir le plus petit k à ~0.002 de perte logarithmique du minimum du plateau (pas le minimum brut), documenter ce choix et pourquoi il diffère de l'optimum de grille, et revisiter à la mi-décembre 2026 avec un rejeu sur la saison 2026-27 (le premier échantillon vraiment représentatif d'un démarrage « chaud »).

**Limites** :
- La proxy « absent = sans minutes ce soir-là » est optimiste par construction (dans la réalité, les rapports de blessures existaient avant le match) — sans fuite pour autant, le résultat du match n'entre jamais dans la correction elle-même.
- Une seule saison chargée en base à ce stade → pas de validation croisée entre saisons, les paramètres choisis sont ceux qui minimisent la perte logarithmique sur 2025-26 uniquement.
- Fenêtre par défaut à partir du 1er décembre : les deux premiers mois de la saison ne servent qu'à faire chauffer les notes depuis 1500, sans compter dans les métriques.
- `points_per_elo` (1/28, le réglage 538 pour k≈20) n'est pas recalibré : à k élevé, l'écart de points attendu (stocké dans `game_predictions`, utilisé par le seuil du facteur « écart de force ») est probablement surestimé — la pente affichée dans le rapport le vérifie.

### Paramètres Elo de production

`PRODUCTION_ELO` (`engine/stats/elo.py`, à côté de `EloParams`, dont les défauts restent inchangés pour les tests) fige les paramètres choisis sur le rapport `docs/backtest/elo-2025-26.md` : `k = 50`, `home_advantage = 20`, `elo_per_share = 300` (correction blessures), `points_per_elo = 1/7` (recalibré, pente écart réel/écart attendu ≈ 4 avec 1/28). `daily_sync.main()` et `backtest.main()` (défauts de `--elo-k`/`--elo-hca`/`--elo-eps`) l'utilisent par défaut ; `elo_report` n'en a pas besoin, il ne fait que rejouer une grille. Choisi sur une saison de départ à froid (pas de saison 2024-25 en base) : à revoir à la mi-décembre 2026 sur les données 2026-27.

## Tests SQL

Les fonctions et triggers SQL (migrations 017+) sont testés sur un Postgres jetable, reconstruit à chaque session de tests depuis `schema.sql` et toutes les migrations.

```bash
docker run -d --rm --name ttfl-pg -e POSTGRES_PASSWORD=pg -p 55432:5432 postgres:17
TEST_DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres ./venv/bin/python -m pytest tests/sql -v
docker stop ttfl-pg
```

Sans `TEST_DATABASE_URL`, ces tests sont ignorés. En CI, un service Postgres les fait tourner à chaque push.

## Rappels (Web Push + Telegram)

Rappel d'oubli de pick (−2 h puis −30 min avant `closing_at`). Web Push en priorité, Telegram en secours si `notifyAll` ne délivre rien.

**Vérification du deck sur 7 jours** (depuis le 24/11/2026, `web/src/lib/deck-entries.ts` + `deckAlerts` dans `web/src/lib/reminders.ts`) : à chaque appel de la route (toutes les 15 min), chaque pick des 7 prochaines soirées est comparé à la proposition du moteur. Le soir même, c'est la reco n°1, si elle dépasse le pick de plus de 3 points. Les soirs suivants, c'est le dernier `plan`, qui applique déjà la marge de 3 points aux réservations. Deux alertes possibles :
- `deck_injury` : le joueur pické est signalé, quel que soit son statut (même Probable), avec la proposition du moteur ;
- `deck_change` : le moteur propose un autre joueur.

Chaque alerte n'est envoyée qu'une fois par changement (`reminders_sent`, clé `night|kind|key`). Rien n'est envoyé entre 00:00 et 07:00. Un échec de cette vérification est journalisé sans faire échouer les rappels du soir.

**Variables d'environnement** (Vercel, jamais commitées) :

| Variable | Rôle |
|----------|------|
| `NEXT_PUBLIC_VAPID_PUBLIC_KEY` | Clé publique VAPID, exposée au navigateur pour `pushManager.subscribe` |
| `VAPID_PRIVATE_KEY` | Clé privée VAPID, côté serveur uniquement (`web/src/lib/notify.ts`) |
| `REMINDERS_SECRET` | Secret Bearer attendu par `POST /api/reminders` (comparaison à temps constant) |
| `TELEGRAM_BOT_TOKEN` | Token du bot Telegram, secours si aucun push n'est délivré |
| `TELEGRAM_CHAT_ID` | Chat Telegram cible pour le secours |

**Stockage** : migration 024 (`push_subscriptions`, `reminders_sent`), accès par la clé service uniquement (RLS activée, pas de policy). `web/public/sw.js` est le service worker écrit à la main (pas de génération) qui reçoit les push et affiche la notification.

**Déclenchement** : `supabase/manual/reminders_cron.sql`, à exécuter une fois en prod après avoir créé le secret dans Vault (`select vault.create_secret('<valeur REMINDERS_SECRET>', 'reminders_secret');`). Il installe un job `pg_cron` (`ttfl-reminders`, toutes les 15 min) qui `POST` sur `https://ttfl-advisor.vercel.app/api/reminders` avec `Authorization: Bearer <secret Vault>`. La route (`web/src/app/api/reminders/route.ts`) répond `{ sent: n }`, `401` si le secret ne correspond pas, `500` si `REMINDERS_SECRET` ou `SUPABASE_SERVICE_KEY` est absente côté serveur — elle ne doit jamais planter, `pg_cron` l'appelle sans surveillance.

**Test manuel** : se connecter (menu Picks → Connexion), aller sur `/rappels`, « Activer les rappels », puis « Envoyer une notification de test ». Sur iPhone, l'app doit d'abord être ajoutée à l'écran d'accueil (Web Push indisponible dans Safari hors PWA installée).

## Relevé du groupe (course du groupe)

`engine/jobs/group_sync.py` lit chaque nuit la page équipe TrashTalk (#MNTBRLLS) et la fiche des 6 membres **dans le Chrome de l'utilisateur**, déjà connecté à TrashTalk : une session Claude sans fenêtre (`claude -p --chrome --model haiku`, `engine/group/capture.py`) pilote l'extension Claude in Chrome. Le texte des pages est repris tel quel dans les résultats de `get_page_text`, jamais réécrit par le modèle. Un navigateur automatisé (Playwright) est refusé par la vérification Cloudflare de TrashTalk (essai du 14/12/2026). Le relevé lit aussi les onglets « Deck » en cours et précédent : ils ont le même texte que l'onglet du mois et sont reconnus par leur ordre (seul le deck en cours porte « Classement decks courant ») ; une séquence douteuse est ignorée avec un avertissement. Données écrites dans les tables privées des migrations 038 et 039 (`group_deck_totals`, par numéro de deck ; clé service uniquement).

- **Prérequis :** Chrome ouvert avec l'extension Claude in Chrome connectée, session TrashTalk active dans Chrome, `claude` connecté (chemin forcé par `CLAUDE_BIN` si besoin). Coût : environ 0,02 à 0,05 $ et 2 minutes par relevé.
- **Créneaux** (`ops/crontab.ttfl`) : `group` à 00h10 (picks révélés à minuit, x2 lu sur « Joueur (0*2) ») ; `groupcheck` à 9h05 (scores de la nuit, contrôle du x2 par la variation des totaux).
- **Échec :** si la page équipe manque à la capture ou ne montre pas les 6 membres, le relevé n'écrit rien, `sync_log` (`group_sync`) passe en erreur et la notification bureau part. Vérifier Chrome, l'extension et la connexion TrashTalk.
- **Membres :** identifiants TrashTalk dans `MEMBER_IDS` (`engine/group/capture.py`). Un nouveau membre s'y ajoute.
- **x2 déclarés à la main :** `./venv/bin/python -m engine.jobs.group_sync --declare-x2 2026-12 Flavablazer=used Tirouze=probable …` (un x2 relevé ensuite l'emporte).
