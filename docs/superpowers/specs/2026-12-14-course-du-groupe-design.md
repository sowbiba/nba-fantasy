# Course du groupe — relevé nocturne des picks de l'équipe et page « Course du mois »

*Conçu avec l'utilisateur le 14/12/2026.*

## Intention

**Objectif de l'utilisateur : finir 1er de son groupe**, les 6 membres de son équipe TrashTalk #MNTBRLLS (LeMaritime, Tirouze, sowbiba, Flavablazer, fafane, Obskurt). Le classement de l'équipe face aux autres équipes ne compte pas.

Aujourd'hui, l'app ne connaît que les picks de l'utilisateur. Pour suivre la course, il envoie des captures d'écran de TrashTalk. On veut :
1. relever automatiquement, chaque nuit, ce que TrashTalk révèle à minuit sur chaque membre ;
2. une page qui montre où en est la course du mois et de la saison ;
3. plus tard, une règle de départage en fin de course (partie 2, hors du plan de la partie 1).

## Buts, non-buts, anti-buts

**Buts**
- Chaque nuit à **00h10** (heure de Paris), enregistrer pour chaque membre : total saison, pick du soir (joueur, score), total du mois, nombre de Best Picks, usage du x2.
- **Page « Course »** (propriétaire uniquement) :
  - classement saison et mois avec l'écart à sowbiba ;
  - picks de la veille ;
  - **x2 du mois encore disponible ou non** pour chaque membre ;
  - projection de fin de mois ;
  - **qui a grillé qui** sur les soirées à venir (joueurs bloqués par le cooldown de chaque membre).
- Mesurer, soir par soir, le pick de sowbiba (n°1 du moteur) face aux picks des 5 autres : rattacher ce suivi au bilan du journal des choix.

**Non-buts**
- Améliorer le classement de l'équipe ou partager les recos du moteur avec les autres membres.
- Modifier le pick du soir d'après les picks des autres (les picks sont cachés jusqu'à minuit).
- Faire entrer le « signal de foule » (joueurs choisis par plusieurs membres) dans le moteur. On le réexaminera **mi-janvier 2027**, avec un mois de données.

**Anti-buts** (ce qui ferait échouer le projet même s'il tourne)
- Données des autres membres visibles publiquement : l'app a un mode public, donc ces tables sont privées (clé service uniquement, comme la migration 028).
- Un relevé qui enregistre des données fausses en silence : par exemple une page de connexion lue comme un classement vide, ou un x2 mal lu.
- Rouvrir les débats entre joueurs que l'utilisateur a arrêtés le 24/11 : le pick reste le n°1 du moteur.
- Manipuler les identifiants ou les cookies du Chrome principal de l'utilisateur.

## Contraintes

- **Source :** TrashTalk, page équipe `https://fantasy.trashtalk.co/?tpl=team`, onglets Général, Deck N et Décembre (mois en cours).
  - **Onglet Général :** rang national, pseudo, total, dernier pick (« Joueur (N pts) ») et variation de rang.
  - **Onglet du mois :** total du mois et badges « BP xN ».
  - **Fiche d'un membre** (`?tpl=halloffame&ttpl=<id>`) : les **5 derniers picks** (date, joueur), son meilleur pick avec le x2 (« 76×2=152 pts ») et son pire pick.
  - **Aucun historique complet** des picks d'un membre n'est visible.
- **Révélation :** les picks de la soirée sont révélés à **00h00 heure de Paris**, quelle que soit l'heure de fermeture. Les scores sont mis à jour pendant la nuit et peuvent être corrigés plus tard (stat corrections NBA).
- **Total TrashTalk = somme des scores des picks, x2 compris, rien d'autre.** Vérifié le 11 et le 14/12/2026 : le total de sowbiba sur TrashTalk (1 842, puis 1 941) est égal à la somme des picks de l'app, x2 compris. Un Best Pick ne rapporte aucun point. La variation du total sert de **contrôle de cohérence** du x2 lu (voir ci-dessous).
- **x2 :** d'après l'utilisateur (14/12/2026), **TrashTalk indique le x2 d'un pick dès la révélation de 00h00**. Le relevé de 00h10 le **lit directement** dans le dernier pick de l'onglet Général : un pick x2 s'affiche **« Joueur (0*2) »** à minuit (score × 2, d'après l'utilisateur), un pick simple « Joueur (0 pts) ». Contrôle au relevé de 9h : variation du total ≈ 2 × score si x2, 1 × sinon. Un désaccord lève un avertissement, sans écraser la valeur lue.
- **Exécution :** PC de l'utilisateur, toujours allumé. Crontab versionné dans `ops/crontab.ttfl`, lanceur `ops/ttfl-cron.sh` (verrou, log, `notify-send` en cas d'échec). Synchros tracées dans `sync_log`.
- **Règles TTFL :** `docs/regles-ttfl.md` (cooldown J+30 dans les deux sens, x2 mensuel de novembre à avril).

