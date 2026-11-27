# Robot de publication Salam Tokyo

Publie les posts Instagram de @salamtokyo.jp à l'heure prévue et relève les chiffres chaque matin.
Il tourne gratuitement sur GitHub Actions, même quand ton ordinateur est éteint, et n'utilise pas Claude.

## Comment ça marche

| Fichier | Rôle |
|---|---|
| `planning.csv` | une ligne par post : `id, date, heure (Paris), type, titre, statut, feed` |
| `medias/<id>/` | carrousel : `01.jpg`, `02.jpg`… (JPEG, 4:5) + `alt.txt` facultatif (une ligne par image) ; reel : `video.mp4` + `cover.jpg` facultatif |
| `legendes/<id>.txt` | la légende complète (hashtags compris) |
| `etat/publies.json` | ce qui est déjà en ligne, avec le lien (écrit par le robot) |
| `stats/resume.md` | le tableau du jour : vues, portée, enregistrements, partages… (écrit par le robot) |

- **type** : `reel`, `carrousel` ou `image`. **statut** : `pret` (sera publié), `brouillon` ou `annule`.
- **feed** (reels) : vide = le reel apparaît aussi dans le fil ; `non` = onglet Reels seulement.
- Les fichiers de `medias/` sont servis par GitHub Pages (`https://salamtokyo.github.io/robot/…`) :
  Instagram va les chercher à cette adresse. Le dépôt est donc public.

Robots (onglet **Actions**) :
- **Publier sur Instagram** : passe toutes les 10 min de 7 h à 23 h (heure de Paris), publie ce qui est dû.
  Un post raté de plus de 3 h n'est pas publié en retard : tu reçois un e-mail d'échec.
  Lancement manuel : *Run workflow* → `verifier` (contrôle tout, ne publie rien).
- **Stats Instagram** : chaque jour vers 6 h.
- **Prolonger la clé Instagram** : le 1er et le 15 du mois (la clé dure 60 jours).
- **Contrôle du planning** : à chaque ajout de post, vérifie formats, légende (2 200 caractères, 30 hashtags max) et fichiers.

Garde-fous : pas de double publication (état enregistré tout de suite + comparaison avec les derniers posts),
contrôle du quota Instagram (100 posts / 24 h), la clé n'apparaît jamais dans les journaux.

Ce que l'API ne fait pas : **épingler** un post (à faire dans l'appli), la musique de la bibliothèque Instagram.

## Réglage (une seule fois, ~20 min, sur ordinateur)

### 1. Créer l'app Meta
1. Va sur https://developers.facebook.com → *Mes apps* → **Créer une app** (connecte-toi avec ton compte Facebook ; accepte de devenir développeur si demandé).
2. Cas d'utilisation : **Gérer la messagerie et le contenu sur Instagram** (*Manage messaging & content on Instagram*). Nom : `Salam Tokyo robot`.
3. Si on te demande un portefeuille business, choisis celui de Salam Tokyo ou « je ne veux pas en associer un ».

### 2. Relier @salamtokyo.jp
1. Dans le menu de gauche : **Instagram** → **Configuration de l'API avec la connexion Instagram** (*API setup with Instagram login*).
2. Vérifie dans *Autorisations* que `instagram_business_content_publish` et `instagram_business_manage_insights` sont ajoutées (sinon clique *Ajouter*).
3. Section **Générer des tokens d'accès** → **Ajouter un compte** → connecte-toi avec @salamtokyo.jp → *Enregistrer*.
   - Si Meta refuse (« rôle testeur ») : *Rôles de l'app* → *Rôles* → *Ajouter des personnes* → **Testeur Instagram** → `salamtokyo.jp`,
     puis accepte l'invitation sur https://www.instagram.com/accounts/manage_access/ (onglet *Invitations de testeur*), et recommence l'étape 3.

### 3. Copier la clé dans GitHub
1. À côté de @salamtokyo.jp, clique **Générer un token** → copie la longue clé (valable 60 jours, le robot la prolonge).
2. Sur GitHub : dépôt `salamtokyo/robot` → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**.
   Nom : `IG_TOKEN`, valeur : la clé. *Add secret*.
3. Ne colle la clé nulle part ailleurs (ni dans un chat, ni dans un fichier).

### 4. Tester
Onglet **Actions** → *Publier sur Instagram* → **Run workflow** → `verifier`.
Le journal doit afficher : `Clé Instagram OK : @salamtokyo.jp …`.

### 5. (Facultatif) Renouvellement 100 % automatique
Si un jour Meta renvoie une clé différente en la prolongeant, le robot peut la réenregistrer seul avec une clé GitHub :
GitHub → *Settings* (ton profil) → *Developer settings* → *Fine-grained tokens* → accès au seul dépôt `robot`,
permission **Secrets : Read and write** → secret `GH_PAT` dans le dépôt. Sans elle, tu reçois un e-mail et tu refais l'étape 3.

## Pour Claude
- Ajouter un post : fichiers dans `medias/<id>/`, légende dans `legendes/<id>.txt`, ligne dans `planning.csv` (statut `pret`), puis push.
  Le workflow *Contrôle du planning* doit être vert.
- Lire les résultats : `stats/resume.md` et `etat/publies.json` (pas besoin d'ouvrir Instagram).
- Tests hors ligne : `pip install requests pillow pytest && python -m pytest -q tests`.
