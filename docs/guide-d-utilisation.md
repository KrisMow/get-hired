---
title: Guide d'utilisation
tags:
  - guide
aliases:
  - Mode d'emploi
  - Comment utiliser le système
---

# Guide d'utilisation

> [!info] English version: [[how-to-use-the-system|How to use the system]]

Ce guide s'adresse à la personne qui cherche un emploi. Vous n'avez besoin d'aucune connaissance en code, et d'un tout petit peu d'Obsidian, expliqué plus bas.

- **Vous l'utilisez au quotidien ?** Lisez de [[#L'idée en bref]] à [[#Les mots que vous verrez]].
- **Vous l'installez pour la première fois ?** Allez à [[#Première installation]]. Il faut le terminal une fois ; ensuite, tout se passe dans Obsidian.
- **Vous préférez les boutons aux propriétés ?** Voir [[#Le tableau de bord web]].
- **Vous préférez simplement demander ?** Voir [[#Demander à votre IA]].
- **Vous voulez l'affiner ?** Voir [[#Utilisateurs avancés - où régler les choses]].

> [!note] Les noms des vues, des écrans et les valeurs des propriétés restent en anglais, tels que vous les verrez à l'écran (**Triage**, **To approve**, `apply`, `sent`…).

---

## L'idée en bref

> [!abstract] En quatre lignes
> 1. Chaque matin, le système trouve de nouvelles offres d'emploi et les trie pour vous.
> 2. Vous dites oui / peut-être / non à celles sur lesquelles il hésite.
> 3. Il rédige une candidature pour chaque offre à laquelle vous avez dit oui. Vous la lisez, la corrigez si besoin, et la validez.
> 4. Il prépare un dossier prêt à envoyer. Vous l'envoyez vous-même et le marquez comme envoyé.
>
> Tout le reste (trouver les offres, supprimer les doublons, noter, rédiger, relancer) se fait tout seul.

---

## Votre routine quotidienne (10 à 20 minutes)

| Étape | Où (dans Obsidian) | Ce que vous faites |
|---|---|---|
| 1 | Votre boîte mail | Lisez l'e-mail **récapitulatif quotidien** (digest) : combien d'offres et de candidatures vous attendent. |
| 2 | `1-bases` › `job-postings` › **Triage** | Répondez `apply`, `maybe` ou `no` à chaque offre. |
| 3 | `1-bases` › `job-applications` › **To approve** | Lisez chaque candidature, modifiez-la si vous voulez, puis validez-la ou refusez-la. |
| 4 | `1-bases` › `job-applications` › **Approved** | Envoyez vous-même chaque dossier d'envoi, puis marquez-le `sent`. |
| 5 | `1-bases` › `job-applications` › **Replied** | Si une entreprise a répondu, poursuivez l'échange et mettez le statut à jour. |

Inutile de le faire tous les jours. Rien n'est perdu si vous sautez un jour : les offres et les candidatures vous attendent simplement.

Vous pouvez faire les étapes 2 à 5 dans les Bases, comme le montre ce guide, avec des boutons dans le [[#Le tableau de bord web|tableau de bord web]], ou en [[#Demander à votre IA|demandant à votre IA]]. Les trois modifient les mêmes notes : vous pouvez les combiner.

> [!tip] Vos décisions prennent effet au **prochain passage** (en général le lendemain matin). Répondez aujourd'hui, voyez le résultat demain. Si vous ne pouvez pas attendre les dossiers d'envoi, voir [[#Obtenir les dossiers d'envoi sans attendre]].

---

## Obsidian en deux minutes

Obsidian est l'application dans laquelle vit ce système. Voici tout ce qu'il faut savoir :

- **Le coffre** (vault) est le dossier qui contient tout. Quand vous ouvrez Obsidian, vous êtes dedans. Ses fichiers et dossiers sont listés à gauche.
- **Une note** est une page. Chaque offre d'emploi est une note, chaque candidature aussi.
- **Les propriétés** sont les petits champs en haut d'une note (titre, entreprise, statut…). Dans ce système, on change les choses en changeant une propriété.
- **Une Base** est une page qui liste de nombreuses notes à la fois, sous forme de tableau, de cartes ou de tableau Kanban, comme un tableur. **C'est là que vous travaillez.**
- **Une vue** est une façon de regarder une Base. Le nom de la vue est en haut à gauche de la Base. Cliquez dessus pour passer à une autre vue.

### Ce que contient la liste des fichiers

Les dossiers sont numérotés pour apparaître dans l'ordre où vous en avez besoin :

| Dossier | Ce qu'il contient |
|---|---|
| `1-bases` | Les Bases. **C'est là que vous travaillez.** |
| `2-profiles` | Votre note d'identité, et un dossier par Profil (une piste de recherche ; `<profil>` dans les chemins ci-dessous désigne le nom de son dossier) : ce que vous cherchez, comment les offres sont notées, vos fichiers de CV. |
| `3-settings` | Les notes de réglages (voir [[#Utilisateurs avancés - où régler les choses]]). |
| `4-outbox` | Les dossiers d'envoi, prêts à partir. |
| `docs` | Ce guide et la page [[commencez-ici|Commencez ici]], en français et en anglais. |

Trois autres dossiers existent mais sont masqués, car vous n'avez jamais besoin de les parcourir : `5-job-postings` et `6-job-applications` contiennent une note par offre et par candidature (vous les ouvrez depuis les Bases), et `9-system` contient les fichiers propres au système. Pour les voir quand même : *Paramètres* › *Apparence* › *Extraits CSS* › désactivez **hide-system-folders**.

### Se repérer : le fil d'Ariane

Dans ce guide, un chemin comme `1-bases` › `job-postings` › **Triage** signifie :

1. dans la liste des fichiers à gauche, ouvrez le dossier **`1-bases`**,
2. cliquez sur **`job-postings`** (il a une petite icône de tableau),
3. puis choisissez la vue **Triage** en haut à gauche de la page.

Liens rapides : [[1-bases/job-postings.base|1-bases › job-postings]] · [[1-bases/job-applications.base|1-bases › job-applications]]

> [!tip] Épinglez-les
> Faites un clic droit sur `job-postings` ou `job-applications` dans `1-bases` et choisissez **Ajouter aux favoris** (Bookmark). Ils seront alors à un clic dans le panneau des favoris.

> [!tip] Module recommandé : Nested Properties
> Certaines propriétés contiennent une liste dans une liste (par exemple les `drafts` d'une candidature et leurs contrôles qualité). La boîte *Propriétés* d'Obsidian ne sait pas les afficher. Le module communautaire [Nested Properties](https://github.com/mnaoumov/obsidian-nested-properties) les montre sous forme d'arbre dépliable. Il n'est pas nécessaire au quotidien : tout ce que vous réglez vous-même est une propriété simple.

### Comment changer une propriété

- **Dans un tableau :** cliquez sur la cellule et tapez la nouvelle valeur.
- **Sur un tableau Kanban :** faites glisser la carte dans une autre colonne.
- **Dans une note :** ouvrez-la, puis changez la valeur dans la boîte *Propriétés* en haut.

> [!warning] Tapez les valeurs exactement comme dans ce guide, en minuscules, avec le tiret bas quand il y en a un : `apply`, `to_approve`, `bad_fit`. Une faute de frappe est simplement ignorée.

---

## Étape 2 - Triage : quelles offres valent le coup ?

**Allez à :** `1-bases` › `job-postings` › **Triage**

Ce sont les offres sur lesquelles le système hésitait. Celles qui correspondent clairement sautent cette étape, et celles qui ne correspondent clairement pas sont mises de côté toutes seules.

Les offres les plus prometteuses sont en haut. Pour chacune, regardez *Fit*, *Company*, *Where*, *Contract*, *Salary* et *Summary*. Cliquez sur le titre pour lire l'annonce complète, ou sur *Link* pour voir l'original sur le site d'emploi.

Plus à droite, trois colonnes montrent dans quelle mesure votre CV couvre ce que demande l'annonce, exigence par exigence : *Must-haves met* (la part des exigences indispensables de l'annonce couvertes par vos faits de CV, de 0 à 1), *Must-haves missed* (combien d'exigences indispensables claires vos faits de CV ne couvrent pas) et *Nice-to-haves met* (les atouts appréciés couverts). Elles sont vides pour une annonce sans liste d'exigences. *Must-haves met* constitue l'essentiel de la note de l'offre, et une offre avec trois *Must-haves missed* ou plus n'est jamais présélectionnée d'elle-même : elle vous attend ici. Une offre sans exigence indispensable à vérifier (ou avant que vos faits de CV existent) n'a pas de note et vous attend ici aussi.

Puis réglez son **Label** :

| Label | Signifie | Ce qui se passe au prochain passage |
|---|---|---|
| `apply` | Je veux postuler | Une candidature est rédigée pour elle. |
| `maybe` | Pas encore sûr | Elle reste ici. Après 7 jours sans décision, elle est mise de côté comme « périmée » (stale). |
| `no` | Pas pour moi | Elle est mise de côté. Le système en tient compte. |

> [!tip] Trois façons de voir les mêmes offres (à choisir en haut à gauche)
> - **Triage** : le tableau complet, idéal pour décider vite.
> - **Triage cards** : une carte par offre avec le début de l'annonce, idéal pour lire.
> - **Triage board** : une colonne par Label. Faites glisser une carte dans `apply`, `maybe` ou `no`.

**Autres vues dans `1-bases` › `job-postings` :**
- **Shortlisted** : les offres qui ont déjà une candidature, soit parce qu'elles ont eu une bonne note, soit parce que vous avez dit `apply`.
- **Archived** : les offres mises de côté, regroupées par raison. De temps en temps, jetez un œil en haut de chaque groupe. Si vous y voyez une bonne offre, la notation est à ajuster (voir [[#Utilisateurs avancés - où régler les choses]]).
- **Pipeline** : toutes les offres sur un seul tableau Kanban.

---

## Étape 3 - Valider les candidatures

**Allez à :** `1-bases` › `job-applications` › **To approve** (ou **To approve cards**)

La plus ancienne est en haut. Chaque ligne montre l'offre, son adéquation, l'entreprise, le salaire et un lien **Job ad** vers l'annonce d'origine.

1. Cliquez sur le titre de l'offre pour ouvrir la note de candidature. Le brouillon est sous **Draft: initial** (ou **Draft: follow-up** pour une relance).
2. Lisez-le. La plupart des candidatures passent par le **formulaire web** de l'entreprise, donc le brouillon n'est que le texte de la case « message » : pas de « Bonjour », pas de signature, car le formulaire demande votre nom et vos coordonnées à part.
   - Les brouillons destinés à être **envoyés par e-mail** (et les relances) finissent par une signature. Au lieu de votre vrai nom, ils affichent un repère comme `{{FIRST_NAME}}`. **C'est voulu** : vos vraies coordonnées ne sont ajoutées qu'à la toute fin, pour que l'IA qui rédige les brouillons ne les voie jamais. Laissez les repères tels quels.
3. Pour changer quelque chose, **modifiez le texte directement dans la note**. Ce sont vos modifications qui partent. N'écrivez pas votre vrai nom, e-mail ou téléphone dans un brouillon : si vous en avez besoin, utilisez un repère (`{{FIRST_NAME}}`, `{{LAST_NAME}}`, `{{EMAIL}}`, `{{PHONE}}`).
4. Puis décidez :

| Vous voulez… | Réglez ceci |
|---|---|
| La valider | `status` → `approved` |
| La faire réécrire (l'offre convient, le texte non) | `rejection_reason` → `bad_draft` |
| L'abandonner (l'offre ne vous convient finalement pas) | `rejection_reason` → `bad_fit` |

> [!warning] Deux signaux à surveiller
> - **⚠ QA flagged** dans la colonne *QA* : les contrôles qualité automatiques n'étaient toujours pas satisfaits après deux réécritures. Lisez celle-ci avec une attention particulière.
> - **Warning** : vous avez déjà une candidature en cours avec **la même entreprise** pour un poste similaire. Si un cabinet de recrutement vous a déjà proposé, ne le contournez pas.

---

## Étape 4 - L'envoyer vous-même

Quand vous validez une candidature, le système prépare un **dossier d'envoi** (Send pack) dans `4-outbox` : un dossier contenant **`message.md`**, avec où l'envoyer (*Apply at* : le lien vers l'annonce, ou *To* : une adresse e-mail), l'objet s'il y en a un, **quel CV joindre**, puis le message avec vos vraies coordonnées.

Le CV n'est pas copié dans le dossier d'envoi. `message.md` renvoie à votre CV actuel dans `2-profiles/<profil>/cv/` (voir [[#Vos versions de CV]]), pour qu'il n'existe qu'une seule copie de chaque version.

**Allez à :** `1-bases` › `job-applications` › **Approved**. *Message to send* ouvre `message.md`, *CV to attach* indique quelle version du CV il utilise, et *Job ad* ouvre l'annonce.

1. Ouvrez le message.
2. Suivez ses premières lignes :
   - **Apply at** (formulaire web) : ouvrez le lien, remplissez le formulaire, collez le message dans la case prévue et joignez le CV.
   - **To** (e-mail) : envoyez-le par e-mail avec le CV en pièce jointe.
3. **Renommez le CV avant de le déposer.** Vos fichiers de CV sont nommés par langue et par version (`cv--fr--v2--2026-12-02.pdf`), ce qu'un employeur n'a pas à voir. La ligne *Attachment* donne le nom à utiliser, comme `Prenom-Nom-CV.pdf` : enregistrez-en une copie sous ce nom (dans vos Téléchargements, par exemple) et déposez celle-ci.
4. De retour dans Obsidian, réglez le `status` de la candidature → `sent`.

> [!info] Le système n'envoie jamais rien de lui-même. C'est voulu pour l'instant : vous gardez la main sur chaque candidature qui part.

### Obtenir les dossiers d'envoi sans attendre

Normalement, les dossiers d'envoi sont préparés au passage du lendemain matin. Pour les obtenir tout de suite après une validation, la personne qui a installé le système (ou vous, si le terminal ne vous fait pas peur) lance une commande. Elle se trouve dans [[#Commandes utiles]] sous *Préparer les dossiers d'envoi maintenant*. Elle ne traite que vos validations, vos refus et vos `sent`, et ne coûte rien. Le bouton **Prepare Send packs now** du tableau de bord web fait la même chose.

> [!note] « Mode test » (dry run)
> Au début, le système tourne en mode test : le passage du matin fait tout, sauf préparer les dossiers d'envoi. Si vous validez quelque chose et qu'aucun dossier d'envoi n'apparaît le lendemain, le mode test est sans doute encore activé. *Préparer les dossiers d'envoi maintenant* fonctionne même en mode test.

---

## Étape 5 - Après l'envoi

- `1-bases` › `job-applications` › **Sent** et **Followed up** affichent *Days since sent* (jours depuis l'envoi).
- **Si une réponse arrive** dans votre boîte mail, le système la repère et déplace la candidature dans **Replied**.
- **Si personne ne répond** dans les 5 jours ouvrés, le système rédige **une** relance polie et la remet dans **To approve**. Validez-la et envoyez-la comme la première. Il n'en rédige jamais une deuxième.
- **Quand vous êtes en discussion**, réglez `status` → `in_discussion`. Ces candidatures apparaissent sous forme de cartes dans **In discussion**.
- **Quand c'est terminé**, réglez `status` → `closed` et `outcome` sur l'une de ces valeurs :
  - `offer` : vous avez reçu une offre 🎉
  - `rejected` : ils ont dit non
  - `no_reply` : ils n'ont jamais répondu
  - `withdrawn` : vous vous êtes retiré

  Quand une candidature est close, les coordonnées du recruteur en sont effacées (RGPD).

`1-bases` › `job-applications` › **Board** montre tout d'un coup, une colonne par étape. Faire glisser une carte dans une autre colonne change son statut.

---

## Le tableau de bord web

Le tableau de bord web est une page de votre navigateur qui permet de faire la routine quotidienne avec des boutons, et de suivre l'avancée de la recherche. Ouvrez-le à l'adresse **http://localhost:8080**.

Il fonctionne à côté d'Obsidian, pas à sa place. Vos notes restent la seule référence : un bouton modifie une note de la même façon que vous le feriez dans les Bases. La routine peut donc se faire dans l'un ou l'autre, et les deux montrent toujours la même chose.

Il ne tourne que sur votre ordinateur. Personne d'autre ne peut l'ouvrir, et il n'affiche jamais votre note d'identité, vos CV ni vos dossiers d'envoi : il les nomme et donne un lien **Open in Obsidian**.

### Le démarrer

L'installation le met en place comme un service qui démarre à l'ouverture de votre session et redémarre s'il s'arrête (voir [[#Première installation]], étape 11). Si http://localhost:8080 ne s'ouvre pas, relancez `9-system/pipeline/.venv/bin/jobpipe-ui install`, ou démarrez-le à la main avec `9-system/pipeline/.venv/bin/jobpipe-ui` (il s'arrête quand vous fermez ce terminal).

### Dans Obsidian

Vous pouvez ouvrir le tableau de bord dans un onglet d'Obsidian avec le module communautaire **Custom Frames** :

1. *Paramètres* › *Modules complémentaires* › *Parcourir* : cherchez **Custom Frames**, installez-le et activez-le.
2. *Paramètres* › *Custom Frames* : ajoutez un cadre. Nommez-le `Job dashboard`, réglez son URL sur `http://localhost:8080` et activez son icône dans le ruban.
3. Cliquez sur la nouvelle icône à gauche (ou lancez *Custom Frames: Open Job dashboard* depuis la palette de commandes).

### Ce que fait chaque écran

La liste à gauche compte un écran par tâche. En haut, le filtre **Profile** affiche tout (*All*) ou un seul Profil. La ligne d'état indique **Dry run** quand le mode test est activé, et **Kill switch ON** en rouge quand l'arrêt d'urgence est enclenché.

| Écran | Ce que vous y faites |
|---|---|
| **Dashboard** | Voir ce qui vous attend aujourd'hui, avec un bouton vers chaque écran. Les bonnes candidatures envoyées par rapport à votre objectif, les offres trouvées par jour et par Source, où sont allées les offres, l'entonnoir des offres trouvées aux candidatures envoyées, le coût de chaque passage, et le dernier passage. |
| **Runs** | Démarrer ou arrêter le passage quotidien, ou n'importe laquelle de ses étapes à part, dans l'ordre où le passage les fait : avant la collecte (*Prepare Send packs now*, *Check replies*, *Apply the Triage labels*), la collecte (une collecte par Source, puis *Fetch full text*), après la collecte (*Merge duplicates*, *Score Postings*), *Prepare Drafts now* et *Send digest*. Le passage quotidien et chaque collecte ont une liste **Days** : combien de jours en arrière chercher des offres. Laissez-la sur *Auto* pour garder la fenêtre propre à chaque collecte (14 jours la première fois, puis les jours écoulés depuis la dernière collecte). Suivre le journal d'une tâche pendant qu'elle tourne. L'**arrêt d'urgence** (Kill switch) et sa levée, et l'interrupteur **Dry run**. La dernière collecte de chaque Source, et les 7 derniers passages (cliquez sur l'un d'eux pour son résumé). |
| **Triage** | Étape 2. **Apply**, **Maybe** ou **No** sur chaque offre, la meilleure d'abord. Cliquez sur une ligne pour lire l'annonce, les réponses de Jev et les exigences indispensables que vous remplissez. Changer le Profil sous lequel une offre apparaît. |
| **Approvals** | Étape 3. Lire chaque brouillon et son contrôle qualité, puis **Approve**, **Reject: bad draft** ou **Reject: bad fit**. **Edit in Obsidian** ouvre la note pour modifier le texte. **Prepare Send packs now** prépare les dossiers d'envoi tout de suite. |
| **Applications** | Étapes 4 et 5. L'historique de chaque candidature. **Mark sent**, **In discussion**, et **Close** avec son issue. |
| **Sources** | Pour chaque Source, les offres trouvées et la dernière collecte, et un interrupteur pour l'activer ou la désactiver. Les plateformes que vos Profils voudraient et qui n'ont pas encore de lecteur. |
| **Profiles** | Pour chaque Profil, ses postes, sa ville, ses recherches, ses versions de CV et ses seuils, et un interrupteur pour le mettre en pause. Des liens vers ses notes. **+ New Profile** ajoute une piste de recherche : donnez-lui un nom et déposez vos CV et vos documents sur votre parcours (et, si vous l'avez, le CV en PDF à envoyer). Le Profil attend ensuite d'être configuré, jusqu'à ce que vous demandiez à votre IA de le faire (voir [[#Première installation]], étape 4). **Remove** supprime un Profil et ses fichiers, après que vous avez tapé son nom ; il refuse tant qu'une de ses candidatures est en cours de rédaction, attend votre validation ou est validée. |
| **Settings** | Le mode test, l'heure du passage programmé (puis **Reinstall the schedule**), le modèle utilisé par chaque programme d'IA, les chiffres de notation de chaque Profil, et Jev activé ou non. Chaque changement indique dans quelle note il a été enregistré. |

Comme un changement dans les Bases, un Label ou une validation prend effet au prochain passage, ou tout de suite pour les candidatures avec *Prepare Send packs now*.

## Demander à votre IA

Vous pouvez aussi piloter le système en parlant à votre IA. Lancez-la dans le dossier du coffre (`claude`, `codex` ou `gemini`) et demandez avec vos mots. Elle utilise la compétence **pilot** et lance les mêmes commandes que les boutons du tableau de bord web : ici aussi, vos notes restent la seule référence.

Ce que vous pouvez demander :

- *« Qu'est-ce qui m'attend ? »* ou *« Où en est la recherche ? »* : ce qu'il y a au Triage et dans To approve, ce qui est validé mais pas envoyé, et comment s'est passé le dernier passage.
- *« Fais le Triage avec moi. »* : elle propose `apply`, `maybe` ou `no` pour chaque offre, avec sa raison, et pose les Labels que vous acceptez.
- *« Valide la candidature pour … »*, *« Fais-la réécrire »*, *« Je l'ai envoyée »*, *« Clôture-la, c'est non »* : elle enregistre votre décision (étapes 3 à 5).
- *« Prépare les dossiers d'envoi maintenant »*, *« Récupère HelloWork »*, *« Lance tout »* : elle lance le passage, ou n'importe laquelle de ses étapes.
- *« Désactive le mode test »*, *« Passe le passage à 8 h 00 »*, *« Mets le Profil `<profil>` en pause »* : elle change le réglage.
- *« Pourquoi le passage n'a pas marché ? »* : elle lit les résumés des passages et les journaux, puis vous dit ce qui n'a pas marché et quoi faire.

> [!info] Ce qu'elle ne fait pas
> Elle ne décide jamais à votre place : elle ne pose un Label ou ne valide une candidature que si vous l'avez dit. Elle n'envoie jamais rien, et ne peut pas ouvrir votre note d'identité, vos CV ni vos dossiers d'envoi. Avant une étape payante (la notation avec Jev, la rédaction des brouillons), elle vous prévient, sauf si c'est vous qui l'avez demandée. Elle ne lève l'arrêt d'urgence que si vous le demandez.

---

## Les mots que vous verrez

| Mot | Signifie |
|---|---|
| **Posting** (offre) | Une annonce d'emploi. Si la même offre a été vue sur plusieurs sites, c'est toujours une seule offre. |
| **Application** (candidature) | Votre candidature à une offre. Une par offre, jamais deux. |
| **Draft** (brouillon) | Le texte d'une candidature, avant que vous le validiez. |
| **Label** | Votre oui / peut-être / non sur une offre (`apply` / `maybe` / `no`). |
| **Triage** | Le tri des offres sur lesquelles le système hésitait. |
| **Shortlisted** (présélectionnée) | Une offre qui a une candidature. |
| **Archived** (archivée) | Une offre mise de côté, toujours avec une raison. Rien n'est supprimé. |
| **Fit** (adéquation) | À quel point l'offre correspond à ce que vous cherchez, en pourcentage. |
| **Jev** | L'outil qui répond à de petites questions oui/non sur chaque offre pour calculer l'adéquation. |
| **Poster type** (type d'annonceur) | Qui a publié l'annonce : l'employeur lui-même (`direct`), un cabinet de recrutement (`cabinet`), une agence d'intérim (`interim`), une ESN (`esn`) ou un organisme de formation. |
| **Send pack** (dossier d'envoi) | La candidature finie, avec vos vraies coordonnées et votre CV, prête à envoyer. |
| **Digest** (récapitulatif) | L'e-mail récapitulatif quotidien. Il ne fait que vous informer. Toutes les décisions se prennent dans Obsidian. |
| **Run** (passage) | Un tour complet du système : trouver, trier, rédiger, préparer. Normalement une fois chaque matin. |
| **Profile** (Profil) | Une piste de recherche d'emploi : ce qu'on cherche, où, comment noter les offres, et les faits de CV utilisables. |

---

## Votre vie privée

- Vos vrais nom, e-mail, téléphone et adresse se trouvent dans **une seule** note (`2-profiles/identity.md`). Seul le code du système la lit, jamais l'IA.
- Votre CV et tout document sur votre parcours sont transformés en une version anonyme par le code du système (`2-profiles/background.md`), et c'est la seule version que voit l'IA. Le même code peut remplir votre note d'identité à partir de votre CV, sans la montrer à l'IA.
- Les fichiers que vous déposez avec **+ New Profile** restent dans un dossier privé (`2-profiles/.uploads/`) qu'aucune IA ne lit.
- Vos vraies coordonnées ne sont remises que dans le dossier d'envoi, juste avant que vous l'envoyiez.
- Ce qui quitte votre ordinateur : les annonces, le CV anonyme et les brouillons (avec des repères, pas vos coordonnées). Ils partent vers l'IA qui rédige les brouillons et vers Jev pour la notation. Jev reçoit vos faits de CV anonymes pour juger si vous remplissez chaque exigence d'une annonce, sans aucun fait sur votre âge ou votre santé. Si un fait de CV contient encore une valeur de votre note d'identité, la notation s'arrête sur une erreur et rien n'est envoyé. Votre note d'identité, votre vrai CV et vos dossiers d'envoi ne partent jamais.

---

## Quand quelque chose semble anormal

| Vous remarquez… | Que faire |
|---|---|
| Pas d'e-mail récapitulatif ce matin | Le passage n'a sans doute pas eu lieu. Demandez à votre IA *« Pourquoi le passage n'a pas marché ? »* (voir [[#Demander à votre IA]]), regardez `9-system/logs/runs/`, ou demandez à la personne qui a installé le système. |
| Le Triage est vide | C'est peut-être simplement une journée calme. Si cela dure plusieurs jours, signalez-le. |
| Une candidature affiche **⚠ QA flagged** | Lisez-la attentivement, corrigez le texte, ou refusez-la avec `bad_draft`. |
| Une candidature affiche un **Warning** | Vérifiez que vous n'avez pas déjà postulé dans cette entreprise par un cabinet. |
| Vous avez validé quelque chose mais aucun dossier d'envoi n'est apparu | Le mode test est peut-être encore activé (voir [[#Obtenir les dossiers d'envoi sans attendre]]). Il manque peut-être un fichier de CV nommé par version (voir [[#Vos versions de CV]]). Ou le brouillon contient un repère que votre note d'identité ne peut pas remplir. |
| Vous voulez que tout s'arrête immédiatement | Utilisez l'**arrêt d'urgence** (voir [[#Commandes utiles]]). Il arrête le passage tout de suite, et plus rien ne se passe tant qu'il n'est pas levé. |

---

## Première installation

> [!info] À faire une fois, par la personne qui installe le système
> Cette partie utilise le terminal. Les chemins sont donnés pour Linux et macOS. Sous Windows, remplacez `9-system/pipeline/.venv/bin/` par `9-system\pipeline\.venv\Scripts\`. Lancez chaque commande depuis le dossier du coffre. La façon la plus simple d'installer le tout est la commande d'une ligne du `README.md`, à la racine du coffre.

### **Ce qu'il vous faut d'abord**
- [ ] [Obsidian](https://obsidian.md) installé.
- [ ] Python et [uv](https://docs.astral.sh/uv/) installés.
- [ ] Un programme d'agent IA pris en charge (un Harness), installé et connecté : [Claude Code](https://claude.com/claude-code) (la commande `claude`), [Codex](https://developers.openai.com/codex) (la commande `codex`) ou [Gemini CLI](https://geminicli.com) (la commande `gemini`). Sa commande doit fonctionner dans le terminal : c'est l'IA qui tourne chaque matin. Voir [[#Choisir l'IA]].
- [ ] Une adresse Gmail pour le système, avec un **mot de passe d'application** (Compte Google › Sécurité › Mots de passe des applications). Elle envoie le récapitulatif et lit les réponses (et les e-mails d'alerte, si vous les activez).
- [ ] Un compte [TypeSafe](https://typesafe.ai/) et sa clé d'API, pour Jev. Sans lui, le système fonctionne quand même, mais toutes les offres passent par le Triage.

### **Choisir l'IA**

Le système fonctionne avec Claude Code, Codex ou Gemini CLI. S'il n'y en a qu'un d'installé, il utilise celui-là. S'il y en a plusieurs, indiquez `agent: claude`, `agent: codex` ou `agent: gemini` dans `3-settings/run.md` ; tant que ce n'est pas fait, le passage et `jobpipe-schedule install` s'arrêtent et vous le demandent.

Chacun est tenu à l'écart de vos fichiers privés (`2-profiles/identity.md`, les sources et PDF de vos CV, les fichiers déposés pour un nouveau Profil, les dossiers d'envoi, `.env`) par son propre fichier de règles dans le coffre : `.claude/settings.json` pour Claude Code, `.codex/config.toml` pour Codex, `.geminiignore` pour Gemini CLI (et, pendant le passage du matin, un fichier de règles par agent dans `.gemini/run-policies/`). La première fois que vous lancez `codex` ou `gemini` dans le coffre, il demande s'il peut faire confiance au dossier : répondez oui, sinon les réglages du coffre ne sont pas chargés. Le passage du matin fait lui-même confiance au coffre.

Pour installer Gemini CLI : `npm install -g @google/gemini-cli` (il faut [Node.js](https://nodejs.org) 20 ou plus récent), puis lancez `gemini` une fois dans un terminal et choisissez *Sign in with Google*. Si vous utilisez plutôt une clé d'API, mettez `GEMINI_API_KEY` dans les réglages de votre propre shell, pas dans le `.env` du coffre : Gemini CLI a pour consigne de ne pas lire ce fichier.

Le passage refuse une IA qui ne sait pas se tenir à l'écart de ces fichiers. `agent_privacy: unenforced` dans `3-settings/run.md` la fait démarrer quand même, et chaque récapitulatif signale alors que vos fichiers privés ne sont pas protégés. Ne l'ajoutez pas, sauf si vous acceptez ce risque.

### **Étapes**

1. **Ouvrez le coffre.** Dans Obsidian : *Ouvrir un dossier comme coffre* → choisissez `get-hired-obsidian-vault`.

2. **Installez les programmes.** Dans un terminal, dans le dossier `9-system/pipeline` du coffre : `uv sync --locked`
   - **Sous Windows, si vous utilisez Claude Code :** les compétences (skills) se trouvent dans `.agents/skills/`, et `.claude/skills/` n'y renvoie que par des liens que Windows récupère en général comme de petits fichiers texte. Copiez une fois les compétences par-dessus, dans PowerShell depuis le dossier du coffre : `Get-ChildItem .agents\skills -Directory | ForEach-Object { Remove-Item ".claude\skills\$($_.Name)" -Recurse -Force; Copy-Item $_.FullName ".claude\skills\$($_.Name)" -Recurse }`. Relancez-la après chaque mise à jour du système, sinon une compétence modifiée n'atteindra pas Claude Code. Codex et Gemini CLI lisent eux-mêmes `.agents/skills/` et n'ont besoin de rien de tout cela.

3. **Ajoutez les clés.** Copiez `.env.example` en `.env` et remplissez `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` et `JEV_API_KEY`. Le fichier `.env` n'est jamais montré à l'IA.

4. **Créez vos Profils avec l'IA.** Chaque piste de recherche d'emploi est un Profil, un dossier dans `2-profiles` (une personne en reconversion en a souvent deux : le métier qu'elle connaît et le nouveau domaine). Dans un terminal, dans le dossier du coffre, lancez votre IA (`claude`, `codex` ou `gemini`) et demandez : *« Configure mes profils avec la compétence profile-setup »*. Préparez ce que vous avez : votre CV (PDF, Word ou texte, en français et/ou en anglais), un document où vous racontez votre parcours et ce que vous voulez ensuite, même en vrac, ou rien du tout : elle vous pose alors des questions.
	Elle :
	- lit vos fichiers via un programme qui retire d'abord votre nom et vos coordonnées, pour que l'IA ne les voie jamais. Si vous n'avez pas encore rempli `2-profiles/identity.md`, ce programme le remplit à partir de votre CV ;
	- propose des pistes de recherche et les valide avec vous (ville, distance, télétravail, salaire, contrats, limites) ;
	- étudie chaque piste : les intitulés de poste qu'emploient les employeurs, les sites d'emploi et les mots-clés qui les trouvent, les fourchettes de salaire, et ce qui manque à votre CV ;
	- rédige un Profil par piste (en **pause**) : quoi chercher sur chaque site d'emploi, votre objectif de salaire, vos faits de CV (les seules choses qu'un brouillon peut affirmer sur vous, lacunes honnêtes comprises) et ses recherches dans `notes.md` ;
	- propose de rédiger un CV ciblé pour chaque piste.

	Vous pouvez aussi commencer depuis le tableau de bord web : *Profiles* › **+ New Profile** reçoit vos documents et votre CV en PDF, puis demandez à votre IA *« Configure le Profil <nom> »*.

5. **Terminez chaque Profil vous-même** (vous seul pouvez voir ces fichiers) :
   - ouvrez `2-profiles/identity.md` et vérifiez chaque valeur : vos vrais nom, e-mail, téléphone, adresse, liens. Tous les Profils la partagent, et seul le code du système la lit.
   - placez le CV que vous enverrez dans le dossier `cv/` du Profil, nommé `cv--<langue>--v1--<date du jour>.pdf`, par exemple `2-profiles/<profil>/cv/cv--fr--v1--2026-12-02.pdf`. Chaque dossier d'envoi y renvoie. **Sans lui, aucun dossier d'envoi ne peut être préparé.** Voir [[#Vos versions de CV]]. (Un CV en PDF déposé avec **+ New Profile** y est placé automatiquement.)
   - lisez les fichiers `search.md`, `scoring.md` et `cv/cv_facts--<langue>.md` du Profil, puis réglez `enabled: true` dans son `search.md`.

6. **Activez les sites d'emploi** dans `3-settings/sources.md` (commun à tous les Profils). Welcome to the Jungle et l'APEC sont lus avec un navigateur sans interface, une installation supplémentaire à faire une fois : dans `9-system/pipeline`, lancez `uv sync --locked --extra browser` (et gardez `--extra browser` chaque fois que vous relancez `uv sync`), puis `uv run python -m camoufox fetch`. Les e-mails d'alerte sont désactivés pour l'instant.
   - **Quand vous créez une alerte emploi** sur une plateforme (APEC, Indeed, LinkedIn, Welcome to the Jungle, HelloWork), choisissez l'option de distance la plus proche de votre `radius_km` : pour 30 km, choisissez 30 km ; pour 25 km quand la plateforme propose 20 ou 30, choisissez 30. Le système ne vérifie jamais la distance lui-même : le réglage de distance de la plateforme est la seule chose qui garde les offres près de votre ville, donc aucune offre n'est mise de côté pour sa localisation.

7. **Plus tard, pour ajouter une piste ou après avoir changé votre CV,** redemandez à votre IA avec la même compétence. Ou commencez depuis le tableau de bord web : *Profiles* › **+ New Profile** reçoit vos documents et votre CV en PDF, puis demandez à votre IA *« Configure le Profil <nom> »* : vos documents sont déjà lus, et le CV en PDF rejoint le dossier `cv/` du Profil dès qu'il est rédigé. Pour créer ou modifier un Profil à la main, copiez les notes de `9-system/profile-template` dans `2-profiles/<nom>/` (chacune explique ses valeurs : `search.md` pour quoi chercher sur chaque site, `scoring.md` pour l'objectif de salaire, `jev-questions.md` pour vos propres questions à Jev), et transformez un CV texte en faits de CV avec `9-system/pipeline/.venv/bin/jobpipe-anonymise-cv --profile <nom> --language fr` (le CV texte dans `2-profiles/<nom>/cv/source/cv--fr.md`). Un taux journalier de freelance (TJM) est comparé à l'objectif de salaire sous forme de net mensuel estimé : × 16 jours facturés, − 28 % de charges de micro-entreprise.

8. **Essayez un passage à la main :** `9-system/pipeline/.venv/bin/jobpipe-run`. Il prend quelques minutes et affiche sa progression. Regardez ensuite `1-bases` › `job-postings` › **Triage**.

9. **Lancez le passage programmé du matin :** `9-system/pipeline/.venv/bin/jobpipe-schedule install`. L'heure est `schedule.time` dans `3-settings/run.md` (07:30 par défaut). Sous Linux, lancez aussi `loginctl enable-linger` une fois, pour que les passages aient lieu même quand votre session est fermée.

10. **Laissez le mode test activé quelques jours** (`dry_run: true` dans `3-settings/run.md`, ou l'interrupteur **Dry run** des écrans Runs ou Settings du tableau de bord web). Quand les offres et les brouillons vous semblent justes, passez-le à `false`.

11. **Lancez le tableau de bord web :** `9-system/pipeline/.venv/bin/jobpipe-ui install`. Il démarre tout de suite et à chaque ouverture de session, et redémarre s'il s'arrête. Ouvrez http://localhost:8080 (voir [[#Le tableau de bord web]], aussi pour l'afficher dans Obsidian). `show` affiche ce qu'il installerait, `remove` le retire, et `--port 8090` le sert sur un autre port.

> [!tip] Facultatif : votre style d'écriture
> Créez `2-profiles/voice-settings.md` avec l'une de ces propriétés pour changer le ton des brouillons : `warmth` (chaleur), `formality` (formalité), `creativity` (créativité), `directness` (franchise), `energy` (énergie) (chacune de 1 à 5), `length` (`xshort`, `short`, `medium`), `signoff_fr`, `signoff_en`. Les valeurs par défaut et l'effet de chaque réglage sont dans `.agents/skills/application-voice/references/voice-profile.md`.

---

## Vos versions de CV

Vos fichiers de CV se trouvent dans le dossier `cv/` de votre Profil (`2-profiles/<profil>/cv/`), un fichier par langue et par version :

```
cv--fr--v1--2026-12-01.pdf
cv--fr--v2--2026-12-02.pdf   ← le numéro le plus élevé est celui utilisé pour les offres en français
cv--en--v1--2026-12-02.pdf   ← et celui-ci pour les offres en anglais
```

- Une annonce en anglais reçoit votre CV et vos faits de CV en anglais ; une annonce en français, ceux en français. S'il n'y a pas de CV dans la langue de l'annonce, votre autre langue est utilisée et la candidature affiche une note *CV fallback*, pour que vous décidiez.
- **Pour mettre votre CV à jour**, ajoutez un nouveau fichier avec le numéro suivant et la date du jour. Gardez les anciens : chaque candidature garde la version avec laquelle elle a été envoyée (la colonne *CV to attach*).
- Les nouveaux dossiers d'envoi utilisent la nouvelle version tout de suite. Les dossiers d'envoi pas encore envoyés sont mis à jour au prochain passage.
- Un fichier qui n'est pas nommé ainsi (comme `cv.pdf` ou `cv--v2--2026-12-02.pdf`) est ignoré ; le passage le signale sous `cv_errors` avec le nom qu'il devrait avoir.
- Si vous avez aussi changé le texte de votre CV, mettez à jour `2-profiles/<profil>/cv/source/cv--fr.md` (ou `cv--en.md`) et lancez *Refaire le CV anonyme* (voir [[#Commandes utiles]]), pour que les brouillons en tiennent compte.

---

## Utilisateurs avancés - où régler les choses

> [!info] Les fichiers du système sont dans `9-system`, masqué dans la liste des fichiers. Pour le voir, désactivez l'extrait CSS **hide-system-folders** (*Paramètres* › *Apparence* › *Extraits CSS*).

Tout ce que vous voudriez changer est une note ou un fichier texte du coffre. Chaque note de réglages explique ses propres valeurs en langage clair sous ses propriétés. Changez une chose à la fois, puis observez quelques jours.

### Notes de réglages

| Fichier | Ce que vous pouvez régler |
|---|---|
| `2-profiles/<profil>/search.md` | `enabled` (mettre le Profil en pause : ses recherches ne sont pas envoyées), les postes visés et les mots-clés, la ville, `radius_km`, `remote`, `max_years_required` pour le contrôle « trop senior », et `queries` : ce que le Profil cherche sur chaque Source (France Travail : `domaines`, `commune` ; HelloWork : `metiers`, `ville` ; Meteojob : `what`, `where` ; Free-Work : `keywords`, `where`, `contracts` facultatif ; Welcome to the Jungle : `metiers`, `ville` ; APEC : `what`, `departement`). Une recherche listée par deux Profils n'est envoyée qu'une fois, et ses offres sont jugées par les deux. |
| `2-profiles/<profil>/scoring.md` | `weights.must_cov` : le poids, dans la note, de la part des exigences indispensables que remplissent vos faits de CV, à côté de `salary.weight`. `thresholds.shortlist` : le seuil pour rédiger une candidature automatiquement. `thresholds.archive` : le seuil sous lequel une offre est mise de côté. `gate_thresholds` : à quel point Jev doit être sûr qu'une règle stricte échoue avant de mettre une offre de côté (`fail`), et qu'elle passe avant de la laisser passer (`pass`) ; entre les deux, l'offre va au Triage. `esn_penalty`. `poster_type_min_probability` : à quel point Jev doit être sûr avant que sa supposition sur le type d'annonceur soit gardée (sinon elle reste `unknown`). `salary` : objectif et poids. |
| `3-settings/jev.md` | Commun à tous les Profils. `jev.enabled: false` envoie tout au Triage. `jev.model` : la version de Jev épinglée. `same_job_min_probability` : à quel point Jev doit être sûr que deux offres ressemblantes sont la même avant de les fusionner (et qu'elles diffèrent avant de les garder séparées ; entre les deux, elles vous sont montrées). |
| `3-settings/sources.md` | Chaque source activée ou non, commun à tous les Profils. France Travail : `max_offers` (offres retenues lues par passage, toutes recherches confondues) et `card_keep_line` (la probabilité P(oui) de Jev qui garde une carte de recherche, 0,3) ; pour chaque site d'emploi, `max_offers` et `max_pages`. Les libellés Gmail et la profondeur de recherche des alertes et des réponses. |
| `3-settings/run.md` | `dry_run` (mode test) et `schedule.time` (réinstallez le passage programmé après avoir changé l'heure). |
| `3-settings/ui.md` | `goal_sent` : combien de bonnes candidatures vous visez (l'anneau du Dashboard). |
| `2-profiles/voice-settings.md` | Les réglages du style (voir l'installation). |

**Règles empiriques pour la notation**
- **Trop d'offres au Triage ?** Baissez un peu `thresholds.shortlist`, ou baissez `gate_thresholds.pass` si beaucoup d'offres attendent sur une règle stricte incertaine.
- **De bonnes offres dans *Archived* › `low_score` ?** Baissez `thresholds.archive`.
- **De bonnes offres dans *Archived* › `too_senior` ?** Le système lit les années d'expérience demandées par une annonce et les compare à `max_years_required` dans `2-profiles/<profil>/search.md` : augmentez-le. Une annonce qui n'indique aucune durée n'est jamais archivée pour ça.

### Comment les brouillons sont rédigés

Tout se trouve dans `.agents/skills/application-voice/` :

| Fichier | Ce qu'il contrôle |
|---|---|
| `banned-phrases.yaml` | Les formules qui font échouer le contrôle qualité (`block`) ou ne donnent qu'un avertissement (`warn`), en français et en anglais. C'est la seule liste : l'IA et le contrôle la lisent tous les deux. |
| `references/voice-profile.md` | Le style lui-même, les valeurs par défaut des réglages, et les habitudes en français et en anglais. Ajoutez de vrais exemples de votre écriture en bas : ils priment sur tout le reste. |
| `references/formats.md` | La forme de chaque type de brouillon : texte de formulaire web, e-mail direct, réponse à un cabinet, note LinkedIn, relance. |
| `references/anti-slop.md` | Ce qui fait sonner un texte comme écrit par une machine, et comment l'éviter. |

### Ce que fait le passage du matin

L'IA ne démarre que quand un passage a besoin de jugement, avec l'une de deux consignes : `9-system/prompts/alerts_run.md` quand sont arrivés des e-mails d'alerte qu'aucun lecteur n'a compris, et `9-system/prompts/drafts_run.md` quand des candidatures attendent un brouillon. Tout le reste d'un passage (validations, réponses, application des Labels du Triage, collectes, doublons, notation, récapitulatif) est fait par le programme du passage, sans l'IA. Modifiez-les avec précaution, et surveillez ensuite un passage en mode test.

### Les Bases

Vous pouvez ajouter des colonnes, des filtres et des vues dans Obsidian comme vous voulez (les menus ⚙ et de vue en haut d'une Base). Le rôle de chaque vue est noté dans `1-bases/README.md`.

### Où regarder pour savoir ce qui s'est passé

| Endroit | Ce qu'on y trouve |
|---|---|
| `9-system/digests/` | Le récapitulatif de chaque jour, y compris quand le mode test ne l'a pas envoyé par e-mail. |
| `9-system/logs/runs/` | Un résumé par passage : comptes par étape, problèmes, coût. |
| `9-system/logs/trace-<date>.jsonl` | Une ligne par étape de chaque passage, pour creuser en détail. |
| Les propriétés d'une candidature | `drafts` → `qa` : chaque contrôle qualité et pourquoi un brouillon a été réécrit. `rejections` : vos refus passés. |
| Les propriétés d'une offre | `gates` : les réponses de Jev aux règles strictes. `score_answers` : les termes qui composent la note (`must_cov`, `salary`). `confidence` : à quel point Jev était sûr de sa réponse la moins sûre sur les règles strictes et le type d'annonceur (0 est un pile ou face, 1 est une certitude) ; affiché seulement, il ne décide jamais où va une offre. `must_cov`, `hard_miss`, `nice_cov` : dans quelle mesure vos faits de CV couvrent les exigences de l'annonce. `events` : quand elle a été vue, notée, étiquetée. |

### Commandes utiles

À lancer depuis le dossier du coffre. Sous Windows, utilisez `9-system\pipeline\.venv\Scripts\` au lieu de `9-system/pipeline/.venv/bin/`.

| Quoi | Commande |
|---|---|
| **Préparer les dossiers d'envoi maintenant** (enregistre aussi les refus et les `sent`) | `9-system/pipeline/.venv/bin/jobpipe-process-approvals` |
| Lancer tout le système maintenant | `9-system/pipeline/.venv/bin/jobpipe-run` |
| Le lancer en mode test, quoi que dise `3-settings/run.md` | `9-system/pipeline/.venv/bin/jobpipe-run --dry-run` |
| Le lancer en cherchant les offres sur un nombre de jours donné (de 1 à 90) | `9-system/pipeline/.venv/bin/jobpipe-run --days 7` (chaque collecte accepte aussi `--days`, comme `jobpipe-fetch-hellowork --days 3`) |
| **Arrêt d'urgence** : tout arrêter immédiatement | `9-system/pipeline/.venv/bin/jobpipe-run --kill` |
| Lever l'arrêt d'urgence | `9-system/pipeline/.venv/bin/jobpipe-run --release` |
| Installer / afficher / retirer le passage programmé du matin | `9-system/pipeline/.venv/bin/jobpipe-schedule install` (ou `show`, `remove`) |
| Installer / afficher / retirer le service du tableau de bord web (http://localhost:8080) | `9-system/pipeline/.venv/bin/jobpipe-ui install` (ou `show`, `remove` ; `--port 8090` pour un autre port) |
| Démarrer le tableau de bord web à la main, jusqu'à la fermeture du terminal | `9-system/pipeline/.venv/bin/jobpipe-ui` |
| Demander un nouveau Profil avec vos documents, ou en supprimer un | `9-system/pipeline/.venv/bin/jobpipe-profiles add <nom> --file <votre CV> --cv fr=<CV en PDF à envoyer>` · `9-system/pipeline/.venv/bin/jobpipe-profiles remove <nom>` |
| Refaire le CV anonyme après avoir modifié `cv--fr.md` | `9-system/pipeline/.venv/bin/jobpipe-anonymise-cv --profile <profil> --language fr` |
| Chercher une entreprise dans le registre | `9-system/pipeline/.venv/bin/jobpipe-enrich-company --posting-id p-…` |
| Régler le Label d'une offre (étape 2), comme dans Obsidian | `9-system/pipeline/.venv/bin/jobpipe-decide label --posting-id p-… apply` (ou `maybe`, `no`, `clear`) |
| Afficher une offre au Triage sous un autre Profil qui l'a trouvée | `9-system/pipeline/.venv/bin/jobpipe-decide profile --posting-id p-… <profil>` |
| Valider, refuser ou faire avancer une candidature (étapes 3 à 5) | `9-system/pipeline/.venv/bin/jobpipe-decide application --posting-id p-… approve` (ou `reject-bad-draft`, `reject-bad-fit`, `sent`, `in-discussion`, `close --outcome offer`/`rejected`/`no_reply`/`withdrawn`) |
| Changer un réglage, comme le font les interrupteurs du tableau de bord web (mode test, heure du passage programmé, modèle d'un agent, source activée ou non, chiffre de notation) | `9-system/pipeline/.venv/bin/jobpipe-settings set 3-settings/run.md dry_run true` (aussi `schedule.time 07:30` ; `models.claude sonnet` ; `3-settings/sources.md sources.hellowork.enabled true` ; `2-profiles/<profil>/scoring.md thresholds.archive 0.4`). Il vérifie la valeur comme le ferait le passage et ne change que cette ligne de la note. |

`jobpipe-decide` ne fait que régler la propriété, comme la taper dans Obsidian. Il refuse une étape que le guide n'autorise pas depuis l'état actuel de l'offre ou de la candidature. Le prochain passage en tient compte (ou *Préparer les dossiers d'envoi maintenant*, pour les candidatures).

Chaque commande affiche un court résultat. `"ok": true` veut dire que ça a marché. Sinon, le résultat contient un `hint` qui explique quoi corriger.

Pour arrêter ou redémarrer le tableau de bord web, désinstaller le système, ou vider le coffre et recommencer, voir l'[[aide-memoire|Aide-mémoire]].