## Approches envisagées

| Approche | Pour | Contre | Décision |
|---|---|---|---|
| **A. Claude pilote le Chrome principal** (session Claude lancée par cron) | aucune configuration, session TrashTalk existante | coûte de l'usage chaque nuit ; Chrome et l'extension doivent être ouverts ; le mode auto peut bloquer sans personne pour débloquer ; résultat variable d'une nuit à l'autre | secours |
| **B. Script Playwright, profil de navigateur dédié** | gratuit, rapide, déterministe ; indépendant du Chrome principal ; échec visible | une connexion manuelle à TrashTalk dans ce profil (mot de passe tapé par l'utilisateur), à refaire si la session expire | **choisie** |
| C. Appeler TrashTalk avec la session du Chrome principal | — | manipule les identifiants de l'utilisateur | écartée |

L'utilisateur a choisi **B**.

## Ce que l'utilisateur a décidé

- Gagner = finir 1er des 6.
- Relevé automatique à 00h10, par un script dans un profil dédié.
- Faire maintenant les usages 1 (moteur face au groupe) et 2 (page de course). Réexaminer le signal de foule mi-janvier.
- Le n°1 du moteur reste le pick. La règle de fin de course ne s'applique qu'entre options à moins de 3 pts d'écart (partie 2).

## Conception — partie 1

### Relevé (`engine/jobs/group_sync.py`)

- **Navigateur :** Playwright Chromium, profil persistant `~/.ttfl-tt-profile`, hors du dépôt, en mode headless.
- **Commande de connexion** `group_sync --login` : ouvre le profil avec écran ; l'utilisateur se connecte lui-même.
- **Garde de session :** si la page équipe ne contient pas le tableau du classement ni les 6 membres attendus, c'est la page de connexion. Le relevé n'écrit rien et sort en erreur, ce qui déclenche `sync_log` en erreur et la notification bureau, avec le message « TrashTalk déconnecté : lancer group_sync --login ».
- **Données lues :**
  - **onglet Général :** pseudo, identifiant TT du membre (lien de sa fiche), total, dernier pick, score et **marque x2** ;
  - **onglet du mois :** total du mois et nombre de Best Picks ;
  - **fiches des membres :** les 5 derniers picks (date et joueur). On les lit **à chaque relevé**, ce qui permet de rattraper une nuit manquée et de dater exactement chaque pick.
- **Créneaux** (crontab) :
  - **00h10** : picks révélés ;
  - **9h00** : scores stabilisés et contrôle du x2 de la veille.

  Les deux créneaux passent par `ttfl-cron.sh` (nouveau job `group`) pour profiter du verrou et de l'alerte.
- **Correspondance des joueurs :** associer le nom TrashTalk à `players.id` avec le même rapprochement de noms que les blessures ESPN (`match_injury_to_player`, accents compris). Si aucun joueur ne correspond, enregistrer le nom brut et lever un avertissement, sans échec du relevé.

### Stockage (migration `038_group_race.sql`)

Accès réservé à la clé service, RLS activée sans policy, `revoke` pour anon et authenticated (comme la migration 028).

- **`group_members`** : `tt_id` (clé), `pseudo`, `is_me`.
- **`group_picks`** : `(tt_id, date)` unique, `player_id` (nullable), `player_name_tt`, `score` (nullable tant que la soirée n'est pas notée), `is_x2` (lu à la révélation), `seen_at`, `updated_at`.
- **`group_snapshots`** : un relevé par membre et par créneau, avec `tt_id`, `taken_at`, `season_total`, `month_total`, `best_picks`, `national_rank`. Le contrôle du x2 et les courbes en dépendent.

Le pick de sowbiba est aussi enregistré dans `group_picks` (comparaison homogène). La table `picks` de l'app reste la référence du moteur.

### Déductions (Python pur, testées)

- **x2 du mois de M :** « utilisé » dès qu'une soirée du mois a `is_x2 = true` (lu à 00h10). **Contrôle** : la variation du total saison entre deux relevés du matin vaut environ (1 ou 2) × score, avec une tolérance pour les corrections de scores des autres soirées.
- **Joueurs bloqués de M pour la soirée F :** les picks de M à moins de 30 jours de F (R3). La liste est incomplète avant mi-janvier ; la page l'indique.
- **Projection de fin de mois :** total du mois + moyenne des 14 derniers soirs × soirées restantes du mois + x2 restant (évalué à la moyenne du membre).

### x2 de décembre 2026 (avant le premier relevé)

Avant le premier relevé (nuit du 14 au 15/12), les x2 joués du 1er au 13/12 ne sont pas visibles. On stocke une **déclaration manuelle**, avec un statut à trois valeurs (`utilisé`, `probable`, `non utilisé`) et une source (`déclaré` ou `relevé`). Déclaré par l'utilisateur le 14/12/2026 :

| Membre | x2 de décembre |
|---|---|
| Flavablazer | utilisé |
| Obskurt | utilisé |
| Tirouze | probable (sans certitude) |
| LeMaritime | non utilisé |
| fafane | non utilisé |

Un x2 **relevé** après le 14/12 remplace la déclaration. Si un membre déclaré « utilisé » ou « probable » en joue un deuxième dans le mois, le relevé l'emporte et un avertissement est levé. À partir de janvier, tout est relevé.

### La nuit en direct (dans `/course`)

- **Source :** ESPN (`site.api.espn.com/.../nba/scoreboard` et `/summary?event=`), qui fournit en direct les minutes, points, rebonds, passes, interceptions, contres, tirs (réussis/tentés, à 3 pts, lancers francs) et pertes de balle. Le flux live de la NBA (cdn.nba.com) renvoie 403.
- **Fonctionnement :** une route API côté serveur, réservée au propriétaire, récupère les box scores ESPN des matchs des 6 picks de la soirée, avec un cache d'environ 10 s, et calcule le score TTFL (R1). La page la rappelle **toutes les 15 s** tant qu'un des matchs est en cours, puis s'arrête.
- **Affichage :**
  - pour chaque pick : match (score, quart-temps, temps restant), minutes et score TTFL live ;
  - le classement de la nuit entre les 6 ;
  - les totaux saison et mois projetés (« si ça s'arrête là »).
- **Statut :** « live » pendant les matchs, puis « provisoire » jusqu'au relevé de 9h, qui donne le score officiel TrashTalk.
- **Correspondance des joueurs :** de ESPN à `players` par le nom normalisé (même rapprochement que les blessures).
- **Accueil :** le même score live pour le pick de l'utilisateur.

### Page web `/course` (propriétaire uniquement)

- Bandeau : « 3ᵉ · −56 du 1er · +57 sur le 4ᵉ » (saison) et « 1er · +6 » (mois).
- Tableau du mois : rang, pseudo, total du mois, écart, Best Picks, **x2 restant (oui/non)**, projection de fin de mois.
- Picks de la veille : joueur, score et x2 de chacun, avec ton pick mis en évidence.
- **Qui a grillé qui :** pour les 7 prochaines soirées, les joueurs du top 10 des recos ou du plan que chaque membre ne peut pas jouer.
- Courbe des totaux saison par membre (à partir de `group_snapshots`).

### Bilan

`data/journal/bilan.py` ajoute une section « Face au groupe » : pour chaque soirée, ton score face au meilleur, au médian et au pick de chaque membre, avec un cumul.

## Partie 2 (conçue plus tard, hors de ce plan)

**Règle de fin de course** : pendant les 7 derniers soirs d'un mois et les 3 dernières semaines de la saison, entre options à moins de 3 pts du n°1 :
- **en tête :** prendre l'option la plus sûre (plus forte probabilité de jouer, scores les plus réguliers) ;
- **derrière :** prendre l'option au plus fort potentiel, de préférence un joueur que le leader ne peut pas jouer.

Elle demande un historique de cooldown complet (vers mi-janvier). Elle passera par sa propre conception.

## Laissé au constructeur

- Les sélecteurs DOM exacts : la page équipe est rendue côté serveur, le texte se lit directement.
- Le format exact des notifications.
- La mise en page de `/course`, dans le style des pages existantes.
- La tolérance numérique du contrôle du x2.

## Refonte de la page `/course` (demandée le 14/12/2026, à faire)

L'affichage livré le 14/12 ne plaît pas à l'utilisateur. Il le veut **comme sur TrashTalk** :

- **Onglets :** Général · Deck de la semaine en cours · Deck précédent · Mois courant. Les classements de deck sont **lus sur les onglets « Deck N » de la page équipe** au relevé ; il faut les ajouter à la capture (`engine/group/capture.py`), au parseur et au stockage.
- **Lignes :** rang, pseudo, total, dernier pick et son score (comme TrashTalk), avec sowbiba en couleur.
- **Onglet du mois :** une **★ à côté du pseudo = x2 encore disponible ce mois-ci**. Un x2 « probable » est signalé à part.
- **Toucher un membre** ouvre sa fiche :
  - son x2 du mois ;
  - les **stars encore disponibles** ce soir, et celles qu'il a grillées, avec leur date de retour (J+30, R3).
- **Star = les 30 meilleures moyennes TTFL de la saison, 20 matchs joués minimum** (décision de l'utilisateur, 14/12/2026).
- La section « Qui a grillé qui » disparaît : elle est remplacée par la fiche du membre.
- On garde la nuit en direct (pendant les matchs) et la courbe, sous les onglets.
