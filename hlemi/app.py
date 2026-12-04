"""Hlèmi — projection d'écran Android pour les démos en formation (interface au-dessus de scrcpy)."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QProcess, QRunnable, QSettings, QThreadPool, QTimer, Signal
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QSplitter, QVBoxLayout, QWidget,
)

from . import APP_ID, APP_NAME, __version__, core


HELP_TEXT = """<h3>Préparer le téléphone (une seule fois)</h3>
<ol>
<li><b>Paramètres › À propos du téléphone</b> : appuyer 7 fois sur <i>Numéro de build</i>.</li>
<li><b>Options pour les développeurs</b> : activer <i>Débogage USB</i>.</li>
<li>Brancher le câble, puis <b>accepter l'empreinte RSA</b> sur le téléphone (cocher « Toujours autoriser »).</li>
<li>Xiaomi/Redmi : activer aussi <i>Débogage USB (paramètres de sécurité)</i>, sinon le contrôle souris/clavier est refusé.</li>
</ol>
<h3>Passer en Wi-Fi</h3>
<ul>
<li><b>Méthode simple</b> : brancher en USB, sélectionner l'appareil, cliquer <i>Passer en Wi-Fi</i>, puis débrancher.</li>
<li><b>Android 11+ sans câble</b> : Options développeur › <i>Débogage sans fil</i> › <i>Associer avec un code</i>.
Saisir l'IP:port et le code affichés, cliquer <i>Associer</i>, puis <i>Connecter</i> avec l'IP:port affichée sur l'écran principal du débogage sans fil.</li>
<li>PC et téléphone doivent être sur <b>le même réseau</b>. Les Wi-Fi « invités » isolent souvent les appareils : préférer un partage de connexion ou un routeur dédié.</li>
</ul>
<h3>Raccourcis utiles pendant la démo (fenêtre scrcpy)</h3>
<ul>
<li><b>Alt+F</b> plein écran · <b>Alt+O</b> éteindre l'écran du téléphone (la projection continue) · <b>Alt+Shift+O</b> le rallumer</li>
<li><b>Alt+R</b> rotation · <b>Alt+H</b> accueil · <b>Alt+B</b> retour</li>
</ul>"""


# --------------------------------------------------------------------------- tâches de fond
class _Signals(QObject):
    done = Signal(object)


class Task(QRunnable):
    """Exécute une fonction bloquante (adb) hors du fil de l'interface."""

    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args, self.signals = fn, args, _Signals()

    def run(self):
        try:
            result = self.fn(*self.args)
        except Exception as e:  # noqa: BLE001 — on remonte tout à l'interface
            result = e
        try:
            self.signals.done.emit(result)
        except RuntimeError:  # fenêtre déjà fermée
            pass


