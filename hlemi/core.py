"""Cœur métier de Hlèmi : détection des outils, ADB, construction de la commande scrcpy.

Aucune dépendance Qt ici : tout est testable unitairement.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

IS_WINDOWS = sys.platform.startswith("win")
EXE = ".exe" if IS_WINDOWS else ""

FROZEN = getattr(sys, "frozen", False)   # True dans l'exécutable PyInstaller

# scrcpy livré avec l'application (lecture seule une fois empaqueté).
APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
BUNDLED_TOOLS = APP_DIR / "tools"


def _user_tools_dir() -> Path:
    """Dossier inscriptible pour les mises à jour de scrcpy.

    En mode exécutable, le dossier de l'application peut être en lecture seule (Program Files)
    et, en mode « onefile », il est effacé à la fermeture : on installe donc dans le profil utilisateur.
    """
    if not FROZEN:
        return BUNDLED_TOOLS
    if IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "Hlemi" / "tools"


USER_TOOLS = _user_tools_dir()


def _version_key(path: Path) -> tuple:
    """Tri « naturel » : scrcpy-win64-v5.10.0 passe avant v5.9.0."""
    return tuple(int(n) for n in re.findall(r"\d+", str(path.parent.name)))

# Évite qu'une console noire s'ouvre sous Windows à chaque appel adb.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# --------------------------------------------------------------------------- outils
def find_tool(name: str, custom_dir: str | None = None) -> str | None:
    """Cherche un exécutable : dossier choisi > tools/ livré > PATH."""
    candidates: list[Path] = []
    if custom_dir:
        candidates.append(Path(custom_dir) / f"{name}{EXE}")
    for root in dict.fromkeys([USER_TOOLS, BUNDLED_TOOLS]):  # mise à jour utilisateur prioritaire
        if root.is_dir():
            candidates += sorted(root.rglob(f"{name}{EXE}"), key=_version_key, reverse=True)
    for c in candidates:
        if c.is_file():
            return str(c)
    return shutil.which(name)


def run(cmd: list[str], timeout: float = 15) -> tuple[int, str]:
    """Exécute une commande et renvoie (code retour, sortie fusionnée)."""
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            creationflags=_NO_WINDOW, encoding="utf-8", errors="replace",
        )
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return -1, f"Délai dépassé ({timeout}s) : {' '.join(cmd)}"
    except OSError as e:
        return -1, f"Impossible de lancer {cmd[0]} : {e}"


def tool_version(path: str | None) -> str:
    if not path:
        return "introuvable"
    _, out = run([path, "--version"], timeout=10)
    first = out.splitlines()[0] if out else "?"
    return first


# --------------------------------------------------------------------------- appareils
@dataclass
class Device:
    serial: str
    state: str                     # device / unauthorized / offline ...
    model: str = ""

    @property
    def is_wifi(self) -> bool:
        return bool(re.match(r"^\d{1,3}(\.\d{1,3}){3}:\d+$", self.serial)) or "._adb-tls-connect" in self.serial

    @property
    def ready(self) -> bool:
        return self.state == "device"

    @property
    def label(self) -> str:
        link = "Wi-Fi" if self.is_wifi else "USB"
        name = self.model.replace("_", " ") or self.serial
        status = {
            "device": "prêt",
            "unauthorized": "⚠ autoriser le débogage sur le téléphone",
            "offline": "hors ligne",
        }.get(self.state, self.state)
        return f"[{link}] {name} — {self.serial} ({status})"


def parse_devices(output: str) -> list[Device]:
    """Analyse la sortie de `adb devices -l`."""
    devices = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        model = ""
        for p in parts[2:]:
            if p.startswith("model:"):
                model = p.split(":", 1)[1]
        devices.append(Device(serial, state, model))
    return devices


def list_devices(adb: str) -> tuple[list[Device], str]:
    code, out = run([adb, "devices", "-l"], timeout=10)
    if code != 0:
        return [], out
    return parse_devices(out), ""


def parse_wlan_ip(output: str) -> str | None:
    """Extrait l'IPv4 de `ip -f inet addr show wlan0` (ou `ip route`)."""
    m = re.search(r"inet (\d{1,3}(?:\.\d{1,3}){3})/", output)
    if m:
        return m.group(1)
    m = re.search(r"src (\d{1,3}(?:\.\d{1,3}){3})", output)
    return m.group(1) if m else None


