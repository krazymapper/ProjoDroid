from hlemi import core

ADB_OUT = """List of devices attached
R58M12ABCDE            device usb:1-1 product:a51 model:SM_A515F device:a51 transport_id:1
192.168.1.42:5555      device product:redwood model:2201116SG device:redwood transport_id:3
0123456789             unauthorized usb:1-2 transport_id:4
adb-XYZ._adb-tls-connect._tcp  device product:x model:Pixel_7 transport_id:5
"""


def test_parse_devices():
    ds = core.parse_devices(ADB_OUT)
    assert [d.serial for d in ds] == ["R58M12ABCDE", "192.168.1.42:5555", "0123456789", "adb-XYZ._adb-tls-connect._tcp"]
    assert ds[0].model == "SM_A515F" and not ds[0].is_wifi and ds[0].ready
    assert ds[1].is_wifi and ds[3].is_wifi
    assert not ds[2].ready and "autoriser" in ds[2].label


def test_parse_ip():
    assert core.parse_wlan_ip("    inet 192.168.1.42/24 brd 192.168.1.255 scope global wlan0") == "192.168.1.42"
    assert core.parse_wlan_ip("192.168.1.0/24 dev wlan0 proto kernel scope link src 10.0.0.7") == "10.0.0.7"
    assert core.parse_wlan_ip("") is None


def test_build_cmd_preset_salle():
    cmd = core.build_scrcpy_cmd("scrcpy", "ABC", core.PRESETS["Salle de formation (projecteur)"])
    assert cmd[:2] == ["scrcpy", "--serial=ABC"]
    for flag in ["--show-touches", "--stay-awake", "--fullscreen", "--max-size=1920", "-b8M", "--max-fps=60"]:
        assert flag in cmd
    assert "--no-audio" not in cmd


def test_build_cmd_options():
    o = core.MirrorOptions(show_touches=False, stay_awake=False, audio=False, read_only=True,
                           window_title="Démo QField", record_path="/tmp/a.mp4", bit_rate="")
    cmd = core.build_scrcpy_cmd("scrcpy", "1.2.3.4:5555", o)
    assert cmd == ["scrcpy", "--serial=1.2.3.4:5555", "--no-audio", "--no-control",
                   "--window-title=Démo QField", "--record=/tmp/a.mp4"]


ASSETS = [{"name": n} for n in ["scrcpy-server-v5.0.1", "scrcpy-win32-v5.0.1.zip", "scrcpy-win64-v5.0.1.zip",
                                "scrcpy-linux-x86_64-v5.0.1.tar.gz", "scrcpy-macos-aarch64-v5.0.1.tar.gz"]]


def test_pick_asset():
    assert core.pick_asset(ASSETS, "win32", "AMD64")["name"] == "scrcpy-win64-v5.0.1.zip"
    assert core.pick_asset(ASSETS, "linux", "x86_64")["name"] == "scrcpy-linux-x86_64-v5.0.1.tar.gz"
    assert core.pick_asset(ASSETS, "linux", "aarch64") is None


def test_diagnose_without_tools():
    rows = core.diagnose(None, None)
    assert [s for s, _ in rows] == [core.KO, core.KO]


def test_install_scrcpy_offline(tmp_path, monkeypatch):
    """Simule GitHub : vérifie le choix de l'archive et l'extraction dans tools/."""
    import io, json, zipfile, urllib.request
    src = tmp_path / "scrcpy-win64-v9.zip"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("scrcpy-win64-v9/scrcpy.exe", "x")
        z.writestr("scrcpy-win64-v9/adb.exe", "x")
    rel = {"tag_name": "v9", "assets": [{"name": src.name, "size": 10, "browser_download_url": "u"}]}
    monkeypatch.setattr(core.sys, "platform", "win32")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(rel).encode()))
    monkeypatch.setattr(urllib.request, "urlretrieve", lambda url, dst: __import__("shutil").copy(src, dst))
    monkeypatch.setattr("platform.machine", lambda: "AMD64")
    dest = tmp_path / "tools"
    ok, msg = core.install_scrcpy(dest)
    assert ok, msg
    assert (dest / "scrcpy-win64-v9" / "scrcpy.exe").is_file()
    # 2e clic : même version déjà présente -> aucun écrasement (cause du « Permission denied » sous Windows)
    monkeypatch.setattr(urllib.request, "urlretrieve", lambda *a: (_ for _ in ()).throw(AssertionError("retéléchargé")))
    ok, msg = core.install_scrcpy(dest)
    assert ok and "déjà installé" in msg


def test_switch_to_wifi_retries_after_auth_failure(monkeypatch):
    """Régression : la 1re connexion après `adb tcpip` échoue (auth), la 2e réussit."""
    calls = {"n": 0}
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr(core, "run", lambda cmd, timeout=15: (0, "inet 192.168.170.91/24" if "wlan0" in cmd else "restarting"))

    def fake_connect(adb, target):
        calls["n"] += 1
        return calls["n"] >= 2, ("connected to " if calls["n"] >= 2 else "failed to authenticate to ") + target
    monkeypatch.setattr(core, "connect", fake_connect)
    monkeypatch.setattr(core, "list_devices", lambda adb: (
        [core.Device("192.168.170.91:5555", "device")] if calls["n"] >= 2 else [], ""))
    ok, log = core.switch_to_wifi("adb", "SERIAL")
    assert ok and "tentative 2" in log


def test_orientation_flags():
    base = dict(show_touches=False, stay_awake=False, bit_rate="")
    cmd = lambda o: core.build_scrcpy_cmd("s", "X", core.MirrorOptions(orientation=o, **base))
    assert cmd("auto") == ["s", "--serial=X"]
    assert cmd("rotate90")[-1] == "--capture-orientation=@90"
    assert cmd("portrait_lock")[-1] == "--capture-orientation=@0"
    assert cmd("landscape_device") == ["s", "--serial=X"]   # géré par adb, pas par scrcpy


def test_force_and_restore_landscape(monkeypatch):
    sent = []
    def fake_run(cmd, timeout=15):
        sent.append(cmd[3:])
        if cmd[4:6] == ["settings", "get"]:
            return 0, {"accelerometer_rotation": "1", "user_rotation": "0"}[cmd[-1]]
        return 0, ""
    monkeypatch.setattr(core, "run", fake_run)
    prev, _ = core.force_landscape("adb", "X")
    assert prev == {"accelerometer_rotation": "1", "user_rotation": "0"}
    assert ["shell", "settings", "put", "system", "user_rotation", "1"] in sent
    sent.clear()
    core.restore_rotation("adb", "X", prev)
    assert sent == [["shell", "settings", "put", "system", "user_rotation", "0"],
                    ["shell", "settings", "put", "system", "accelerometer_rotation", "1"]]


def test_find_tool_prefers_newest(tmp_path, monkeypatch):
    for v in ("v5.0.1", "v5.10.0", "v5.9.2"):
        d = tmp_path / f"scrcpy-win64-{v}"; d.mkdir()
        (d / f"scrcpy{core.EXE}").write_text("x")
    monkeypatch.setattr(core, "USER_TOOLS", tmp_path)
    monkeypatch.setattr(core, "BUNDLED_TOOLS", tmp_path / "absent")
    assert "v5.10.0" in core.find_tool("scrcpy")