# --------------------------------------------------------------------------- fenêtre
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__} — projection Android pour formations")
        icon = core.APP_DIR / "assets" / "hlemi.ico"
        if icon.is_file():
            self.setWindowIcon(QIcon(str(icon)))
        self.resize(980, 680)
        self.settings = QSettings(APP_ID, APP_ID)
        self.pool = QThreadPool.globalInstance()
        self._tasks: set[Task] = set()
        self.sessions: dict[str, QProcess] = {}
        self.rotations: dict[str, dict] = {}
        self._restart: set[str] = set()       # sessions à relancer après arrêt
        self._stopping: set[str] = set()      # arrêts demandés par l'utilisateur   # réglages de rotation d'origine à restaurer
        self.adb = self.scrcpy = None
        self._refreshing = False

        self._build_ui()
        self.detect_tools()

        self.timer = QTimer(self, interval=3000, timeout=self.refresh_devices)
        self.timer.start()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        lay = QVBoxLayout(root)

        # En-tête : logo + nom
        tools = QHBoxLayout()
        logo = core.APP_DIR / "assets" / "hlemi.png"
        if logo.is_file():
            lbl_logo = QLabel()
            lbl_logo.setPixmap(QPixmap(str(logo)).scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            tools.addWidget(lbl_logo)
        lbl_name = QLabel(f"<b style='font-size:15pt;color:#16325C'>{APP_NAME}</b>")
        tools.addWidget(lbl_name)
        tools.addSpacing(16)
        self.lbl_tools = QLabel()
        btn_dir = QPushButton("Choisir le dossier scrcpy…")
        btn_dir.clicked.connect(self.choose_tool_dir)
        self.btn_install = QPushButton("Installer scrcpy")
        self.btn_install.setToolTip("Télécharge la dernière version officielle de scrcpy (adb inclus) depuis GitHub.")
        self.btn_install.clicked.connect(self.install_tools)
        btn_diag = QPushButton("🩺 Diagnostic")
        btn_diag.clicked.connect(self.run_diagnostic)
        btn_help = QPushButton("Préparer le téléphone ?")
        btn_help.clicked.connect(lambda: QMessageBox.information(self, "Aide", HELP_TEXT))
        tools.addWidget(self.lbl_tools, 1)
        tools.addWidget(self.btn_install)
        tools.addWidget(btn_dir)
        tools.addWidget(btn_diag)
        tools.addWidget(btn_help)
        lay.addLayout(tools)

        split = QSplitter()
        lay.addWidget(split, 1)

        # Colonne gauche : appareils + Wi-Fi
        left = QWidget()
        ll = QVBoxLayout(left)
        gb_dev = QGroupBox("Téléphones détectés")
        gl = QVBoxLayout(gb_dev)
        self.lst = QListWidget()
        self.lst.itemSelectionChanged.connect(self._update_buttons)
        self.lst.itemDoubleClicked.connect(lambda _: self.start_mirror())
        gl.addWidget(self.lst)
        row = QHBoxLayout()
        btn_ref = QPushButton("Rafraîchir")
        btn_ref.clicked.connect(lambda: self.refresh_devices(manual=True))
        self.btn_wifi = QPushButton("Passer en Wi-Fi")
        self.btn_wifi.setToolTip("L'appareil USB sélectionné passe en Wi-Fi ; vous pourrez ensuite débrancher le câble.")
        self.btn_wifi.clicked.connect(self.switch_wifi)
        self.btn_disc = QPushButton("Déconnecter (Wi-Fi)")
        self.btn_disc.clicked.connect(self.disconnect_wifi)
        for b in (btn_ref, self.btn_wifi, self.btn_disc):
            row.addWidget(b)
        gl.addLayout(row)
        ll.addWidget(gb_dev, 1)

        gb_wifi = QGroupBox("Connexion sans fil")
        fw = QFormLayout(gb_wifi)
        self.ed_ip = QLineEdit(self.settings.value("last_ip", ""))
        self.ed_ip.setPlaceholderText("192.168.1.42:5555")
        btn_conn = QPushButton("Connecter")
        btn_conn.clicked.connect(self.connect_ip)
        r1 = QHBoxLayout(); r1.addWidget(self.ed_ip); r1.addWidget(btn_conn)
        fw.addRow("IP:port", r1)
        self.ed_pair = QLineEdit(); self.ed_pair.setPlaceholderText("IP:port d'association")
        self.ed_code = QLineEdit(); self.ed_code.setPlaceholderText("code à 6 chiffres"); self.ed_code.setMaxLength(6)
        btn_pair = QPushButton("Associer")
        btn_pair.clicked.connect(self.pair_device)
        r2 = QHBoxLayout(); r2.addWidget(self.ed_pair, 2); r2.addWidget(self.ed_code, 1); r2.addWidget(btn_pair)
        fw.addRow("Android 11+", r2)
        ll.addWidget(gb_wifi)
        split.addWidget(left)

        # Colonne droite : options + actions
        right = QWidget()
        rl = QVBoxLayout(right)
        gb_opt = QGroupBox("Réglages de projection")
        fo = QFormLayout(gb_opt)
        self.cb_preset = QComboBox()
        self.cb_preset.addItem("— Personnalisé —")
        self.cb_preset.addItems(core.PRESETS.keys())
        self.cb_preset.currentTextChanged.connect(self.apply_preset)
        fo.addRow("Profil", self.cb_preset)

        self.chk = {}
        labels = {
            "show_touches": "Afficher les doigts (points blancs)",
            "stay_awake": "Garder le téléphone éveillé (USB)",
            "turn_screen_off": "Éteindre l'écran du téléphone (économie batterie)",
            "fullscreen": "Plein écran",
            "always_on_top": "Toujours au premier plan",
            "audio": "Transférer le son (Android 11+)",
            "read_only": "Lecture seule (pas de contrôle depuis le PC)",
        }
        for key, text in labels.items():
            c = QCheckBox(text)
            self.chk[key] = c
            fo.addRow(c)

        self.cb_size = QComboBox()
        for txt, val in [("Native", 0), ("1920 px", 1920), ("1280 px", 1280), ("1024 px", 1024), ("800 px", 800)]:
            self.cb_size.addItem(txt, val)
        fo.addRow("Taille max", self.cb_size)
        self.cb_rate = QComboBox(); self.cb_rate.addItems(["2M", "4M", "6M", "8M", "12M", "16M"])
        fo.addRow("Débit vidéo", self.cb_rate)
        self.cb_fps = QComboBox()
        for txt, val in [("Sans limite", 0), ("60", 60), ("30", 30), ("15", 15)]:
            self.cb_fps.addItem(txt, val)
        fo.addRow("Images/s max", self.cb_fps)
        self.cb_orient = QComboBox()
        self.cb_orient.addItems(core.ORIENTATIONS.keys())
        self.cb_orient.setToolTip(
            "Faire pivoter le téléphone : l'interface Android passe en paysage (les applis bloquées en portrait restent en portrait).\n"
            "Pivoter seulement l'image : le téléphone ne bouge pas, la vidéo est tournée de 90°.\n"
            "Pendant la projection : Alt+R demande au téléphone de basculer portrait/paysage.")
        fo.addRow("Orientation", self.cb_orient)
        self.ed_title = QLineEdit(); self.ed_title.setPlaceholderText("ex. Démo QField — atelier")
        fo.addRow("Titre de fenêtre", self.ed_title)
        self.chk_rec = QCheckBox("Enregistrer la session en MP4")
        fo.addRow(self.chk_rec)
        rl.addWidget(gb_opt)

        act = QHBoxLayout()
        self.btn_start = QPushButton("▶  Projeter")
        self.btn_start.setMinimumHeight(40)
        f = QFont(); f.setPointSize(11); f.setBold(True); self.btn_start.setFont(f)
        self.btn_start.clicked.connect(self.start_mirror)
        self.btn_stop = QPushButton("■  Arrêter")
        self.btn_stop.setMinimumHeight(40)
        self.btn_stop.clicked.connect(self.stop_mirror)
        act.addWidget(self.btn_start, 2); act.addWidget(self.btn_stop, 1)
        rl.addLayout(act)
        rl.addStretch()
        split.addWidget(right)
        split.setSizes([480, 500])

        # Journal
        self.log_view = QPlainTextEdit(readOnly=True)
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setFixedHeight(150)
        lay.addWidget(QLabel("Journal"))
        lay.addWidget(self.log_view)
        self.setCentralWidget(root)

        self.cb_preset.setCurrentIndex(1)  # profil « Salle de formation » par défaut
        self._update_buttons()

    # ------------------------------------------------------------------ helpers
    def log(self, msg: str):
        for line in str(msg).splitlines() or [""]:
            self.log_view.appendPlainText(f"{datetime.now():%H:%M:%S}  {line}")

    def run_bg(self, fn, *args, then=None):
        t = Task(fn, *args)
        self._tasks.add(t)

        def _done(res):
            self._tasks.discard(t)
            if isinstance(res, Exception):
                self.log(f"Erreur : {res}")
            elif then:
                then(res)
        t.signals.done.connect(_done)
        self.pool.start(t)

    def selected_device(self) -> core.Device | None:
        it = self.lst.currentItem()
        return it.data(256) if it else None

    def _update_buttons(self):
        d = self.selected_device()
        tools_ok = bool(self.adb and self.scrcpy)
        self.btn_start.setEnabled(tools_ok and d is not None and d.ready)
        self.btn_wifi.setEnabled(bool(self.adb) and d is not None and d.ready and not d.is_wifi)
        self.btn_disc.setEnabled(bool(self.adb) and d is not None and d.is_wifi)
        self.btn_stop.setEnabled(d is not None and d.serial in self.sessions)

    # ------------------------------------------------------------------ outils
    def detect_tools(self):
        custom = self.settings.value("tool_dir", "") or None
        self.adb = core.find_tool("adb", custom)
        self.scrcpy = core.find_tool("scrcpy", custom)

        def show(vers):
            va, vs = vers
            ok = "✅" if (self.adb and self.scrcpy) else "❌"
            self.lbl_tools.setText(f"{ok}  adb : {va}   ·   scrcpy : {vs}")
            self.btn_install.setText("Mettre à jour scrcpy" if self.scrcpy else "⬇ Installer scrcpy")
            if not self.scrcpy:
                self.log("scrcpy introuvable → cliquez sur « ⬇ Installer scrcpy » (téléchargement automatique).")
            self._update_buttons()
            self.refresh_devices()

        self.run_bg(lambda: (core.tool_version(self.adb), core.tool_version(self.scrcpy)), then=show)

    def install_tools(self):
        if self.sessions:
            QMessageBox.warning(self, "Mise à jour", "Arrêtez d'abord toutes les projections en cours.")
            return
        self.btn_install.setEnabled(False)
        self.log("Téléchargement de scrcpy depuis GitHub… (quelques Mo, patientez)")

        def done(res):
            self.btn_install.setEnabled(True)
            ok, msg = res
            self.log(("✅ " if ok else "❌ ") + msg)
            if ok:
                self.settings.remove("tool_dir")  # on privilégie la version fraîchement installée
                self.detect_tools()
        self.run_bg(core.install_scrcpy, core.USER_TOOLS, self.adb, then=done)

    def run_diagnostic(self):
        self.log(f"Diagnostic en cours… ({APP_NAME} {__version__})")

        def done(rows):
            report = core.format_report(rows)
            self.log(report)
            box = QMessageBox(self)
            box.setWindowTitle("Diagnostic")
            box.setIcon(QMessageBox.Warning if any(s != core.OK for s, _ in rows) else QMessageBox.Information)
            box.setText(report)
            box.exec()
        self.run_bg(core.diagnose, self.adb, self.scrcpy, then=done)

    def choose_tool_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier contenant scrcpy et adb")
        if d:
            self.settings.setValue("tool_dir", d)
            self.detect_tools()

    # ------------------------------------------------------------------ appareils
    def refresh_devices(self, manual: bool = False):
        if not self.adb:
            if manual:
                self.log("❌ adb introuvable : cliquez sur « Installer scrcpy » (adb est inclus) ou « Choisir le dossier scrcpy… ».")
            return
        if self._refreshing:
            return
        self._refreshing = True

        def fill(res):
            self._refreshing = False
            devices, err = res
            if err:
                self.log(err)
            current = self.selected_device()
            cur_serial = current.serial if current else None
            serials = [d.serial for d in devices]
            if serials == [self.lst.item(i).data(256).serial for i in range(self.lst.count())] and \
               all(self.lst.item(i).text() == devices[i].label + self._live_suffix(devices[i])
                   for i in range(self.lst.count())):
                return  # rien n'a changé : on évite de faire clignoter la liste
            self.lst.clear()
            for d in devices:
                it = QListWidgetItem(d.label + self._live_suffix(d))
                it.setData(256, d)
                self.lst.addItem(it)
                if d.serial == cur_serial:
                    self.lst.setCurrentItem(it)
            if self.lst.currentItem() is None and self.lst.count() == 1:
                self.lst.setCurrentRow(0)
            self._update_buttons()

        self.run_bg(core.list_devices, self.adb, then=fill)

    def _live_suffix(self, d: core.Device) -> str:
        return "  ● EN PROJECTION" if d.serial in self.sessions else ""

    def switch_wifi(self):
        d = self.selected_device()
        if not d:
            return
        self.log(f"Passage en Wi-Fi de {d.serial}…")

        def done(res):
            ok, msg = res
            self.log(msg)
            self.log("✅ Connecté en Wi-Fi : vous pouvez débrancher le câble." if ok else "❌ Échec du passage en Wi-Fi.")
            self.refresh_devices()
        self.run_bg(core.switch_to_wifi, self.adb, d.serial, then=done)

    def connect_ip(self):
        hp = self.ed_ip.text().strip()
        if not hp or not self.adb:
            return
        self.settings.setValue("last_ip", hp)
        self.log(f"Connexion à {hp}…")
        self.run_bg(core.connect, self.adb, hp, then=lambda r: (self.log(r[1]), self.refresh_devices()))

    def pair_device(self):
        hp, code = self.ed_pair.text().strip(), self.ed_code.text().strip()
        if not (hp and code and self.adb):
            QMessageBox.warning(self, "Association", "Renseignez l'IP:port d'association et le code.")
            return

        def done(res):
            ok, msg = res
            self.log(msg)
            if ok:
                self.log("✅ Associé. Saisissez maintenant l'IP:port principale du « Débogage sans fil » puis Connecter.")
                self.ed_ip.setText(hp.split(":")[0] + ":")
                self.ed_ip.setFocus()
        self.run_bg(core.pair, self.adb, hp, code, then=done)

    def disconnect_wifi(self):
        d = self.selected_device()
        if d and d.is_wifi:
            self.run_bg(core.disconnect, self.adb, d.serial, then=lambda r: (self.log(r[1]), self.refresh_devices()))

    # ------------------------------------------------------------------ options
    def apply_preset(self, name: str):
        o = core.PRESETS.get(name)
        if not o:
            return
        for key, c in self.chk.items():
            c.setChecked(getattr(o, key))
        self.cb_size.setCurrentIndex(max(0, self.cb_size.findData(o.max_size)))
        self.cb_rate.setCurrentText(o.bit_rate)
        self.cb_fps.setCurrentIndex(max(0, self.cb_fps.findData(o.max_fps)))
        self.chk_rec.setChecked(name.startswith("Démo enregistrée"))

    def current_options(self) -> core.MirrorOptions | None:
        o = core.MirrorOptions(**{k: c.isChecked() for k, c in self.chk.items()})
        o.max_size = self.cb_size.currentData()
        o.bit_rate = self.cb_rate.currentText()
        o.max_fps = self.cb_fps.currentData()
        o.window_title = self.ed_title.text().strip()
        o.orientation = core.ORIENTATIONS[self.cb_orient.currentText()]
        if self.chk_rec.isChecked():
            default = str(Path.home() / f"demo_{datetime.now():%Y%m%d_%H%M}.mp4")
            path, _ = QFileDialog.getSaveFileName(self, "Enregistrer la démo", default, "Vidéo MP4 (*.mp4)")
            if not path:
                return None
            o.record_path = path
        return o

    # ------------------------------------------------------------------ projection
    def start_mirror(self):
        d = self.selected_device()
        if not d or not d.ready:
            return
        if d.serial in self.sessions:
            if self.sessions[d.serial] is None:
                return  # démarrage en cours
            r = QMessageBox.question(self, "Projection en cours",
                                     "Ce téléphone est déjà projeté.\nRelancer avec les nouveaux réglages ?")
            if r == QMessageBox.Yes:
                self._restart.add(d.serial)
                self.log("Redémarrage de la projection avec les nouveaux réglages…")
                self._stop_process(self.sessions[d.serial])
            return
        o = self.current_options()
        if o is None:
            return
        if d.is_wifi and o.stay_awake:
            self.log("ℹ « Garder éveillé » n'agit qu'en USB : en Wi-Fi, augmentez la mise en veille du téléphone.")
        if o.orientation == "landscape_device":
            self.sessions[d.serial] = None  # réserve le slot pendant la rotation
            def rotated(res, d=d, o=o):
                prev, msg = res
                self.rotations[d.serial] = prev
                self.log(msg)
                self._launch(d, o)
            self.run_bg(core.force_landscape, self.adb, d.serial, then=rotated)
            return
        self._launch(d, o)

    def _launch(self, d: core.Device, o: core.MirrorOptions):
        cmd = core.build_scrcpy_cmd(self.scrcpy, d.serial, o)
        self.log("$ " + " ".join(cmd))

        p = QProcess(self)
        env = p.processEnvironment()
        env.insert("ADB", self.adb)
        p.setProcessEnvironment(env)
        p.setProcessChannelMode(QProcess.MergedChannels)
        buf = {"txt": ""}

        def on_output():
            # scrcpy envoie des morceaux arbitraires : on n'affiche que les lignes complètes
            buf["txt"] += bytes(p.readAllStandardOutput()).decode("utf-8", "replace").replace("\r\n", "\n")
            *lines, buf["txt"] = buf["txt"].split("\n")
            for line in lines:
                if line.strip():
                    self.log(line.rstrip())

        def flush():
            if buf["txt"].strip():
                self.log(buf["txt"].rstrip())
            buf["txt"] = ""
        p.readyReadStandardOutput.connect(on_output)
        p.finished.connect(lambda *_: flush())
        p.finished.connect(lambda code, _st, s=d.serial: self._on_finished(s, code))
        def on_error(err, s=d.serial):
            if err == QProcess.Crashed and (s in self._restart or s in self._stopping):
                return  # arrêt volontaire : pas une erreur
            self.log(f"Erreur processus scrcpy ({s}) : {err}")
            if err == QProcess.FailedToStart:  # « finished » ne sera jamais émis : on nettoie ici
                self._on_finished(s, -1)
        p.errorOccurred.connect(on_error)
        self.sessions[d.serial] = p
        p.start(cmd[0], cmd[1:])
        self.refresh_devices()
        self._update_buttons()

    def _on_finished(self, serial: str, code: int):
        self.sessions.pop(serial, None)
        self._stopping.discard(serial)
        self.log(f"Projection terminée pour {serial} (code {code}).")
        prev = self.rotations.pop(serial, None)
        restart = serial in self._restart
        self._restart.discard(serial)
        # On relance seulement APRÈS la restauration de la rotation, sinon on mémoriserait l'état forcé.
        then = (lambda msg: (self.log(msg), self.start_mirror())) if restart else self.log
        if prev is not None:
            self.run_bg(core.restore_rotation, self.adb, serial, prev, then=then)
        elif restart:
            QTimer.singleShot(300, self.start_mirror)
        self.refresh_devices()
        self._update_buttons()

    def stop_mirror(self):
        d = self.selected_device()
        p = self.sessions.get(d.serial) if d else None
        if p:
            self._stopping.add(d.serial)
            self._stop_process(p)

    def _stop_process(self, p: QProcess):
        """Arrêt propre, puis forcé après 3 s (sous Windows, scrcpy ignore parfois la demande de fermeture)."""
        p.terminate()
        QTimer.singleShot(3000, lambda: p.kill() if p.state() != QProcess.NotRunning else None)

    def closeEvent(self, e):
        for p in list(self.sessions.values()):
            if p:
                p.terminate()
                p.waitForFinished(2000)
        for serial, prev in list(self.rotations.items()):  # restauration synchrone avant de quitter
            core.restore_rotation(self.adb, serial, prev)
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
