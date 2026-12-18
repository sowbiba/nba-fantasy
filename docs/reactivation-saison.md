# Réactivation des syncs — début de saison

À dérouler dans l'ordre. Les étapes marquées **(prod)** écrivent dans Supabase.

## Une fois, dès que L1b est mergé

0. **(prod)** Appliquer la migration 020 : `supabase db push --linked` (dry-run d'abord).
   Vérifier : `select job, api_calls from sync_log order by id desc limit 1` fonctionne, et `recommendations` a les colonnes `projection, p_play, value, lock_value, locked_until, best_future`. Sans 020, les deux jobs échouent à leur première écriture.
1. **(prod)** Historique complet 2025-26 (priors S6 + backtest L2), depuis le PC :
   `./venv/bin/python -m engine.jobs.local_nightly --backfill-season 2025-26`
   Vérifier : `select season, count(*) from game_logs group by 1` (≈ 26 000 lignes pour 2025-26).
2. **(prod)** Effectifs 2026-27 à jour : `./venv/bin/python -m engine.jobs.local_nightly`
   Vérifier : `select count(*) from players where active` (≈ 450-530).

## Quand le calendrier 2026-27 est publié

3. **(prod)** Vérifier que `local_nightly` a chargé le calendrier (étape 2). Le calendrier est désormais chargé par le cron local depuis stats.nba.com : 
   Le calendrier est chargé sur une **fenêtre glissante** (J−5 à J+35, `SCHEDULE_PAST_DAYS` / `SCHEDULE_AHEAD_DAYS`), pas en entier : au 2026-09-27, `select game_type, count(*) from games where season='2026-27' group by 1` renvoyait 67 `preseason` + 92 `regular` (20/10 → 01/11).
   
   Note : `cdn.nba.com` renvoie 403 depuis l'IP locale au 2026-09-26 et n'est plus utilisé (L2a). Le cron local `local_nightly` charge le calendrier via stats.nba.com ; les box scores sont rattrapés chaque nuit par LeagueGameLog (scores des picks à J+1 ou J+2). Les statuts de match et le direct passent par ESPN (`daily_sync`, route `/api/live-box-score/[gameId]`).

4. **(prod)** Un passage de `daily_sync` depuis le PC : `./venv/bin/python -m engine.jobs.daily_sync`
   Vérifier :
   - `select game_type, count(*) from games where season='2026-27' group by 1` : la présaison est en `preseason`, et la **finale NBA Cup en `cup_final`** (préfixe `006`, ex. `0062600001` le 11/12/2026). Sinon : migration de correction du préfixe (voir le plan L1a, tâche 9, step 6).
   - `select * from nights order by date limit 5` : aucune soirée de présaison.

**Fait le 2026-09-27** : étapes 3-6 exécutées (calendrier, `daily_sync` local, workflow réactivé et run manuel OK, crontab `local_nightly` 23:50). 13 soirées créées (20/10 → 01/11), aucune de présaison. Reste : vérifier la finale NBA Cup (`0062600001`, 11/12) quand elle entrera dans la fenêtre, **début novembre**.

Constat du 2026-09-27 : `cdn.nba.com` renvoie aussi 403 depuis GitHub Actions (calendrier et scoreboard). Le calendrier ne vient donc que du cron local (stats.nba.com). Résolu par L2a : `daily_sync` (GitHub Actions) et le direct front (`/api/live-box-score/[gameId]`) utilisent désormais ESPN (`site.api.espn.com`) pour les statuts, scores et box scores — `cdn.nba.com` n'est plus appelé par aucun job ni par le front (le code de `engine/io/nba.py` reste dans le repo, mais n'est plus utilisé nulle part).

## Début de saison (20/10) : retester cdn.nba.com

Demande de l'utilisateur (2026-09-27) : le box score ESPN ne dit pas qui est sur le terrain (point « en jeu » perdu). Au premier soir de match, retester `https://cdn.nba.com/static/json/liveData/boxscore/boxscore_<gameId>.json` (et le scoreboard) depuis Vercel et depuis GitHub. S'il répond de nouveau : le direct repasse par cdn.nba.com (qui donne `oncourt`), ESPN en secours.

## Quelques jours avant le premier match (après L1c)

5. Activer le workflow : `gh workflow enable daily-sync.yml`.
6. Remplacer la ligne de crontab commentée (`sync.main`, qui n'existe plus) par la ligne `engine.jobs.local_nightly` de `docs/operations.md`.
7. Après le passage à l'heure d'hiver (25/10), vérifier les heures du cron GitHub (commentaire dans `daily-sync.yml`).

## Mise en prod L1c (front + auth)

**Important : `supabase db push` applique toutes les migrations locales non encore appliquées en prod, pas seulement la dernière.** Les migrations 021 (ajouts) et 022 (fin des écritures anon) sont toutes les deux dans `supabase/migrations/` : un `db push --linked` ordinaire les appliquerait **ensemble**, ce qui couperait les écritures anon avant que le nouveau front soit déployé et testé — sans filet si le nouveau front s'avère cassé. L'ordre ci-dessous pousse 021 seule, et 022 seulement après le test du pick sur le téléphone.

0. **(prod)** Prérequis manuels d'authentification (voir le plan L1c, tâche 4 : créer l'utilisateur owner dans Supabase Auth, régler le template d'e-mail OTP, `OWNER_EMAIL` et `SUPABASE_SERVICE_KEY` sur Vercel).
1. **(prod)** Pousser la 021 seule :
   ```bash
   mv supabase/migrations/022_lock_anon_writes.sql /tmp/022_lock_anon_writes.sql.bak
   supabase db push --linked --dry-run
   ```
   Vérifier que le dry-run liste **uniquement 021** (pas 022, puisqu'elle a été déplacée hors du dossier). Si autre chose apparaît, s'arrêter.
   ```bash
   supabase db push --linked
   ```
2. **(prod)** Déployer le front : pousser `main` (déploiement Vercel automatique depuis le 18/12/2026).
3. Se connecter par code sur le téléphone (menu Picks → Connexion) et **tester un pick** (réservation ou remplacement) depuis le nouveau front. Ne pas continuer tant que ce test n'est pas concluant.
4. **(prod)** Remettre la 022 en place et la pousser :
   ```bash
   mv /tmp/022_lock_anon_writes.sql.bak supabase/migrations/022_lock_anon_writes.sql
   supabase db push --linked --dry-run
   ```
   Vérifier que le dry-run liste **uniquement 022** cette fois, puis :
   ```bash
   supabase db push --linked
   ```
