#!/usr/bin/env python3
"""
Bambu Lab X1 Carbon — full LAN print-pipeline helper (one tool, many subcommands).

Reads credentials from a .env (searched upward from this file) so nothing secret is
hard-coded. This is the committed, replicable version of the loop we use to print the
Billconch baseplates headlessly (see ../PRINT-SETTINGS.md for the recipe).

Subcommands:
  status                              live job status (MQTT 8883/TLS)
  camera [OUT]                        grab one RTSP still (322/TLS, needs ffmpeg)
  timelapse [OUT]                     newest /timelapse video -> last frame (FTPS 990)
  upload LOCAL [REMOTE]               FTPS-upload a sliced .gcode.3mf to the printer
  slice INPUT.3mf OUTPUT.gcode.3mf --plate N
                                      headless Bambu Studio CLI slice
  print FILE.gcode.3mf --plate N --tray M
                                      start a print already on the printer (MQTT project_file)
  pause                               pause the running print
  resume                              resume a paused print (e.g. after magnet insertion)
  stop                                cancel the running print
  watch [--pause-at N] [--out PREFIX] [--timeout S]
                                      poll status; optionally auto-pause at a layer;
                                      capture a frame at pause and at completion

Requires: paho-mqtt (pip install --user paho-mqtt), ffmpeg on PATH, and (for `slice`)
BambuStudio.app. .env keys: BAMBU_HOST, BAMBU_SERIAL, BAMBU_USER, BAMBU_ACCESS_CODE.
Optional .env: BAMBU_STUDIO_BIN, BAMBU_BED_TYPE (default textured_plate).
"""
import argparse, ftplib, json, os, ssl, subprocess, sys, time

# ---------------------------------------------------------------- env / config
def load_env():
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):                       # this dir + up to 5 parents
        p = os.path.join(d, ".env")
        if os.path.exists(p):
            env = {}
            for line in open(p):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
            return env
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    sys.exit("ERROR: .env not found (need BAMBU_HOST/SERIAL/USER/ACCESS_CODE)")

E = load_env()
HOST = E["BAMBU_HOST"]; SN = E["BAMBU_SERIAL"]
USER = E.get("BAMBU_USER", "bblp"); PW = E["BAMBU_ACCESS_CODE"]
BED_TYPE = E.get("BAMBU_BED_TYPE", "textured_plate")
STUDIO = E.get("BAMBU_STUDIO_BIN", "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio")

REQ = f"device/{SN}/request"
REP = f"device/{SN}/report"

# ------------------------------------------------------------------ MQTT plumbing
def _client():
    import paho.mqtt.client as mqtt
    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except (AttributeError, TypeError):
        c = mqtt.Client()
    c.username_pw_set(USER, PW)
    c.tls_set(cert_reqs=ssl.CERT_NONE); c.tls_insecure_set(True)
    return c

def _report(need=("gcode_state",), timeout=15):
    """Connect, pushall, return the merged latest 'print' report dict."""
    latest, done = {}, {"ok": False}
    def on_connect(c, u, f, rc, *a):
        c.subscribe(REP)
        c.publish(REQ, json.dumps({"pushing": {"command": "pushall"}}))
    def on_message(c, u, m):
        try: p = json.loads(m.payload).get("print")
        except Exception: return
        if isinstance(p, dict):
            latest.update(p)
            if set(need) & set(p): done["ok"] = True
    c = _client(); c.on_connect = on_connect; c.on_message = on_message
    c.connect(HOST, 8883, 30); c.loop_start()
    t = time.time() + timeout
    while time.time() < t and not done["ok"]:
        time.sleep(0.3)
    time.sleep(0.8); c.loop_stop(); c.disconnect()
    return latest

def _send(payload, note=""):
    """Publish a single command payload."""
    c = _client(); c.connect(HOST, 8883, 30); c.loop_start(); time.sleep(1.2)
    c.publish(REQ, json.dumps(payload)); time.sleep(1.0)
    c.loop_stop(); c.disconnect()
    if note: print(note)

# --------------------------------------------------------------------- FTPS
class ImplicitFTP_TLS(ftplib.FTP_TLS):
    """Implicit FTPS (port 990) + reuse control TLS session on the data channel."""
    def __init__(self, *a, **k): super().__init__(*a, **k); self._sock = None
    @property
    def sock(self): return self._sock
    @sock.setter
    def sock(self, v):
        if v is not None and not isinstance(v, ssl.SSLSocket):
            v = self.context.wrap_socket(v)
        self._sock = v
    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host,
                                            session=self.sock.session)
        return conn, size

