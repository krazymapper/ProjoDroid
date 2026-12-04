<p align="center"><img src="assets/hlemi-logo.png" alt="Hlèmi" width="480"></p>

# Hlèmi

Projection de l'écran d'un smartphone Android sur un PC Windows ou Linux, pensée pour les **démos en formation**.
Hlèmi est une interface graphique au-dessus de [scrcpy](https://github.com/Genymobile/scrcpy) : la capture, l'encodage et le contrôle sont faits par scrcpy, Hlèmi simplifie la connexion et les réglages pour le formateur.

[![Tests](https://github.com/krazymapper/ProjoDroid/actions/workflows/tests.yml/badge.svg)](https://github.com/krazymapper/ProjoDroid/actions/workflows/tests.yml)

> 📋 **Reprise du projet** : lire [`RELAIS.md`](RELAIS.md) (état, validations, décisions, prochaines actions).

## Fonctions

- Détection automatique des téléphones branchés en USB ou en Wi-Fi (actualisation toutes les 3 s).
- **Passage en Wi-Fi en un clic** depuis l'USB (`adb tcpip`, puis connexion automatique). Le câble peut ensuite être retiré.
- **Association sans fil Android 11+** (IP:port et code à 6 chiffres) sans aucun câble.
- Profils prêts à l'emploi : *Salle de formation*, *Wi-Fi faible*, *Fenêtre à côté des diapos*, *Démo enregistrée*.
- Affichage des doigts à l'écran, téléphone maintenu éveillé, écran du téléphone éteint, plein écran, premier plan, son, lecture seule.
- **Orientation** : automatique, *Paysage — faire pivoter le téléphone* (l'interface Android passe en paysage, réglage d'origine restauré à la fin), *Paysage — pivoter seulement l'image*, *Portrait verrouillé*.
- Enregistrement de la démo en MP4.
- Plusieurs téléphones projetés en même temps.
- **Installation de scrcpy en un clic** (`⬇ Installer scrcpy`) : télécharge la dernière release officielle depuis GitHub (adb inclus) dans `tools/`.
- **🩺 Diagnostic** : vérifie adb, scrcpy, la détection et l'autorisation du téléphone, la version d'Android (le son exige Android 11 ou plus), le Wi-Fi, et donne la cause probable en français.
- Journal intégré qui affiche les commandes exécutées.

## Installation

Il faut **Python 3.10 ou plus**.

```bash
pip install -r requirements.txt
```

### scrcpy et adb

| Système | Méthode |
|---|---|
| **Windows** | Bouton **⬇ Installer scrcpy** dans l'application. Ou à la main : décompresser la release `scrcpy-win64-…zip` dans `tools/`. |
| **Linux** | Installer scrcpy et adb (`sudo apt install scrcpy adb`). Le paquet de la distribution est souvent ancien : préférez la release Linux de GitHub, décompressée dans `tools/` ou ailleurs (bouton *Choisir le dossier scrcpy…*). |

Ordre de recherche : dossier choisi dans l'interface, puis `tools/`, puis le `PATH`.

## Lancement

```bash
python lancer.py
# ou
python -m hlemi
```

## Préparer le téléphone (une seule fois)

1. *Paramètres › À propos* : appuyer 7 fois sur *Numéro de build*.
2. *Options pour les développeurs* : activer *Débogage USB*.
3. Brancher le câble et accepter l'empreinte RSA (cocher « Toujours autoriser »).
4. Xiaomi/Redmi : activer aussi *Débogage USB (paramètres de sécurité)* pour pouvoir contrôler le téléphone depuis le PC.

Le bouton **« Préparer le téléphone ? »** de l'application affiche ces étapes, ainsi que les raccourcis à utiliser pendant une démo.

## Conseils pour les salles de formation

- **Réseau** : les Wi-Fi « invités » ou d'hôtel isolent souvent les appareils entre eux, et la connexion Wi-Fi échoue. Solution fiable : un **partage de connexion depuis le PC ou un petit routeur dédié**. En dernier recours, gardez un câble USB.
- **Latence** : l'USB reste la référence. En Wi-Fi chargé, utilisez le profil *Wi-Fi faible* (1024 px, 2 Mbit/s, 30 images/s).
- *Garder éveillé* **n'agit qu'en USB** (limite de scrcpy). En Wi-Fi, allongez la mise en veille dans les paramètres du téléphone.
- **Son** : Android 11 ou plus. Certaines applications bloquent la capture du son.
- **Raccourcis scrcpy** : `Alt+F` plein écran · `Alt+O` éteindre l'écran du téléphone (la projection continue) · `Alt+Shift+O` le rallumer.

## Tests

```bash
pip install pytest && python -m pytest -q
```

## Créer l'exécutable Windows (pour les collègues)

Sur un PC Windows 10/11 64 bits, avec Python installé, double-cliquer sur **`construire_exe.bat`**. Le script :
1. crée ou complète `.venv` et installe les dépendances, dont PyInstaller ;
2. lance les tests, et s'arrête si l'un d'eux échoue ;
3. embarque la version la plus récente de `tools\scrcpy-win64-v*` ;
4. produit `dist\Hlèmi\Hlèmi.exe` et **`Hlemi-<version>-win64.zip`**, avec `LISEZ-MOI.txt` pour les collègues.

**Sans PC Windows** : le workflow GitHub *Exécutable Windows* fait la même chose sur les serveurs de GitHub. Lancement manuel dans l'onglet *Actions*, ou automatique en poussant un tag (`git tag v0.7.0 && git push origin v0.7.0`) : le zip est alors publié dans une *Release*.

Choix techniques :
- **mode dossier** plutôt que `--onefile` : démarrage plus rapide et moins de faux positifs antivirus ;
- dans l'exécutable, les mises à jour de scrcpy (bouton *Mettre à jour*) sont installées dans `%LOCALAPPDATA%\Hlèmi\tools`, car le dossier de l'application peut être en lecture seule ;
- l'exécutable n'est **pas signé** : SmartScreen affiche un avertissement au premier lancement (« Informations complémentaires » > « Exécuter quand même »).

## Architecture

```
hlemi/
  __init__.py  # numéro de version
  core.py   # détection des outils, ADB, Wi-Fi, construction de la commande scrcpy (sans Qt, testable)
  app.py    # interface PySide6 ; les appels adb tournent en arrière-plan pour ne pas figer l'interface
tests/      # tests unitaires du cœur
tools/      # emplacement prévu pour scrcpy/adb livrés avec l'application
assets/     # logo (SVG source, PNG, ICO)
construire_exe.bat / .ps1   # construction de l'exécutable Windows
LISEZ-MOI-COLLEGUES.txt     # guide court copié dans l'exécutable
```

Licence de scrcpy : Apache 2.0. Si vous redistribuez scrcpy dans `tools/`, joignez sa licence.

## Nom et identité visuelle

- **Hlèmi** est le nom affiché. Les fichiers techniques (exécutable `Hlemi.exe`, dossier `%LOCALAPPDATA%\\Hlemi`, réglages) utilisent **Hlemi sans accent**, pour éviter les soucis d'encodage avec certains outils Windows et les chemins.
- Le logo est un **H** : à gauche le téléphone, à droite l'écran projeté, au centre le faisceau qui les relie. Bleu nuit et pétrole pour le fond, or pour le faisceau.
- Source vectorielle : `assets/hlemi.svg` (icône) et `assets/hlemi-logo.svg` (logo avec le nom).
