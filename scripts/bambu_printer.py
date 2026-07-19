#!/usr/bin/env python3
"""
Bambu Lab X1 Carbon — LAN connection helper.

Reads credentials from a .env file (searched upward from this script) and
exposes three subcommands over the printer's local APIs:

    status      Live job status via MQTT (port 8883, TLS)
    camera      Grab one still from the RTSP camera stream (port 322, TLS)
    timelapse   Download the newest /timelapse video via FTPS (port 990,
                implicit TLS) and extract its final frame

Requires: paho-mqtt (pip), and ffmpeg on PATH (for camera/timelapse).

Examples:
    python3 bambu_printer.py status
    python3 bambu_printer.py camera out.jpg
    python3 bambu_printer.py timelapse last_frame.jpg
"""
import ftplib, json, os, ssl, subprocess, sys, time

# ---------------------------------------------------------------- env loading
def load_env():
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):                       # search this dir + up to 5 parents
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

# ------------------------------------------------------------------- MQTT status
STAGE = {-1: "idle", 0: "printing", 1: "auto bed level", 2: "heatbed preheat",
         4: "changing filament", 7: "heating hotend", 8: "calibrating extrusion",
         9: "scanning bed", 10: "inspecting first layer", 13: "homing",
         14: "cleaning nozzle", 16: "paused (user)"}

def cmd_status():
    import paho.mqtt.client as mqtt
    latest, done = {}, {"ok": False}

    def on_connect(c, u, f, rc, *a):
        c.subscribe(f"device/{SN}/report")
        c.publish(f"device/{SN}/request",
                  json.dumps({"pushing": {"sequence_id": "0", "command": "pushall"}}))

    def on_message(c, u, m):
        try: d = json.loads(m.payload)
        except Exception: return
        p = d.get("print")
        if isinstance(p, dict):
            latest.update(p)
            if {"mc_percent", "gcode_state", "layer_num"} & set(p):
                done["ok"] = True

    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except (AttributeError, TypeError):
        c = mqtt.Client()
    c.username_pw_set(USER, PW)
    c.tls_set(cert_reqs=ssl.CERT_NONE); c.tls_insecure_set(True)
    c.on_connect = on_connect; c.on_message = on_message
    c.connect(HOST, 8883, 30); c.loop_start()
    t = time.time() + 15
    while time.time() < t and not done["ok"]:
        time.sleep(0.3)
    time.sleep(1.0); c.loop_stop(); c.disconnect()
    if not latest:
        sys.exit("NO REPORT (connected but no data)")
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
    hms = g("hms", [])
    print(f"HMS         : {'none' if not hms else hms}")

# ------------------------------------------------------------------- RTSP camera
def cmd_camera(out="printer_frame.jpg"):
    url = f"rtsps://{USER}:{PW}@{HOST}:322/streaming/live/1"
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-rtsp_transport", "tcp", "-i", url,
                        "-frames:v", "1", "-q:v", "2", out])
    if r.returncode == 0 and os.path.exists(out):
        print(f"camera frame -> {out}")
    else:
        sys.exit("camera capture failed")

# ---------------------------------------------------------------- FTPS timelapse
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

def cmd_timelapse(out="last_frame.jpg", keep_video=False):
    ftp = _ftps()
    rows = []
    ftp.retrlines("LIST /timelapse", rows.append)
    vids = [r.split(None, 8)[-1] for r in rows if r.rsplit(".", 1)[-1].lower() in ("mp4", "avi")]
    if not vids:
        ftp.quit(); sys.exit("no timelapse videos found")
    newest = sorted(vids)[-1]            # names embed the timestamp -> lexical = chronological
    vid = os.path.join(os.path.dirname(os.path.abspath(out)) or ".", "latest_timelapse.mp4")
    with open(vid, "wb") as f:
        ftp.retrbinary(f"RETR /timelapse/{newest}", f.write, blocksize=32768)
    ftp.quit()
    print(f"downloaded {newest}")
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-sseof", "-3", "-i", vid, "-update", "1", "-q:v", "2", out])
    if not keep_video:
        try: os.remove(vid)
        except OSError: pass
    if r.returncode == 0 and os.path.exists(out):
        print(f"last frame -> {out}")
    else:
        sys.exit("frame extraction failed")

# ---------------------------------------------------------------------- dispatch
if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    arg = sys.argv[2] if len(sys.argv) > 2 else None
    if cmd == "status":
        cmd_status()
    elif cmd == "camera":
        cmd_camera(arg or "printer_frame.jpg")
    elif cmd == "timelapse":
        cmd_timelapse(arg or "last_frame.jpg")
    else:
        sys.exit(f"unknown command {cmd!r} (use: status | camera | timelapse)")
