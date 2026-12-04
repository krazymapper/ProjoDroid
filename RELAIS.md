# RELAIS — passation du projet Hlèmi

> Mémoire du projet, pour reprendre le travail sans rien reconstruire : quelle version existe, ce qui a été validé ou non, les décisions prises et pourquoi, la suite.
> **À lire en premier** à chaque reprise (humain ou IA). **À mettre à jour** à la fin de chaque session de travail (§10).

| | |
|---|---|
| Responsable | Dédié (Saliou Abdoul Madjid) — GitHub `krazymapper` |
| Dépôt | https://github.com/krazymapper/ProjoDroid (nom à revoir, voir §7) |
| Version courante | **0.7.0**, commit `105b9d7` sur `main` |
| Dernière mise à jour | 2026-12-04 |

---

## 1. Le projet en trois lignes

**Hlèmi** (ex-ProjoDroid) projette l'écran d'un téléphone Android sur un PC Windows ou Linux pendant les **démonstrations en formation**, en USB ou en Wi-Fi.
C'est une **interface PySide6 au-dessus de [scrcpy](https://github.com/Genymobile/scrcpy)** : scrcpy capture, encode et transmet les commandes ; Hlèmi gère la détection, le Wi-Fi, les profils, le diagnostic et la distribution.
**Condition : le débogage USB doit être activé** sur le téléphone (limite de scrcpy/ADB, voir §6).

## 2. État au 2026-12-04

