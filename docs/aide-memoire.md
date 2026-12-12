---
title: Aide-mémoire - tableau de bord web, désinstallation, purge
tags:
  - guide
aliases:
  - Aide-mémoire
---

# Aide-mémoire : tableau de bord web, désinstallation, purge

> [!info] English version: [[cheatsheet|Cheatsheet]]

Lancez chaque commande depuis le dossier du coffre. Sous Windows, utilisez `9-system\pipeline\.venv\Scripts\` au lieu de `9-system/pipeline/.venv/bin/`. Plus bas, `bin/` est l'abréviation de `9-system/pipeline/.venv/bin/`.

Chaque commande `jobpipe-*` affiche un court résultat. `"ok": true` veut dire que ça a marché ; sinon, lisez son `hint`.

---

## Tableau de bord web (http://localhost:8080)

### La méthode simple (tous systèmes)

| Quoi | Commande |
|---|---|
| Installer le service et le démarrer tout de suite (il démarre ensuite à chaque ouverture de session et redémarre s'il s'arrête) | `bin/jobpipe-ui install` |
| Pareil, sur un autre port | `bin/jobpipe-ui install --port 8090` |
| Voir ce que l'installation écrirait et lancerait, sans rien changer | `bin/jobpipe-ui show` |
| **L'arrêter et désinstaller le service** | `bin/jobpipe-ui remove` |
| Le lancer à la main dans ce terminal, sans le service (Ctrl-C l'arrête) | `bin/jobpipe-ui` (ou `bin/jobpipe-ui serve --port 8090`) |

Arrêter ou retirer le service n'arrête que le tableau de bord. Un passage ou une collecte qu'il a lancés continuent : arrêtez-les avec l'arrêt d'urgence (plus bas).

### Arrêter / démarrer / redémarrer sans désinstaller

Le service est celui du système d'exploitation : ses propres outils marchent aussi.

| | Linux (systemd) | macOS (launchd) | Windows (Planificateur de tâches) |
|---|---|---|---|
| Nom du service / fichier | `jobpipe-ui` · `~/.config/systemd/user/jobpipe-ui.service` | `local.jobpipe.ui` · `~/Library/LaunchAgents/local.jobpipe.ui.plist` | `jobpipe-ui` · `%LOCALAPPDATA%\jobpipe\jobpipe-ui.xml` |
| Arrêter | `systemctl --user stop jobpipe-ui` | `launchctl unload ~/Library/LaunchAgents/local.jobpipe.ui.plist` | `schtasks /End /TN jobpipe-ui` |
| Démarrer | `systemctl --user start jobpipe-ui` | `launchctl load -w ~/Library/LaunchAgents/local.jobpipe.ui.plist` | `schtasks /Run /TN jobpipe-ui` |
| Redémarrer | `systemctl --user restart jobpipe-ui` | unload, puis load | End, puis Run |
| Tourne-t-il ? | `systemctl --user status jobpipe-ui` | `launchctl list \| grep jobpipe` | `schtasks /Query /TN jobpipe-ui` |
| Ses messages | `journalctl --user -u jobpipe-ui -e` | `9-system/logs/ui-service.log` | Planificateur de tâches › Bibliothèque du Planificateur de tâches › `jobpipe-ui` › Historique |

Un service arrêté redémarre à votre prochaine ouverture de session (il est toujours installé). Pour qu'il reste éteint même après un redémarrage, sans le désinstaller (Linux) :

```sh
systemctl --user disable --now jobpipe-ui    # l'arrêter et le garder éteint
systemctl --user enable --now jobpipe-ui     # le rallumer
```

Ou désinstallez-le avec `bin/jobpipe-ui remove` (`bin/jobpipe-ui install` le remet).

### « Port 8080 is taken » (le port est pris)

Autre chose tient le port (souvent un deuxième tableau de bord lancé à la main). Trouvez-le avec `ss -ltnp | grep 8080` (Linux), `lsof -i :8080` (macOS) ou `netstat -ano | findstr :8080` (Windows), arrêtez-le, ou installez sur un autre port avec `--port`.

---

## Tout arrêter

| Quoi | Commande |
|---|---|
| **Arrêt d'urgence** : arrêter le passage et toutes les collectes d'un coup, et refuser les nouveaux passages | `bin/jobpipe-run --kill` |
| Lever l'arrêt d'urgence | `bin/jobpipe-run --release` |
| Retirer le passage programmé du matin (plus de passage automatique) | `bin/jobpipe-schedule remove` |
| Le remettre | `bin/jobpipe-schedule install` |

---

## Désinstaller

1. Arrêtez ce qui tourne : `bin/jobpipe-run --kill`
2. Retirez le passage programmé : `bin/jobpipe-schedule remove`
3. Retirez le service du tableau de bord : `bin/jobpipe-ui remove`
4. Dans Obsidian : ouvrez le sélecteur de coffres (en bas à gauche, le nom du coffre) › *Gérer les coffres* › `…` à côté de ce coffre › *Retirer de la liste*. Obsidian oublie le coffre ; rien n'est supprimé.
5. **Gardez d'abord ce que vous voulez garder** (voir la section suivante) : vos Profils, vos candidatures, vos dossiers d'envoi, vos clés du `.env`.
6. Supprimez le dossier du coffre (par défaut `~/get-hired`). Les programmes du système sont dedans (`9-system/pipeline/.venv`) : rien d'autre ne reste.

Les étapes 2 et 3 doivent venir avant l'étape 6 : les fichiers des services sont hors du coffre, et seules les commandes du coffre savent les retirer. Si le dossier est déjà supprimé, retirez-les à la main :

| | Fichiers à supprimer | Puis |
|---|---|---|
| Linux | `~/.config/systemd/user/jobpipe-ui.service`, `~/.config/systemd/user/jobpipe-daily.service`, `~/.config/systemd/user/jobpipe-daily.timer` | `systemctl --user disable --now jobpipe-ui jobpipe-daily.timer; systemctl --user daemon-reload` (le disable avant de supprimer les fichiers) |
| macOS | `~/Library/LaunchAgents/local.jobpipe.ui.plist`, `~/Library/LaunchAgents/local.jobpipe.daily.plist` | `launchctl unload` sur chacun avant de le supprimer |
| Windows | `%LOCALAPPDATA%\jobpipe\` | `schtasks /Delete /F /TN jobpipe-ui` et `schtasks /Delete /F /TN jobpipe-daily` |

L'installation a aussi mis **uv** sur votre ordinateur (`~/.local/bin/uv`) s'il n'y était pas. D'autres programmes peuvent s'en servir ; ne le retirez que si vous savez que non (`uv self uninstall`, ou supprimez `~/.local/bin/uv` et `~/.local/bin/uvx`).

---

## Vider le coffre à la main

Pour recommencer la recherche, ou effacer des données personnelles. **Arrêtez toujours tout d'abord** : `bin/jobpipe-run --kill`, et arrêtez le tableau de bord. Levez l'arrêt d'urgence à la fin.

Fermez aussi Obsidian, ou supprimez depuis un terminal : supprimer depuis la liste des fichiers d'Obsidian déplace les fichiers dans `.trash/`, qui les garde.

### Ce qui se trouve où

| Dossier | Ce qu'il contient | Personnel ? |
|---|---|---|
| `2-profiles/` | Vos Profils : note d'identité, CV, recherches, notation, réponses aux questions | **Oui** : le dossier le plus privé |
| `3-settings/` | Réglages du passage, des sources et de Jev | Non ; gardez-le pour garder vos réglages |
| `4-outbox/` | Dossiers d'envoi : vos vraies coordonnées, prêtes à envoyer | **Oui** |
| `5-job-postings/` | Une note par offre trouvée | Noms et e-mails de recruteurs |
| `6-job-applications/` | Une note par candidature : brouillons, statut, relances | Oui |
| `9-system/data/state.sqlite` | La mémoire de ce qui a déjà été vu, candidaté et envoyé | Liens des offres |
| `9-system/data/raw/` | E-mails d'alerte et pages tels qu'ils ont été collectés | Noms et e-mails de recruteurs |
| `9-system/data/markers/`, `locks/`, `ui/`, `agent/` | État des passages, verrous, suivi des tâches du tableau de bord | Non |
| `9-system/digests/` | Le récapitulatif de chaque jour | En partie |
| `9-system/logs/` | Résumés et traces des passages | En partie |
| `.env` | Vos clés et mots de passe | **Secret** |

Ne supprimez jamais `1-bases/`, `9-system/pipeline/`, `9-system/prompts/`, `9-system/profile-template/` ni `docs/` : c'est le système lui-même.

### La règle unique : les offres et `state.sqlite` vont ensemble

`state.sqlite` retient chaque lien d'offre déjà transformé en note, chaque candidature créée et chaque brouillon envoyé, pour que rien ne soit jamais créé ni envoyé deux fois.

- Supprimez les notes d'offres mais gardez `state.sqlite`, et **ces offres ne reviennent jamais** : le passage croit les avoir.
- Supprimez `state.sqlite` mais gardez les notes, et **les mêmes offres sont recréées en double**, et un brouillon validé pourrait être préparé à nouveau.

Donc supprimez `5-job-postings/`, `6-job-applications/`, `4-outbox/` et `9-system/data/state.sqlite` ensemble, ou pas du tout.

### Recettes

Linux et macOS, depuis le dossier du coffre. Chacune garde les dossiers eux-mêmes (et leur `.gitkeep`).

**Recommencer la recherche, en gardant Profils et réglages**

```sh
bin/jobpipe-run --kill
find 5-job-postings 6-job-applications -mindepth 1 ! -name .gitkeep -delete
find 4-outbox -mindepth 1 -delete
find 9-system/data -mindepth 1 -delete
bin/jobpipe-run --release
```

`9-system/data` ne contient rien d'autre à garder : le prochain passage le recrée. L'arrêt d'urgence est un fichier de ce dossier (`9-system/data/kill-switch`) : le supprimer lève déjà l'arrêt ; `--release` est là au cas où vous auriez sauté cette ligne.

**Effacer seulement les journaux et les récapitulatifs** (sans risque à tout moment, rien dont le passage dépend)

```sh
find 9-system/logs 9-system/digests -mindepth 1 -delete
```

**Retirer un Profil** (avec la commande, pas le gestionnaire de fichiers : elle efface aussi les documents déposés et la demande de configuration du Profil, et refuse tant qu'une de ses candidatures est en rédaction ou attend une validation)

```sh
bin/jobpipe-profiles remove <nom>
```

**Retour à une installation neuve** (tout ce qui est personnel : Profils, offres, dossiers d'envoi, journaux, clés)

```sh
bin/jobpipe-run --kill
bin/jobpipe-schedule remove
find 2-profiles 4-outbox 9-system/data 9-system/logs 9-system/digests -mindepth 1 -delete
find 5-job-postings 6-job-applications -mindepth 1 ! -name .gitkeep -delete
rm -f .env && cp .env.example .env
rm -rf .trash
```

Puis reprenez l'installation depuis [[guide-d-utilisation#Première installation|Première installation]]. `3-settings/` garde vos choix ; pour le remettre comme livré, `git checkout -- 3-settings` (si le coffre est un clone git).

**Windows (PowerShell)** : pareil, avec `Remove-Item`. Par exemple, pour recommencer la recherche :

```powershell
9-system\pipeline\.venv\Scripts\jobpipe-run --kill
Get-ChildItem 5-job-postings, 6-job-applications -Force | Where-Object Name -ne .gitkeep | Remove-Item -Recurse -Force
Get-ChildItem 4-outbox, 9-system\data -Force | Remove-Item -Recurse -Force
9-system\pipeline\.venv\Scripts\jobpipe-run --release
```

### Vérifier que ça a marché

Ouvrez http://localhost:8080 (après avoir redémarré le tableau de bord) : l'écran Dashboard affiche zéro offre et zéro candidature. Dans Obsidian, les Bases sont vides. Le prochain passage (`bin/jobpipe-run --dry-run` pour essayer sans risque) collecte à partir de zéro.