def _ftps():
    ftp = ImplicitFTP_TLS(context=ssl._create_unverified_context())
    ftp.connect(HOST, 990, timeout=20); ftp.login(USER, PW); ftp.prot_p()
    return ftp

# --------------------------------------------------------------------- camera
def _grab(out):
    url = f"rtsps://{USER}:{PW}@{HOST}:322/streaming/live/1"
    try:
        r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                            "-rtsp_transport", "tcp", "-i", url,
                            "-frames:v", "1", "-q:v", "2", out], timeout=45)
        return r.returncode == 0 and os.path.exists(out)
    except Exception:
        return False

# ------------------------------------------------------------------ subcommands
STAGE = {-1: "idle", 0: "printing", 1: "auto bed level", 2: "heatbed preheat",
         4: "changing filament", 7: "heating hotend", 8: "calibrating extrusion",
         9: "scanning bed", 10: "inspecting first layer", 13: "homing",
         14: "cleaning nozzle", 16: "paused (user)"}

def cmd_status(a):
    latest = _report(need=("mc_percent", "gcode_state", "layer_num"))
    if not latest: sys.exit("NO REPORT (connected but no data)")
    g = lambda k, d="—": latest.get(k, d)
    print(f"State       : {g('gcode_state')}")
    print(f"Stage       : {STAGE.get(g('stg_cur'), g('stg_cur'))}")
    print(f"File        : {g('gcode_file') or g('subtask_name')}")
    print(f"Progress    : {g('mc_percent')}%")
    print(f"Layer       : {g('layer_num')} / {g('total_layer_num')}")
    print(f"Time left   : {g('mc_remaining_time')} min")
    print(f"Nozzle      : {g('nozzle_temper')}°C -> {g('nozzle_target_temper')}°C")
    print(f"Bed         : {g('bed_temper')}°C -> {g('bed_target_temper')}°C")
    print(f"Print error : {g('print_error')}")
    print(f"HMS         : {'none' if not g('hms', []) else g('hms')}")

def cmd_camera(a):
    out = a.out or "printer_frame.jpg"
    if _grab(out):
        print(f"camera frame -> {out}")
    else:
        sys.exit("camera capture failed")

def cmd_timelapse(a):
    out = a.out or "last_frame.jpg"
    ftp = _ftps(); rows = []
    ftp.retrlines("LIST /timelapse", rows.append)
    vids = [r.split(None, 8)[-1] for r in rows if r.rsplit(".", 1)[-1].lower() in ("mp4", "avi")]
    if not vids: ftp.quit(); sys.exit("no timelapse videos found")
    newest = sorted(vids)[-1]              # filenames embed timestamp -> lexical = chronological
    vid = os.path.join(os.path.dirname(os.path.abspath(out)) or ".", "latest_timelapse.mp4")
    with open(vid, "wb") as f:
        ftp.retrbinary(f"RETR /timelapse/{newest}", f.write, blocksize=32768)
    ftp.quit(); print(f"downloaded {newest}")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-sseof", "-3", "-i", vid, "-update", "1", "-q:v", "2", out])
    try: os.remove(vid)
    except OSError: pass
    print(f"last frame -> {out}" if os.path.exists(out) else "frame extraction failed")

def cmd_upload(a):
    remote = a.remote or ("/" + os.path.basename(a.local))
    ftp = _ftps()
    with open(a.local, "rb") as f:
        ftp.storbinary(f"STOR {remote}", f, blocksize=32768)
    size = ftp.size(remote); ftp.quit()
    print(f"uploaded {os.path.getsize(a.local)} bytes -> {remote} (remote size {size})")

def cmd_slice(a):
    out_abs = os.path.abspath(a.output)
    outdir, outname = os.path.dirname(out_abs), os.path.basename(out_abs)
    # NOTE: BambuStudio --outputdir '.' fails; always pass an absolute dir.
    r = subprocess.run([STUDIO, "--slice", str(a.plate), "--outputdir", outdir,
                        "--export-3mf", outname, os.path.abspath(a.input)],
                       capture_output=True, text=True)
    if not os.path.exists(out_abs):
        sys.stderr.write(r.stdout[-2000:] + r.stderr[-2000:])
        sys.exit(f"slice failed for plate {a.plate}")
    print(f"sliced plate {a.plate} -> {out_abs}")