### Fonctions livrées (0.7.0)
- Détection automatique USB / Wi-Fi (actualisée toutes les 3 s)
- « Passer en Wi-Fi » en un clic (`adb tcpip` + jusqu'à 5 tentatives de connexion) et association Android 11+ par code
- Profils : *Salle de formation*, *Wi-Fi faible*, *Fenêtre à côté des diapos*, *Démo enregistrée*
- Options : affichage des doigts, téléphone éveillé, écran du téléphone éteint, plein écran, premier plan, son, lecture seule, enregistrement MP4, titre de fenêtre
- Orientation : automatique, paysage forcé côté Android (réglages restaurés à la fin), image pivotée de 90°, portrait verrouillé
- Relance d'une projection en cours avec les nouveaux réglages
- Diagnostic en français (cause probable des pannes)
- Installation et mise à jour de scrcpy depuis GitHub (adb inclus)
- Exécutable Windows (PyInstaller, mode dossier) avec icône et guide pour les collègues
- CI GitHub : tests Ubuntu + Windows à chaque envoi de code ; construction de l'exécutable à la demande ou sur tag `v*`

### Validations

| Élément | Statut | Preuve |
|---|---|---|
| Tests unitaires (11) | ✅ | Local, PC de Dédié, CI Ubuntu et Windows |
| Projection USB | ✅ | Tecno CI6, Android 13, Windows 11 — décodage matériel d3d11va |
| Projection Wi-Fi | ✅ | Même matériel, IP 192.168.170.91 |
| Passage en Wi-Fi (après correctif 0.3) | ✅ en simulation, ⚠️ sur le terrain | Le bug « failed to authenticate » a été observé en réel ; le correctif n'a été validé qu'avec un adb simulé |
| Rotation automatique | ✅ | Journal : textures 1920x832 puis 832x1920 |
| Diagnostic | ✅ | Journal du 2026-12-04, 10:38 |
| Construction de l'exe (PC Windows et CI) | ✅ | `Hlemi-0.7.0-win64.zip` : 67 Mo en CI ; 61 Mo pour la version 0.6.0 construite sur le PC |
| **Paysage forcé** (`settings put system user_rotation`) | ❌ non validé | Aucun journal ne contient « Téléphone basculé en paysage » ; HiOS (Tecno) peut ignorer la commande |
| **Exe sur un PC sans Python** | ❌ non validé | Test obligatoire avant diffusion |
| **« Mettre à jour scrcpy » dans l'exe** | ❌ non validé | Écrit dans `%LOCALAPPDATA%\Hlemi\tools` |
| **Autres marques** (Samsung, Xiaomi, itel, Infinix) | ❌ non validé | Pilotes et sécurités différents |
| **Linux** | ❌ non validé | Seulement des essais PyInstaller en conteneur |
| **Point d'accès créé par le téléphone** | ❌ non validé, défaut probable | Voir §8, B1 |

## 3. Architecture

```
lancer.py                 point d'entrée (python lancer.py)
hlemi/__init__.py         __version__, APP_NAME = "Hlèmi", APP_ID = "Hlemi"
hlemi/core.py             logique sans Qt (testable) : outils, ADB, Wi-Fi, commande scrcpy,
                          rotation, installation de scrcpy, diagnostic
hlemi/app.py              interface PySide6 ; appels adb en arrière-plan (QThreadPool)
tests/test_core.py        11 tests (core uniquement)
assets/                   logo : hlemi.svg (source), hlemi-logo.svg, .png, .ico
tools/                    scrcpy livré (NON versionné, sauf LISEZ-MOI.txt)
construire_exe.bat/.ps1   construction Windows : tests, PyInstaller, zip
LISEZ-MOI-COLLEGUES.txt   guide copié dans l'exe
.github/workflows/        tests.yml, exe-windows.yml
```

Ordre de recherche de scrcpy et adb : dossier choisi dans l'interface → `%LOCALAPPDATA%\Hlemi\tools` (exe uniquement) → `tools/` livré → `PATH`. La version la plus récente passe en premier (tri naturel).

## 4. Reprendre le travail

```powershell
git clone https://github.com/krazymapper/ProjoDroid.git
cd ProjoDroid
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt pytest
# copier tools\scrcpy-win64-v5.0.1\ (non versionné) ou utiliser « Installer scrcpy »
python -m pytest -q tests
python lancer.py
```
- Construire l'exe en local : `construire_exe.bat`
- Sans PC Windows : onglet *Actions* → « Exécutable Windows » → *Run workflow*. Un tag `vX.Y.Z` publie une Release.
- Environnement de Dédié : Python 3.13 (Microsoft Store), PySide6 6.12.1, PyInstaller 6.22.3, scrcpy 5.0.1.

## 5. Historique des versions

| Version | Apport principal |
|---|---|
| 0.1 | Interface au-dessus de scrcpy, USB et Wi-Fi, profils |
| 0.2 | Diagnostic, installation de scrcpy en un clic |
| 0.3 | **Correctif** : connexion Wi-Fi déclarée en échec à tort ; lignes du journal coupées |
| 0.4 | Choix de l'orientation |
| 0.5 | **Correctifs** : mise à jour bloquée par `AdbWinApi.dll` ; relance avec les nouveaux réglages |
| 0.6 | Audit avant l'exe : doublons v0.1 retirés, chemins en mode exe, tri des versions, script de construction |
| 0.7 | Renommage **Hlèmi**, logo, CI GitHub |

## 6. Décisions et justifications

| Décision | Pourquoi | Alternative écartée |
|---|---|---|
| Interface au-dessus de scrcpy plutôt que tout réécrire | scrcpy est mûr (faible latence, contrôle, audio) ; la valeur ajoutée est l'interface pour formateurs | Application Android native + récepteur PC : des semaines de travail, sans contrôle du téléphone |
| Python + PySide6 | Multi-plateforme, cohérent avec l'écosystème QGIS de Dédié | Électron/Tauri : plus lourd ou moins maîtrisé |
| PyInstaller en **mode dossier** | Démarrage rapide, moins de faux positifs antivirus | `--onefile` |
| Nom affiché **Hlèmi**, identifiants techniques **Hlemi** (sans accent) | Les accents cassent régulièrement chemins, zip, PowerShell et antivirus | Accent partout |
| Mises à jour de scrcpy dans `%LOCALAPPDATA%` | Le dossier de l'exe peut être en lecture seule | Écrire à côté de l'exe |
| **2026-12-04 — Collègues sans débogage : option B « ScreenStream » retenue, comme piste séparée** | Voir §6.1 | Miracast (compatibilité aléatoire selon les marques), application maison (coût), intégration dans Hlèmi (refusée, §6.1) |

### 6.1 Décision ScreenStream (projection sans débogage) — piste séparée

> **Règle fixée par Dédié (2026-12-04)** : ScreenStream est une piste **à part**. **Hlèmi 0.7.0 n'est pas modifié** pour l'accueillir : ni onglet, ni code, ni dépendance. Les deux solutions vivent côte à côte, chacune avec sa documentation.


- **Contexte** : Hlèmi exige le débogage USB, une limite d'ADB qu'on ne peut pas contourner. Certains collègues ne pourront pas ou ne voudront pas l'activer.
- **Choix** : l'application libre **ScreenStream** sur le téléphone, en **mode local (MJPEG)**. Elle embarque un serveur HTTP et fonctionne sans Internet sur le réseau local ; on ouvre l'adresse affichée dans un navigateur (PC relié au projecteur ou à la TV, ou navigateur de la TV).
- **Faits vérifiés** (sources : [GitHub ScreenStream](https://github.com/fieri/ScreenStream), [F-Droid](https://f-droid.org/packages/info.dvkr.screenstream/)) :
  - version F-Droid sans publicité, mode local uniquement ; Android 7.0 ou plus ;
  - **pas de son** en MJPEG ;
  - pas conçue pour la vidéo HD ;
  - pas de contrôle depuis le PC.
- **Conséquence** : deux parcours **indépendants**.
  - **Formateur** : Hlèmi (son, contrôle, enregistrement), débogage activé. Rien ne change.
  - **Collègue ou participant** : ScreenStream vers un navigateur, sans débogage, avec sa propre fiche, hors de l'application Hlèmi.
- **Où vit la piste ScreenStream** : à décider (dépôt séparé, ou simple fiche hors de ce dépôt). Elle ne doit pas entrer dans `hlemi/`, `construire_exe.*` ni dans l'exe.
- **Non validé** : aucun essai réel de ScreenStream n'a encore été fait (Tecno CI6, réseau sans Internet, navigateur de TV).
- **Question ouverte** : refus du débogage par complexité (un guide suffit) ou par règle de sécurité (Hlèmi exclu pour ces téléphones) ?

## 7. Points ouverts — décisions attendues de Dédié

1. **Renommer le dépôt** `ProjoDroid` → `Hlemi` (*Settings › General*). GitHub redirige les anciens liens.
2. **Licence** : aucune pour l'instant, donc code non réutilisable légalement. scrcpy est sous Apache 2.0. Choisir entre MIT, Apache 2.0 et GPL.
3. **Première Release** : pousser le tag `v0.7.0` (publication publique, accord requis).
4. **Slogan** « Votre téléphone, en grand. » : **inventé par Claude**, à valider ou remplacer.
5. **Sens du mot « Hlèmi »** : inconnu de Claude ; il pourrait orienter le logo.
6. **`methode-de-travail.md`** : emplacement inconnu, donc conventions Git non appliquées. Par défaut : commits `type: message` en français, travail sur une branche avec PR.

## 8. Prochaines actions (priorisées)

### Hlèmi (ce dépôt)
| # | Action | Type | Effort |
|---|---|---|---|
| B1 | **Point d'accès** : « Passer en Wi-Fi » ne lit que `wlan0` ; en point d'accès, l'interface s'appelle souvent autrement (ap0, swlan0, wlan1) → lister toutes les interfaces. *Prévu pour une version ultérieure : ne touche pas à la 0.7.0 déjà diffusée.* | Correctif | Faible |
| T1 | Tester l'exe sur un PC **sans Python**, y compris « Mettre à jour scrcpy » | Test | Faible |
| T2 | Tester le **paysage forcé** sur le Tecno CI6 | Test | Faible |
| T3 | Test chez les collègues : autres marques, réseau d'une vraie salle ; collecter version, modèle, diagnostic, journal | Test | Moyen |
| D1 | Rappeler aux formateurs de désactiver le débogage après la formation (guide) | Sécurité | Faible |

### Piste ScreenStream (séparée, hors de Hlèmi)
| # | Action | Type | Effort |
|---|---|---|---|
| S0 | Décider où vit la piste (dépôt séparé ou fiche indépendante) | Décision | — |
| S1 | Essai réel : Tecno CI6, routeur sans Internet, navigateur PC et TV | Test | Faible |
| S2 | Fiche « Projeter sans débogage / sans Internet » pour les collègues | Doc | Faible |

## 9. Pièges connus

- **Câble « charge seule »**, débogage non autorisé, pilote absent (Samsung, Tecno, Infinix, itel) : cause n°1 de « Could not find any ADB device ».
- **Wi-Fi « invité » ou d'hôtel** : isole les appareils, la connexion Wi-Fi échoue.
- **Réseau sans Internet** : Android peut basculer sur les données mobiles → « Rester connecté » et couper les données mobiles.
- **`--stay-awake` sans effet en Wi-Fi seul** (limite de scrcpy).
- **Son** : Android 11 ou plus, et certaines applications le bloquent.
- **SmartScreen** : l'exe n'est pas signé → « Informations complémentaires » › « Exécuter quand même ».
- **Mise à jour de scrcpy** : impossible tant qu'une projection tourne (adb verrouille ses DLL) ; Hlèmi arrête adb avant de remplacer les fichiers.
- Dossier local `Desktop\ProjoDroid\projodroid` : **pas relié à Git**, et `_a_supprimer\` contient les anciennes versions. Travailler dans un clone.

## 10. Journal des sessions

| Date | Résumé | Suite |
|---|---|---|
| 2026-12-03/04 | De zéro à la 0.7.0 : validation USB/Wi-Fi sur Tecno CI6, exe, logo, dépôt + CI ; décision ScreenStream pour les collègues sans débogage, **comme piste séparée qui ne touche pas à Hlèmi** | T1, T2, S0, S1 |

*Règle de mise à jour : à chaque fin de session, ajouter une ligne au §10, mettre à jour les §2, §7 et §8, puis committer `docs: mise à jour du relais`.*