def switch_to_wifi(adb: str, serial: str, port: int = 5555) -> tuple[bool, str]:
    """USB -> Wi-Fi : active adb TCP/IP puis se connecte. Le câble peut ensuite être retiré."""
    log = []
    _, out = run([adb, "-s", serial, "shell", "ip", "-f", "inet", "addr", "show", "wlan0"])
    ip = parse_wlan_ip(out)
    if not ip:
        _, out = run([adb, "-s", serial, "shell", "ip", "route"])
        ip = parse_wlan_ip(out)
    if not ip:
        return False, "IP Wi-Fi introuvable : le téléphone est-il connecté au même réseau Wi-Fi que le PC ?"
    log.append(f"IP du téléphone : {ip}")
    code, out = run([adb, "-s", serial, "tcpip", str(port)])
    log.append(out)
    if code != 0:
        return False, "\n".join(log)
    import time
    target = f"{ip}:{port}"
    ok = False
    for attempt in range(1, 6):  # adbd redémarre en TCP : la 1re tentative échoue souvent à l'authentification
        time.sleep(1.5)
        _, msg = connect(adb, target)
        devices, _ = list_devices(adb)
        state = next((d.state for d in devices if d.serial == target), None)
        if state == "device":
            ok = True
            log.append(f"Connecté à {target} (tentative {attempt}).")
            break
        log.append(f"Tentative {attempt}/5 : {msg or state or 'pas encore visible'}")
    if not ok:
        log.append("Si le téléphone affiche « Autoriser le débogage ? », acceptez puis cliquez « Connecter » avec " + target)
    return ok, "\n".join(log)


def connect(adb: str, host_port: str) -> tuple[bool, str]:
    if ":" not in host_port:
        host_port += ":5555"
    code, out = run([adb, "connect", host_port], timeout=15)
    ok = code == 0 and ("connected to" in out) and "failed" not in out.lower()
    return ok, out


def pair(adb: str, host_port: str, code_pin: str) -> tuple[bool, str]:
    """Appairage sans fil Android 11+ (Options développeur > Débogage sans fil > Associer avec un code)."""
    code, out = run([adb, "pair", host_port, code_pin], timeout=20)
    return code == 0 and "Successfully paired" in out, out


def disconnect(adb: str, serial: str) -> tuple[bool, str]:
    code, out = run([adb, "disconnect", serial])
    return code == 0, out


# --------------------------------------------------------------------------- options scrcpy
@dataclass
class MirrorOptions:
    show_touches: bool = True
    stay_awake: bool = True
    turn_screen_off: bool = False
    fullscreen: bool = False
    always_on_top: bool = False
    audio: bool = True
    read_only: bool = False
    max_size: int = 0              # 0 = résolution native
    bit_rate: str = "8M"
    max_fps: int = 0               # 0 = pas de limite
    window_title: str = ""
    record_path: str = ""
    orientation: str = "auto"      # voir ORIENTATIONS
    extra_args: list[str] = field(default_factory=list)


# Libellé affiché -> clé interne
ORIENTATIONS: dict[str, str] = {
    "Automatique (suit le téléphone)": "auto",
    "Paysage — faire pivoter le téléphone": "landscape_device",
    "Paysage — pivoter seulement l'image (90°)": "rotate90",
    "Portrait verrouillé": "portrait_lock",
}