def cmd_print(a):
    fname = os.path.basename(a.file)
    cmd = {"print": {
        "command": "project_file", "param": f"Metadata/plate_{a.plate}.gcode",
        "url": f"file:///sdcard/{fname}", "bed_type": BED_TYPE,
        "use_ams": True, "ams_mapping": [a.tray],
        "bed_leveling": True, "flow_cali": False, "vibration_cali": True,
        "layer_inspect": True, "timelapse": True,
        "subtask_name": fname[:-10] if fname.endswith(".gcode.3mf") else fname,
        "sequence_id": str(int(time.time()) % 100000),
        "profile_id": "0", "project_id": "0", "subtask_id": "0", "task_id": "0"}}
    _send(cmd, note=f"print start published: {fname} (plate {a.plate}, AMS tray {a.tray})")
    time.sleep(4)
    st = _report().get("gcode_state")
    print(f"state now: {st}")

def cmd_pause(a):  _send({"print": {"command": "pause",  "sequence_id": "0"}}, "pause sent")
def cmd_resume(a): _send({"print": {"command": "resume", "sequence_id": "0"}}, "resume sent")
def cmd_stop(a):   _send({"print": {"command": "stop",   "sequence_id": "0"}}, "stop sent")

def cmd_watch(a):
    """Poll status; optionally auto-pause at a layer; grab frames at pause/finish."""
    latest = {}
    def on_connect(c, u, f, rc, *x): c.subscribe(REP)
    def on_message(c, u, m):
        try: p = json.loads(m.payload).get("print")
        except Exception: return
        if isinstance(p, dict): latest.update(p)
    c = _client(); c.on_connect = on_connect; c.on_message = on_message
    c.connect(HOST, 8883, 30); c.loop_start()
    paused_by_us = False; deadline = time.time() + a.timeout
    while time.time() < deadline:
        c.publish(REQ, json.dumps({"pushing": {"command": "pushall"}}))
        time.sleep(a.interval)
        ln = latest.get("layer_num") or 0; st = latest.get("gcode_state")
        print(f"layer={ln}/{latest.get('total_layer_num')} pct={latest.get('mc_percent')} state={st}")
        if a.pause_at and not paused_by_us and st == "RUNNING" and ln >= a.pause_at:
            c.publish(REQ, json.dumps({"print": {"command": "pause", "sequence_id": "0"}}))
            paused_by_us = True; print(f">> auto-pause sent at layer {ln}")
        if st == "PAUSE":
            time.sleep(4); _grab(f"{a.out}_pause.jpg")
            print(f">> PAUSED at layer {ln} — frame -> {a.out}_pause.jpg"); break
        if st in ("FINISH", "FAILED"):
            time.sleep(4); _grab(f"{a.out}_final.jpg")
            print(f">> {st} at layer {ln} — frame -> {a.out}_final.jpg"); break
    c.loop_stop(); c.disconnect()

# ---------------------------------------------------------------------- CLI
def main():
    p = argparse.ArgumentParser(description="Bambu X1C LAN print-pipeline helper")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sp = sub.add_parser("camera"); sp.add_argument("out", nargs="?"); sp.set_defaults(fn=cmd_camera)
    sp = sub.add_parser("timelapse"); sp.add_argument("out", nargs="?"); sp.set_defaults(fn=cmd_timelapse)
    sp = sub.add_parser("upload"); sp.add_argument("local"); sp.add_argument("remote", nargs="?"); sp.set_defaults(fn=cmd_upload)
    sp = sub.add_parser("slice"); sp.add_argument("input"); sp.add_argument("output"); sp.add_argument("--plate", type=int, default=1); sp.set_defaults(fn=cmd_slice)
    sp = sub.add_parser("print"); sp.add_argument("file"); sp.add_argument("--plate", type=int, default=1); sp.add_argument("--tray", type=int, default=0); sp.set_defaults(fn=cmd_print)
    sub.add_parser("pause").set_defaults(fn=cmd_pause)
    sub.add_parser("resume").set_defaults(fn=cmd_resume)
    sub.add_parser("stop").set_defaults(fn=cmd_stop)
    sp = sub.add_parser("watch")
    sp.add_argument("--pause-at", type=int, default=0, dest="pause_at")
    sp.add_argument("--out", default="watch"); sp.add_argument("--interval", type=int, default=8)
    sp.add_argument("--timeout", type=int, default=9000); sp.set_defaults(fn=cmd_watch)
    a = p.parse_args(); a.fn(a)

if __name__ == "__main__":
    main()
