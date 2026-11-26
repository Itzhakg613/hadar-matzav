# חדר מצב – Hadar Matzav

איסוף אוטומטי ממקורות פתוחים של סכנות לישראל וליהודים בעולם: ביטחון, אנטישמיות, אזהרות מסע (מל״ל) וזירה מדינית-משפטית. מתעדכן כל שעה, ניתן להתקנה בטלפון, ומפרסם התראות חמורות בחשבון X.

**האתר:** https://itzhakg613.github.io/hadar-matzav/

---

## Comment ça marche (FR)

- Toutes les heures, GitHub Actions lance `scripts/fetch.py` : il lit ~45 flux d'actualité en hébreu, anglais, français, allemand, espagnol et russe (ynet, N12, Walla, Israel Hayom, Srugim, Arutz 7, Times of Israel, JPost, JNS, JTA, Forward, Algemeiner, JForum, Alma, Long War Journal, avis de voyage du Département d'État américain, Google News…), classe chaque article par domaine et gravité avec des mots-clés, et écrit `site/data/alerts.json`.
- Chaque alerte a un bouton **« שיתוף ב-X »** : il ouvre un post déjà rédigé sur ton compte X, tu n'as qu'à appuyer sur « Poster ». Un autre bouton **« שיתוף »** permet de partager sur WhatsApp, Telegram, etc. Le résumé des 24 dernières heures se partage aussi en un clic.
- (Option avancée, désactivée par défaut : `scripts/post_x.py` peut publier automatiquement via l'API X payante – voir plus bas.)
- Le site (`site/`) est publié automatiquement sur GitHub Pages. C'est une appli web installable (PWA).

## Réglages – `config.json`

| Clé | Rôle |
|---|---|
| `feeds` | la liste des sources (on peut en ajouter ou en retirer) |
| `keep_days` | nombre de jours d'historique (14) |
| `x.enabled` | `true` pour activer la publication automatique sur X (désactivée par défaut) |
| `x.min_severity` | 3 = seulement les alertes graves ; 2 = aussi les moyennes |
| `x.max_posts_per_day` | limite de publications par jour (12) |
| `x.include_link` | `true` ajoute le lien de l'article (un post avec lien coûte plus cher sur l'API X) |
| `x.daily_digest` / `daily_digest_hour_israel` | résumé quotidien et son heure |

Pour modifier : ouvrir `config.json` sur GitHub → icône crayon → modifier → **Commit changes**. Le site se met à jour tout seul.

## Option avancée : publication automatique sur X (désactivée)

Mettre `x.enabled` à `true` dans `config.json`, puis ajouter les clés de l'API X.

### Clés X (secrets du dépôt)

Settings → Secrets and variables → Actions → New repository secret :
`X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_TOKEN_SECRET`.
Sans ces clés, le site fonctionne normalement et rien n'est publié sur X.

## Limites

Le tri est automatique (mots-clés) et peut se tromper : vérifier la source avant de relayer. Ce n'est pas un système d'alerte : en temps réel, seule l'application du Commandement du front intérieur fait foi.