PRESETS: dict[str, MirrorOptions] = {
    "Salle de formation (projecteur)": MirrorOptions(
        show_touches=True, stay_awake=True, fullscreen=True, max_size=1920, bit_rate="8M", max_fps=60),
    "Wi-Fi faible / salle chargée": MirrorOptions(
        show_touches=True, stay_awake=True, audio=False, max_size=1024, bit_rate="2M", max_fps=30),
    "Fenêtre à côté des diapos": MirrorOptions(
        show_touches=True, stay_awake=True, always_on_top=True, max_size=1280, bit_rate="6M"),
    "Démo enregistrée (tutoriel vidéo)": MirrorOptions(
        show_touches=True, stay_awake=True, max_size=1920, bit_rate="12M", max_fps=60),
}


def build_scrcpy_cmd(scrcpy: str, serial: str, o: MirrorOptions) -> list[str]:
    cmd = [scrcpy, f"--serial={serial}"]
    if o.show_touches:
        cmd.append("--show-touches")
    if o.stay_awake:
        cmd.append("--stay-awake")          # sans effet en Wi-Fi seul (doc scrcpy)
    if o.turn_screen_off:
        cmd.append("--turn-screen-off")
    if o.fullscreen:
        cmd.append("--fullscreen")
    if o.always_on_top:
        cmd.append("--always-on-top")
    if not o.audio:
        cmd.append("--no-audio")
    if o.read_only:
        cmd.append("--no-control")
    if o.max_size:
        cmd.append(f"--max-size={o.max_size}")
    if o.bit_rate:
        cmd.append(f"-b{o.bit_rate}")
    if o.max_fps:
        cmd.append(f"--max-fps={o.max_fps}")
    if o.window_title:
        cmd.append(f"--window-title={o.window_title}")
    if o.record_path:
        cmd.append(f"--record={o.record_path}")
    # « @ » verrouille : la rotation physique du téléphone ne change plus l'image (doc scrcpy video.md)
    if o.orientation == "rotate90":
        cmd.append("--capture-orientation=@90")
    elif o.orientation == "portrait_lock":
        cmd.append("--capture-orientation=@0")
    # "landscape_device" : géré côté Android par force_landscape(), pas par scrcpy
    cmd += o.extra_args
    return cmd


def force_landscape(adb: str, serial: str) -> tuple[dict, str]:
    """Bascule l'interface Android en paysage (rotation automatique coupée, rotation = 90°).

    Renvoie les réglages d'origine pour les restaurer en fin de session.
    Les applications verrouillées en portrait (beaucoup d'applis mobiles) resteront en portrait.
    """
    prev = {}
    for key in ("accelerometer_rotation", "user_rotation"):
        _, out = run([adb, "-s", serial, "shell", "settings", "get", "system", key])
        prev[key] = out.strip() if out.strip().lstrip("-").isdigit() else None
    run([adb, "-s", serial, "shell", "settings", "put", "system", "accelerometer_rotation", "0"])
    code, out = run([adb, "-s", serial, "shell", "settings", "put", "system", "user_rotation", "1"])
    msg = "Téléphone basculé en paysage." if code == 0 else f"Échec de la rotation : {out}"
    return prev, msg


def restore_rotation(adb: str, serial: str, prev: dict) -> str:
    for key in ("user_rotation", "accelerometer_rotation"):
        if prev.get(key) is not None:
            run([adb, "-s", serial, "shell", "settings", "put", "system", key, prev[key]])
    return "Rotation d'origine du téléphone restaurée."


def scrcpy_env(adb: str | None) -> dict:
    """scrcpy utilise la variable ADB pour trouver adb : on force celui détecté."""
    env = dict(os.environ)
    if adb:
        env["ADB"] = adb
    return env


# --------------------------------------------------------------------------- installation scrcpy
GITHUB_LATEST = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"


def pick_asset(assets: list[dict], platform: str | None = None, machine: str | None = None) -> dict | None:
    """Choisit l'archive scrcpy adaptée au système dans la liste des assets GitHub."""
    import platform as _pf
    platform = platform or sys.platform
    machine = (machine or _pf.machine()).lower()
    names = {a["name"]: a for a in assets}
    if platform.startswith("win"):
        arch = "win64" if machine.endswith("64") else "win32"
        for n, a in names.items():
            if n.startswith(f"scrcpy-{arch}") and n.endswith(".zip"):
                return a
    elif platform.startswith("linux"):
        arch = "x86_64" if machine in ("x86_64", "amd64") else machine
        for n, a in names.items():
            if n.startswith("scrcpy-linux") and arch in n and (n.endswith(".tar.gz") or n.endswith(".zip")):
                return a
    return None


def install_scrcpy(dest: Path = USER_TOOLS, adb: str | None = None) -> tuple[bool, str]:
    """Télécharge la dernière release officielle de scrcpy et l'installe dans tools/<nom-de-version>/.

    - Ne fait rien si cette version est déjà installée.
    - Arrête le serveur adb avant extraction (sinon Windows verrouille adb.exe et ses DLL).
    - Extrait d'abord dans un dossier temporaire, puis déplace : jamais d'installation à moitié écrite.
    """
    import json
    import tarfile
    import tempfile
    import urllib.request
    import zipfile

    req = urllib.request.Request(GITHUB_LATEST, headers={"Accept": "application/vnd.github+json",
                                                         "User-Agent": "Hlemi"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            rel = json.load(r)
    except Exception as e:  # noqa: BLE001
        return False, f"Impossible de joindre GitHub ({e}). Vérifiez la connexion Internet ou installez scrcpy à la main."
    tag = rel.get("tag_name", "?")
    asset = pick_asset(rel.get("assets", []))
    if not asset:
        return False, (f"Aucune archive scrcpy pour ce système dans la release {tag}. "
                       "Linux : installez scrcpy via votre gestionnaire de paquets.")
    folder = asset["name"].removesuffix(".zip").removesuffix(".tar.gz")
    if (dest / folder).is_dir() and any(p.name in ("scrcpy", "scrcpy.exe") for p in (dest / folder).rglob("scrcpy*")):
        return True, f"scrcpy {tag} est déjà installé et à jour ({dest / folder})."

    dest.mkdir(parents=True, exist_ok=True)
    size_mb = asset.get("size", 0) / 1e6
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        archive = tmp / asset["name"]
        try:
            urllib.request.urlretrieve(asset["browser_download_url"], archive)
        except Exception as e:  # noqa: BLE001
            return False, f"Téléchargement échoué : {e}"
        out = tmp / "extrait"
        out.mkdir()
        out_res = out.resolve()
        try:
            if archive.name.endswith(".zip"):
                with zipfile.ZipFile(archive) as z:
                    for m in z.namelist():  # protection contre les chemins sortant du dossier
                        if not (out / m).resolve().is_relative_to(out_res):
                            return False, f"Archive refusée (chemin suspect : {m})"
                    z.extractall(out)
            else:
                with tarfile.open(archive) as t:
                    for m in t.getmembers():
                        if not (out / m.name).resolve().is_relative_to(out_res):
                            return False, f"Archive refusée (chemin suspect : {m.name})"
                    t.extractall(out)
        except (zipfile.BadZipFile, tarfile.TarError) as e:
            return False, f"Archive corrompue : {e}"
        # L'archive contient normalement un seul dossier racine ; sinon on l'emballe dans « folder ».
        roots = list(out.iterdir())
        src = roots[0] if len(roots) == 1 and roots[0].is_dir() else out
        if adb:
            run([adb, "kill-server"], timeout=10)  # libère adb.exe / AdbWinApi.dll
        target = dest / folder
        try:
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(src), str(target))
        except PermissionError as e:
            return False, (f"Fichier verrouillé ({e.filename}). Fermez les projections en cours et toute "
                           "fenêtre utilisant adb (Android Studio, autre terminal), puis réessayez.")
        if not IS_WINDOWS:  # rendre les binaires exécutables
            for name in ("scrcpy", "adb"):
                for p in target.rglob(name):
                    p.chmod(p.stat().st_mode | 0o111)
    return True, f"scrcpy {tag} installé ({asset['name']}, {size_mb:.1f} Mo) dans {target}"


# --------------------------------------------------------------------------- diagnostic
OK, WARN, KO = "✅", "⚠️", "❌"

NO_DEVICE_CAUSES = """Aucun téléphone vu par adb. Causes probables, dans l'ordre :
  1. Débogage USB désactivé (Options pour les développeurs).
  2. Câble « charge seule » : essayez un câble qui transfère des fichiers.
  3. Mode USB : dans la notification USB du téléphone, choisir « Transfert de fichiers ».
  4. Pilote Windows manquant (Samsung, Tecno, Infinix, itel…) : ⚠ jaune dans le Gestionnaire de périphériques.
  5. Xiaomi/Redmi/POCO : activer aussi « Débogage USB (paramètres de sécurité) ».
  6. Révoquer les autorisations de débogage USB, puis rebrancher."""


def diagnose(adb: str | None, scrcpy: str | None) -> list[tuple[str, str]]:
    """Vérifie la chaîne complète et renvoie une liste (statut, message) lisible par un formateur."""
    r: list[tuple[str, str]] = []
    r.append((OK, f"adb : {tool_version(adb)}") if adb else
             (KO, "adb introuvable → bouton « Installer scrcpy » (adb est inclus)."))
    r.append((OK, f"scrcpy : {tool_version(scrcpy)}") if scrcpy else
             (KO, "scrcpy introuvable → bouton « Installer scrcpy »."))
    if not adb:
        return r
    devices, err = list_devices(adb)
    if err:
        r.append((KO, f"adb ne répond pas : {err}"))
        return r
    if not devices:
        r.append((KO, NO_DEVICE_CAUSES))
        return r
    for d in devices:
        if d.state == "unauthorized":
            r.append((WARN, f"{d.serial} : non autorisé → déverrouiller le téléphone et accepter "
                            "« Autoriser le débogage USB » (cocher « Toujours autoriser »)."))
            continue
        if d.state != "device":
            r.append((WARN, f"{d.serial} : état « {d.state} » → débrancher/rebrancher ou redémarrer le débogage."))
            continue
        _, rel = run([adb, "-s", d.serial, "shell", "getprop", "ro.build.version.release"])
        _, sdk = run([adb, "-s", d.serial, "shell", "getprop", "ro.build.version.sdk"])
        _, brand = run([adb, "-s", d.serial, "shell", "getprop", "ro.product.brand"])
        model = d.model.replace("_", " ")
        b = brand.strip()
        name = (model if model.lower().startswith(b.lower()) else f"{b} {model}").strip() or d.serial
        r.append((OK, f"{name} ({d.serial}) prêt — Android {rel.strip()} (API {sdk.strip()}), "
                      f"liaison {'Wi-Fi' if d.is_wifi else 'USB'}"))
        try:
            if int(sdk.strip()) < 30:
                r.append((WARN, "  Son non transféré : il faut Android 11 ou plus (la vidéo fonctionne)."))
        except ValueError:
            pass
        if brand.strip().lower() in ("xiaomi", "redmi", "poco"):
            r.append((WARN, "  Xiaomi : si la souris/clavier ne répond pas, activer « Débogage USB (paramètres de sécurité) »."))
        if not d.is_wifi:
            _, out = run([adb, "-s", d.serial, "shell", "ip", "-f", "inet", "addr", "show", "wlan0"])
            ip = parse_wlan_ip(out)
            r.append((OK, f"  Wi-Fi du téléphone : {ip} → « Passer en Wi-Fi » possible.") if ip else
                     (WARN, "  Téléphone sans Wi-Fi actif : le passage en Wi-Fi échouera."))
    return r


def format_report(rows: list[tuple[str, str]]) -> str:
    return "\n".join(f"{s} {m}" for s, m in rows)
