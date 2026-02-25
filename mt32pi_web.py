#!/usr/bin/env python3
"""
mt32-pi Web Control Panel
Sends UDP MIDI commands to mt32-pi over the network.
Run this on any machine on the same network as your mt32-pi.

Usage: python3 mt32pi_web.py [mt32-pi-ip]
Then open http://localhost:8032 in your browser.
"""

import socket
import json
import sys
import time
import threading
import ftplib
import struct
import os
import glob as globmod
from collections import deque
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

MT32_PI_IP = sys.argv[1] if len(sys.argv) > 1 else None
MT32_PI_PORT = 1999
WEB_PORT = 8032

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

# Activity log - ring buffer of recent MIDI events
activity_log = deque(maxlen=200)
activity_lock = threading.Lock()
log_counter = 0

# SoundFont names discovered from the Pi
soundfont_names = []
rom_files = []

NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

GM_INSTRUMENT_NAMES = [
    'Acoustic Grand Piano','Bright Acoustic Piano','Electric Grand Piano','Honky-tonk Piano',
    'Electric Piano 1','Electric Piano 2','Harpsichord','Clavinet',
    'Celesta','Glockenspiel','Music Box','Vibraphone','Marimba','Xylophone','Tubular Bells','Dulcimer',
    'Drawbar Organ','Percussive Organ','Rock Organ','Church Organ',
    'Reed Organ','Accordion','Harmonica','Tango Accordion',
    'Nylon Guitar','Steel Guitar','Jazz Electric Guitar','Clean Electric Guitar',
    'Muted Electric Guitar','Overdriven Guitar','Distortion Guitar','Guitar Harmonics',
    'Acoustic Bass','Finger Electric Bass','Pick Electric Bass','Fretless Bass',
    'Slap Bass 1','Slap Bass 2','Synth Bass 1','Synth Bass 2',
    'Violin','Viola','Cello','Contrabass','Tremolo Strings','Pizzicato Strings','Orchestral Harp','Timpani',
    'String Ensemble 1','String Ensemble 2','Synth Strings 1','Synth Strings 2',
    'Choir Aahs','Voice Oohs','Synth Choir','Orchestra Hit',
    'Trumpet','Trombone','Tuba','Muted Trumpet','French Horn','Brass Section','Synth Brass 1','Synth Brass 2',
    'Soprano Sax','Alto Sax','Tenor Sax','Baritone Sax','Oboe','English Horn','Bassoon','Clarinet',
    'Piccolo','Flute','Recorder','Pan Flute','Blown Bottle','Shakuhachi','Whistle','Ocarina',
    'Lead 1 (Square)','Lead 2 (Sawtooth)','Lead 3 (Calliope)','Lead 4 (Chiff)',
    'Lead 5 (Charang)','Lead 6 (Voice)','Lead 7 (Fifths)','Lead 8 (Bass+Lead)',
    'Pad 1 (New Age)','Pad 2 (Warm)','Pad 3 (Polysynth)','Pad 4 (Choir)',
    'Pad 5 (Bowed)','Pad 6 (Metallic)','Pad 7 (Halo)','Pad 8 (Sweep)',
    'FX 1 (Rain)','FX 2 (Soundtrack)','FX 3 (Crystal)','FX 4 (Atmosphere)',
    'FX 5 (Brightness)','FX 6 (Goblins)','FX 7 (Echoes)','FX 8 (Sci-Fi)',
    'Sitar','Banjo','Shamisen','Koto','Kalimba','Bagpipe','Fiddle','Shanai',
    'Tinkle Bell','Agogo','Steel Drums','Woodblock','Taiko Drum','Melodic Tom','Synth Drum','Reverse Cymbal',
    'Guitar Fret Noise','Breath Noise','Seashore','Bird Tweet','Telephone Ring','Helicopter','Applause','Gunshot',
]

MT32_INSTRUMENT_NAMES = [
    'AcouPiano1','AcouPiano2','AcouPiano3','ElecPiano1','ElecPiano2','ElecPiano3','Honkytonk','Elec Org 1',
    'Elec Org 2','Church Org1','Church Org2','Church Org3','Accordion','Harpsi 1','Harpsi 2','Harpsi 3',
    'Clavi 1','Clavi 2','Clavi 3','Celesta 1','Celesta 2','Syn Brass1','Syn Brass2','Syn Brass3',
    'Syn Brass4','Syn Bass 1','Syn Bass 2','Syn Bass 3','Syn Bass 4','Fantasy','Harmo Pan','Chorale',
    'Glasses','Soundtrack','Atmosphere','Warm Bell','Funny Vox','Echo Bell','Ice Rain','Oboe 2001',
    'Echo Pan','Dr. Solo','Schooldaze','Bellsinger','Square Wave','Str Sect 1','Str Sect 2','Str Sect 3',
    'Pizzicato','Violin 1','Violin 2','Cello 1','Cello 2','Contrabass','Harp 1','Harp 2',
    'Guitar 1','Guitar 2','Elec Gtr 1','Elec Gtr 2','Sitar','Acou Bass1','Acou Bass2','Elec Bass1',
    'Elec Bass2','Slap Bass1','Slap Bass2','Fretless 1','Fretless 2','Flute 1','Flute 2','Piccolo 1',
    'Piccolo 2','Recorder','Pan Pipes','Sax 1','Sax 2','Sax 3','Sax 4','Clarinet 1',
    'Clarinet 2','Oboe','Engl Horn','Bassoon','Harmonica','Trumpet 1','Trumpet 2','Trombone 1',
    'Trombone 2','Fr Horn 1','Fr Horn 2','Tuba','Brs Sect 1','Brs Sect 2','Vibe 1','Vibe 2',
    'Syn Malet1','WindBell','Glock','Tube Bell','Xylophone','Marimba','Koto','Sho',
    'Shakuhachi','Whistle 1','Whistle 2','BottleBlow','BreathPipe','Timpani','MelodicTom','Deep Snare',
    'Elec Perc1','Elec Perc2','Taiko','Taiko Rim','Cymbal','Castanets','Triangle','Orche Hit',
    'Telephone','Bird Tweet','OneNoteJam','WaterBells','JungleTune','Nails on Chalkboard','Baby Breath','Ghost',
]

active_synth_mode = 0  # 0=MT-32, 1=SoundFont


def midi_note_name(note):
    return f"{NOTE_NAMES[note % 12]}{note // 12 - 1}"


def log_activity(category, description, channel=None, raw_hex=None):
    global log_counter
    with activity_lock:
        log_counter += 1
        entry = {
            "id": log_counter,
            "ts": time.time(),
            "time": time.strftime("%H:%M:%S"),
            "cat": category,
            "desc": description,
            "ch": channel,
            "hex": raw_hex,
        }
        activity_log.append(entry)


def send_midi(data: bytes):
    if not MT32_PI_IP:
        return
    sock.sendto(data, (MT32_PI_IP, MT32_PI_PORT))


# --- MIDI File Parser ---

def read_varlen(data, offset):
    """Read a MIDI variable-length quantity."""
    value = 0
    while True:
        b = data[offset]
        offset += 1
        value = (value << 7) | (b & 0x7F)
        if not (b & 0x80):
            break
    return value, offset


def parse_midi_file(filepath):
    """Parse a Standard MIDI File into a list of timed events."""
    with open(filepath, 'rb') as f:
        data = f.read()

    # Header chunk
    if data[:4] != b'MThd':
        raise ValueError("Not a MIDI file")
    header_len = struct.unpack('>I', data[4:8])[0]
    fmt, ntrks, ticks_per_beat = struct.unpack('>HHH', data[8:14])

    offset = 8 + header_len
    tracks = []

    for _ in range(ntrks):
        if data[offset:offset+4] != b'MTrk':
            break
        track_len = struct.unpack('>I', data[offset+4:offset+8])[0]
        track_data = data[offset+8:offset+8+track_len]
        offset += 8 + track_len

        events = []
        pos = 0
        running_status = 0

        while pos < len(track_data):
            delta, pos = read_varlen(track_data, pos)
            if pos >= len(track_data):
                break

            status = track_data[pos]

            if status == 0xFF:  # Meta event
                pos += 1
                meta_type = track_data[pos]
                pos += 1
                length, pos = read_varlen(track_data, pos)
                meta_data = track_data[pos:pos+length]
                pos += length
                events.append((delta, 'meta', meta_type, meta_data))

            elif status == 0xF0 or status == 0xF7:  # SysEx
                pos += 1
                length, pos = read_varlen(track_data, pos)
                sysex_data = bytes([status]) + track_data[pos:pos+length]
                pos += length
                events.append((delta, 'sysex', 0, sysex_data))

            elif status & 0x80:  # New status byte
                running_status = status
                pos += 1
                msg_type = status & 0xF0
                if msg_type == 0xC0 or msg_type == 0xD0:  # 1 data byte
                    msg = bytes([status, track_data[pos]])
                    pos += 1
                else:  # 2 data bytes
                    msg = bytes([status, track_data[pos], track_data[pos+1]])
                    pos += 2
                events.append((delta, 'midi', 0, msg))

            else:  # Running status
                msg_type = running_status & 0xF0
                if msg_type == 0xC0 or msg_type == 0xD0:
                    msg = bytes([running_status, track_data[pos]])
                    pos += 1
                else:
                    msg = bytes([running_status, track_data[pos], track_data[pos+1]])
                    pos += 2
                events.append((delta, 'midi', 0, msg))

        tracks.append(events)

    # Merge all tracks into a single timeline with absolute ticks
    merged = []
    for track in tracks:
        abs_tick = 0
        for delta, etype, meta_type, edata in track:
            abs_tick += delta
            merged.append((abs_tick, etype, meta_type, edata))

    merged.sort(key=lambda e: e[0])
    return merged, ticks_per_beat


def get_midi_duration(events, ticks_per_beat):
    """Estimate MIDI file duration in seconds."""
    tempo = 500000  # default 120 BPM
    total_seconds = 0.0
    last_tick = 0
    for abs_tick, etype, meta_type, edata in events:
        delta_ticks = abs_tick - last_tick
        if delta_ticks > 0:
            total_seconds += (delta_ticks / ticks_per_beat) * (tempo / 1_000_000)
        last_tick = abs_tick
        if etype == 'meta' and meta_type == 0x51 and len(edata) == 3:
            tempo = (edata[0] << 16) | (edata[1] << 8) | edata[2]
    return total_seconds


# --- MIDI Player Engine ---

MIDI_DIR = os.environ.get('MIDI_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'midi'))

player_state = {
    "status": "stopped",  # stopped, playing, paused
    "track": None,
    "track_name": None,
    "position": 0.0,
    "duration": 0.0,
    "playlist": [],
}
player_lock = threading.Lock()
player_stop_event = threading.Event()
player_pause_event = threading.Event()
player_pause_event.set()  # Not paused initially


def scan_midi_library():
    """Scan the MIDI directory for .mid files."""
    if not os.path.isdir(MIDI_DIR):
        os.makedirs(MIDI_DIR, exist_ok=True)
        return []
    files = sorted(globmod.glob(os.path.join(MIDI_DIR, '*.mid')))
    playlist = []
    for f in files:
        name = os.path.splitext(os.path.basename(f))[0]
        playlist.append({"file": os.path.basename(f), "name": name})
    with player_lock:
        player_state["playlist"] = playlist
    return playlist


def play_midi_thread(filepath, track_name):
    """Background thread that plays a MIDI file by sending events via UDP."""
    global player_state
    try:
        events, ticks_per_beat = parse_midi_file(filepath)
        duration = get_midi_duration(events, ticks_per_beat)

        with player_lock:
            player_state["status"] = "playing"
            player_state["duration"] = duration
            player_state["position"] = 0.0
            player_state["track_name"] = track_name

        log_activity("player", f"Playing: {track_name} ({duration:.0f}s)")

        tempo = 500000  # microseconds per beat (120 BPM default)
        last_tick = 0
        start_time = time.time()
        accumulated_time = 0.0

        for abs_tick, etype, meta_type, edata in events:
            # Check stop
            if player_stop_event.is_set():
                break

            # Handle pause
            pause_start = None
            while not player_pause_event.is_set():
                if pause_start is None:
                    pause_start = time.time()
                if player_stop_event.is_set():
                    break
                time.sleep(0.01)
            if pause_start is not None:
                start_time += (time.time() - pause_start)
            if player_stop_event.is_set():
                break

            # Calculate delay
            delta_ticks = abs_tick - last_tick
            if delta_ticks > 0:
                delay_seconds = (delta_ticks / ticks_per_beat) * (tempo / 1_000_000)
                accumulated_time += delay_seconds
                # Sleep until the right moment
                target_time = start_time + accumulated_time
                sleep_time = target_time - time.time()
                if sleep_time > 0:
                    # Sleep in small increments to check for stop/pause
                    end = time.time() + sleep_time
                    while time.time() < end:
                        if player_stop_event.is_set():
                            break
                        if not player_pause_event.is_set():
                            break
                        time.sleep(min(0.005, end - time.time()))
                    if player_stop_event.is_set():
                        break
                    if not player_pause_event.is_set():
                        continue  # Will handle pause at top of loop

            last_tick = abs_tick

            with player_lock:
                player_state["position"] = accumulated_time

            # Process event
            if etype == 'meta' and meta_type == 0x51 and len(edata) == 3:
                # Tempo change
                tempo = (edata[0] << 16) | (edata[1] << 8) | edata[2]
            elif etype == 'midi':
                send_midi(edata)
            elif etype == 'sysex':
                send_midi(edata)

    except Exception as e:
        log_activity("player", f"Error: {e}")
    finally:
        # Send All Notes Off on all channels
        for ch in range(16):
            send_midi(bytes([0xB0 | ch, 0x7B, 0x00]))  # All Notes Off
            send_midi(bytes([0xB0 | ch, 0x79, 0x00]))  # Reset All Controllers
        with player_lock:
            player_state["status"] = "stopped"
            player_state["position"] = 0.0
        log_activity("player", f"Stopped: {track_name}")


def player_play(filename):
    """Start playing a MIDI file."""
    player_stop()
    filepath = os.path.join(MIDI_DIR, filename)
    if not os.path.isfile(filepath):
        raise ValueError(f"File not found: {filename}")
    name = os.path.splitext(filename)[0]
    with player_lock:
        player_state["track"] = filename
    player_stop_event.clear()
    player_pause_event.set()
    t = threading.Thread(target=play_midi_thread, args=(filepath, name), daemon=True)
    t.start()


def player_stop():
    """Stop the current playback."""
    player_stop_event.set()
    player_pause_event.set()
    time.sleep(0.05)


def player_pause():
    """Toggle pause."""
    if player_pause_event.is_set():
        player_pause_event.clear()
        with player_lock:
            player_state["status"] = "paused"
        log_activity("player", "Paused")
    else:
        player_pause_event.set()
        with player_lock:
            player_state["status"] = "playing"
        log_activity("player", "Resumed")


# --- FTP scanning ---

def scan_soundfonts():
    """Try to read SoundFont filenames from the Pi via FTP."""
    global soundfont_names
    if not MT32_PI_IP:
        return
    try:
        ftp = ftplib.FTP(MT32_PI_IP, timeout=5)
        ftp.login('mt32-pi', 'mt32-pi')
        lines = []
        # Try to get files - the minimal FTP may not support listing subdirs
        try:
            ftp.retrlines('NLST soundfonts', lines.append)
        except Exception:
            pass
        # Also try root listing for any .sf2 files
        if not lines:
            root_lines = []
            ftp.retrlines('NLST', root_lines.append)
            lines = [f for f in root_lines if f.lower().endswith('.sf2')]
        ftp.quit()

        if lines:
            names = []
            for f in sorted(lines):
                name = f.rsplit('/', 1)[-1]
                if name.lower().endswith('.sf2'):
                    name = name[:-4]
                names.append(name)
            soundfont_names[:] = names
            print(f"[FTP] Found SoundFonts: {names}")
    except Exception as e:
        print(f"[FTP] Could not scan SoundFonts: {e}")


def scan_roms():
    """Try to read ROM filenames from the Pi via FTP."""
    global rom_files
    if not MT32_PI_IP:
        return
    try:
        ftp = ftplib.FTP(MT32_PI_IP, timeout=5)
        ftp.login('mt32-pi', 'mt32-pi')
        lines = []
        try:
            ftp.retrlines('NLST roms', lines.append)
        except Exception:
            pass
        ftp.quit()
        if lines:
            rom_files[:] = sorted([f.rsplit('/', 1)[-1] for f in lines if f.lower().endswith('.rom')])
            print(f"[FTP] Found ROMs: {rom_files}")
    except Exception as e:
        print(f"[FTP] Could not scan ROMs: {e}")


# --- MT-32 SysEx helpers ---

def mt32_sysex(address: bytes, data: bytes) -> bytes:
    body = address + data
    checksum = (128 - (sum(body) % 128)) % 128
    return bytes([0xF0, 0x41, 0x10, 0x16, 0x12]) + body + bytes([checksum, 0xF7])


def mt32_display_text(text: str) -> bytes:
    text = text[:20].ljust(20)
    return mt32_sysex(bytes([0x20, 0x00, 0x00]), text.encode('ascii', errors='replace'))


def mt32_master_volume(vol: int) -> bytes:
    vol = max(0, min(100, vol))
    return mt32_sysex(bytes([0x10, 0x00, 0x16]), bytes([vol]))


def mt32_reverb(mode: int, time: int, level: int) -> bytes:
    return mt32_sysex(bytes([0x10, 0x00, 0x01]), bytes([mode, time, level]))


# --- Request Handler ---

class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Quiet - we log ourselves

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(HTML.encode())
        elif path == "/api/activity":
            # SSE-like polling endpoint - return events since ID
            since = int(urlparse(self.path).query.split('=')[-1]) if '=' in self.path else 0
            with activity_lock:
                events = [e for e in activity_log if e["id"] > since]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(json.dumps(events).encode())
        elif path == "/api/soundfonts":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"names": soundfont_names, "roms": rom_files}).encode())
        elif path == "/api/player/status":
            with player_lock:
                status = dict(player_state)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(json.dumps(status).encode())
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length)) if length else {}
        path = urlparse(self.path).path

        try:
            result = handle_command(path, body)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "result": result}).encode())
        except Exception as e:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": False, "error": str(e)}).encode())


def handle_command(path: str, body: dict):
    if path == "/api/switch-synth":
        global active_synth_mode
        synth = int(body["synth"])
        active_synth_mode = synth
        data = bytes([0xF0, 0x7D, 0x03, synth, 0xF7])
        send_midi(data)
        name = 'SoundFont (FluidSynth)' if synth else 'MT-32 (Munt)'
        log_activity("synth", f"Switched engine to {name}", raw_hex=data.hex())
        return f"Switched to {name}"

    elif path == "/api/switch-romset":
        rom = int(body["romset"])
        data = bytes([0xF0, 0x7D, 0x01, rom, 0xF7])
        send_midi(data)
        names = {0: "MT-32 Old (v1.04-1.07)", 1: "MT-32 New (v2.04-2.07)", 2: "CM-32L"}
        name = names.get(rom, f"ROM #{rom}")
        log_activity("rom", f"ROM set -> {name}", raw_hex=data.hex())
        return f"Switched to ROM set: {name}"

    elif path == "/api/switch-soundfont":
        idx = int(body["index"])
        data = bytes([0xF0, 0x7D, 0x02, idx, 0xF7])
        send_midi(data)
        sf_name = soundfont_names[idx] if idx < len(soundfont_names) else f"#{idx}"
        log_activity("soundfont", f"SoundFont -> {sf_name}", raw_hex=data.hex())
        return f"Switched to SoundFont: {sf_name}"

    elif path == "/api/reverse-stereo":
        rev = int(body["reversed"])
        data = bytes([0xF0, 0x7D, 0x04, rev, 0xF7])
        send_midi(data)
        log_activity("config", f"Stereo {'reversed' if rev else 'normal'}", raw_hex=data.hex())
        return f"Stereo {'reversed' if rev else 'normal'}"

    elif path == "/api/reboot":
        data = bytes([0xF0, 0x7D, 0x00, 0xF7])
        send_midi(data)
        log_activity("system", "REBOOT", raw_hex=data.hex())
        return "Rebooting..."

    elif path == "/api/mt32-volume":
        vol = int(body["volume"])
        data = mt32_master_volume(vol)
        send_midi(data)
        log_activity("volume", f"Master volume -> {vol}", raw_hex=data.hex())
        return f"MT-32 volume: {vol}"

    elif path == "/api/mt32-reverb":
        mode = int(body["mode"])
        t = int(body["time"])
        level = int(body["level"])
        data = mt32_reverb(mode, t, level)
        send_midi(data)
        modes = {0: "Room", 1: "Hall", 2: "Plate", 3: "Tap Delay"}
        log_activity("reverb", f"Reverb: {modes.get(mode)} time={t} level={level}", raw_hex=data.hex())
        return f"Reverb: {modes.get(mode, mode)}, time={t}, level={level}"

    elif path == "/api/mt32-reset":
        data = mt32_sysex(bytes([0x7F, 0x00, 0x00]), bytes([0x01]))
        send_midi(data)
        log_activity("system", "MT-32 reset", raw_hex=data.hex())
        return "MT-32 reset sent"

    elif path == "/api/gm-reset":
        data = bytes([0xF0, 0x7E, 0x7F, 0x09, 0x01, 0xF7])
        send_midi(data)
        log_activity("system", "GM System On reset", raw_hex=data.hex())
        return "GM reset sent"

    elif path == "/api/gs-reset":
        data = bytes([0xF0, 0x41, 0x10, 0x42, 0x12, 0x40, 0x00, 0x7F, 0x00, 0x41, 0xF7])
        send_midi(data)
        log_activity("system", "GS reset", raw_hex=data.hex())
        return "GS reset sent"

    elif path == "/api/display-text":
        text = body.get("text", "")
        data = mt32_display_text(text)
        send_midi(data)
        log_activity("display", f'Display: "{text[:20]}"', raw_hex=data.hex())
        return f"Display: {text[:20]}"

    elif path == "/api/channel-volume":
        ch = int(body["channel"])
        vol = int(body["volume"])
        data = bytes([0xB0 | (ch & 0x0F), 0x07, vol & 0x7F])
        send_midi(data)
        log_activity("cc", f"Ch {ch+1} volume -> {vol}", channel=ch, raw_hex=data.hex())
        return f"Ch {ch+1} volume: {vol}"

    elif path == "/api/channel-pan":
        ch = int(body["channel"])
        pan = int(body["pan"])
        data = bytes([0xB0 | (ch & 0x0F), 0x0A, pan & 0x7F])
        send_midi(data)
        lr = "C" if pan == 64 else (f"L{64-pan}" if pan < 64 else f"R{pan-64}")
        log_activity("cc", f"Ch {ch+1} pan -> {lr} ({pan})", channel=ch, raw_hex=data.hex())
        return f"Ch {ch+1} pan: {pan}"

    elif path == "/api/program-change":
        ch = int(body["channel"])
        prog = int(body["program"])
        data = bytes([0xC0 | (ch & 0x0F), prog & 0x7F])
        send_midi(data)
        names = MT32_INSTRUMENT_NAMES if active_synth_mode == 0 else GM_INSTRUMENT_NAMES
        inst_name = names[prog] if prog < len(names) else f"#{prog}"
        log_activity("program", f"Ch {ch+1} -> {inst_name} ({prog})", channel=ch, raw_hex=data.hex())
        return f"Ch {ch+1}: {inst_name}"

    elif path == "/api/note-on":
        ch = int(body.get("channel", 0))
        note = int(body["note"])
        vel = int(body.get("velocity", 100))
        data = bytes([0x90 | (ch & 0x0F), note & 0x7F, vel & 0x7F])
        send_midi(data)
        log_activity("note", f"Ch {ch+1} ON {midi_note_name(note)} vel={vel}", channel=ch, raw_hex=data.hex())
        return f"Note on: {midi_note_name(note)} vel={vel}"

    elif path == "/api/note-off":
        ch = int(body.get("channel", 0))
        note = int(body["note"])
        data = bytes([0x80 | (ch & 0x0F), note & 0x7F, 0x00])
        send_midi(data)
        log_activity("note", f"Ch {ch+1} OFF {midi_note_name(note)}", channel=ch, raw_hex=data.hex())
        return f"Note off: {midi_note_name(note)}"

    elif path == "/api/all-notes-off":
        ch = int(body.get("channel", 0))
        data = bytes([0xB0 | (ch & 0x0F), 0x7B, 0x00])
        send_midi(data)
        log_activity("cc", f"Ch {ch+1} All Notes Off", channel=ch, raw_hex=data.hex())
        return f"All notes off ch {ch+1}"

    elif path == "/api/set-ip":
        global MT32_PI_IP
        MT32_PI_IP = body["ip"]
        log_activity("system", f"Target set to {MT32_PI_IP}")
        # Scan for SoundFonts/ROMs in background
        threading.Thread(target=scan_soundfonts, daemon=True).start()
        threading.Thread(target=scan_roms, daemon=True).start()
        return f"Target set to {MT32_PI_IP}"

    elif path == "/api/scan":
        threading.Thread(target=scan_soundfonts, daemon=True).start()
        threading.Thread(target=scan_roms, daemon=True).start()
        return "Scanning..."

    # --- Player controls ---
    elif path == "/api/player/play":
        filename = body["file"]
        player_play(filename)
        return f"Playing: {filename}"

    elif path == "/api/player/stop":
        player_stop()
        return "Stopped"

    elif path == "/api/player/pause":
        player_pause()
        with player_lock:
            return f"{'Paused' if player_state['status'] == 'paused' else 'Resumed'}"

    elif path == "/api/player/playlist":
        return scan_midi_library()

    else:
        raise ValueError(f"Unknown command: {path}")


# --- Embedded HTML/CSS/JS ---

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>mt32-pi Control</title>
<style>
  :root {
    --bg: #1a1a2e;
    --surface: #16213e;
    --surface2: #0f3460;
    --accent: #e94560;
    --accent2: #533483;
    --text: #eee;
    --text-dim: #999;
    --green: #00d67e;
    --orange: #f5a623;
    --blue: #4fc3f7;
    --radius: 8px;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: 'SF Mono', 'Fira Code', 'Consolas', monospace;
    background: var(--bg);
    color: var(--text);
    min-height: 100vh;
    padding: 16px;
  }
  h1 {
    text-align: center;
    font-size: 1.4em;
    margin-bottom: 4px;
    letter-spacing: 2px;
    color: var(--accent);
  }
  .subtitle {
    text-align: center;
    color: var(--text-dim);
    font-size: 0.75em;
    margin-bottom: 20px;
  }
  .connection-bar {
    display: flex;
    gap: 8px;
    align-items: center;
    justify-content: center;
    margin-bottom: 20px;
    flex-wrap: wrap;
  }
  .connection-bar input {
    background: var(--surface);
    border: 1px solid var(--surface2);
    color: var(--text);
    padding: 8px 12px;
    border-radius: var(--radius);
    font-family: inherit;
    font-size: 0.85em;
    width: 160px;
    text-align: center;
  }
  .connection-bar .status {
    font-size: 0.8em;
    padding: 6px 12px;
    border-radius: var(--radius);
    background: var(--surface);
  }
  .connection-bar .status.connected { color: var(--green); }
  .connection-bar .status.disconnected { color: var(--accent); }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 16px;
    max-width: 1400px;
    margin: 0 auto;
  }
  .card {
    background: var(--surface);
    border-radius: var(--radius);
    padding: 16px;
    border: 1px solid var(--surface2);
  }
  .card h2 {
    font-size: 0.85em;
    text-transform: uppercase;
    letter-spacing: 1.5px;
    color: var(--accent);
    margin-bottom: 12px;
    border-bottom: 1px solid var(--surface2);
    padding-bottom: 8px;
  }
  .btn-row {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    margin-bottom: 10px;
  }
  button {
    font-family: inherit;
    font-size: 0.8em;
    padding: 8px 14px;
    border: 1px solid var(--surface2);
    border-radius: var(--radius);
    background: var(--surface2);
    color: var(--text);
    cursor: pointer;
    transition: all 0.15s;
  }
  button:hover { background: var(--accent2); border-color: var(--accent2); }
  button:active { transform: scale(0.96); }
  button.active {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }
  button.sf-active {
    background: var(--green);
    border-color: var(--green);
    color: #000;
  }
  button.danger { border-color: var(--accent); color: var(--accent); }
  button.danger:hover { background: var(--accent); color: #fff; }
  .slider-group { margin-bottom: 12px; }
  .slider-group label {
    display: flex;
    justify-content: space-between;
    font-size: 0.75em;
    color: var(--text-dim);
    margin-bottom: 4px;
  }
  input[type="range"] {
    -webkit-appearance: none;
    width: 100%;
    height: 6px;
    border-radius: 3px;
    background: var(--surface2);
    outline: none;
  }
  input[type="range"]::-webkit-slider-thumb {
    -webkit-appearance: none;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: var(--accent);
    cursor: pointer;
  }
  .display-box {
    background: #0a0a12;
    border: 1px solid var(--surface2);
    border-radius: var(--radius);
    padding: 10px;
    text-align: center;
    font-size: 1.1em;
    color: var(--green);
    letter-spacing: 2px;
    min-height: 40px;
    margin-bottom: 10px;
    font-family: 'Courier New', monospace;
    text-shadow: 0 0 8px rgba(0, 214, 126, 0.4);
  }
  .display-input {
    display: flex;
    gap: 6px;
  }
  .display-input input {
    flex: 1;
    background: var(--surface2);
    border: 1px solid var(--accent2);
    color: var(--text);
    padding: 8px;
    border-radius: var(--radius);
    font-family: inherit;
    font-size: 0.85em;
  }
  .channel-grid {
    display: grid;
    grid-template-columns: repeat(8, 1fr);
    gap: 4px;
  }
  .channel-strip {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
    padding: 4px 0;
  }
  .channel-strip .ch-label {
    font-size: 0.65em;
    color: var(--text-dim);
    transition: color 0.15s;
  }
  .channel-strip .ch-label.active {
    color: var(--green);
    text-shadow: 0 0 6px rgba(0, 214, 126, 0.6);
  }
  .channel-strip input[type="range"] {
    writing-mode: vertical-lr;
    direction: rtl;
    height: 80px;
    width: 6px;
  }
  .channel-strip input[type="range"]::-webkit-slider-thumb {
    width: 14px;
    height: 14px;
  }
  .channel-strip .ch-val {
    font-size: 0.6em;
    color: var(--text-dim);
  }
  .keyboard {
    display: flex;
    position: relative;
    height: 80px;
    margin-top: 8px;
    user-select: none;
  }
  .key {
    position: relative;
    flex: 1;
    background: #fff;
    border: 1px solid #999;
    border-radius: 0 0 4px 4px;
    cursor: pointer;
    z-index: 1;
  }
  .key:active, .key.pressed { background: #ddd; }
  .key.black {
    background: #222;
    width: 60%;
    height: 55%;
    position: absolute;
    z-index: 2;
    border-radius: 0 0 3px 3px;
    border: 1px solid #000;
  }
  .key.black:active, .key.black.pressed { background: #444; }
  .key-wrapper { position: relative; flex: 1; }
  .toast {
    position: fixed;
    bottom: 20px;
    left: 50%;
    transform: translateX(-50%);
    background: var(--surface2);
    color: var(--text);
    padding: 10px 20px;
    border-radius: var(--radius);
    font-size: 0.8em;
    opacity: 0;
    transition: opacity 0.3s;
    pointer-events: none;
    z-index: 100;
    border: 1px solid var(--accent2);
  }
  .toast.show { opacity: 1; }
  select {
    font-family: inherit;
    font-size: 0.8em;
    padding: 8px 12px;
    border: 1px solid var(--surface2);
    border-radius: var(--radius);
    background: var(--surface2);
    color: var(--text);
    cursor: pointer;
  }
  .row { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; }
  .row label { font-size: 0.75em; color: var(--text-dim); min-width: 60px; }

  /* Activity Log */
  .activity-log {
    background: #0a0a12;
    border: 1px solid var(--surface2);
    border-radius: var(--radius);
    height: 280px;
    overflow-y: auto;
    font-size: 0.7em;
    padding: 6px;
    scroll-behavior: smooth;
  }
  .activity-log::-webkit-scrollbar { width: 6px; }
  .activity-log::-webkit-scrollbar-track { background: transparent; }
  .activity-log::-webkit-scrollbar-thumb { background: var(--surface2); border-radius: 3px; }
  .log-entry {
    display: flex;
    gap: 8px;
    padding: 2px 4px;
    border-bottom: 1px solid rgba(255,255,255,0.03);
    animation: fadeIn 0.2s;
  }
  @keyframes fadeIn { from { opacity: 0; background: rgba(233,69,96,0.1); } to { opacity: 1; background: transparent; } }
  .log-time { color: var(--text-dim); white-space: nowrap; min-width: 60px; }
  .log-cat {
    padding: 0 6px;
    border-radius: 3px;
    font-size: 0.85em;
    white-space: nowrap;
    min-width: 70px;
    text-align: center;
    font-weight: bold;
  }
  .log-cat.note { background: #1a3a2e; color: var(--green); }
  .log-cat.cc { background: #1a2a3e; color: var(--blue); }
  .log-cat.program { background: #2a1a3e; color: #b388ff; }
  .log-cat.synth { background: #3e1a2e; color: var(--accent); }
  .log-cat.rom { background: #3e2a1a; color: var(--orange); }
  .log-cat.soundfont { background: #1a3e2a; color: var(--green); }
  .log-cat.reverb { background: #1a2e3e; color: #80deea; }
  .log-cat.volume { background: #2e3e1a; color: #c5e1a5; }
  .log-cat.system { background: #3e1a1a; color: #ef9a9a; }
  .log-cat.display { background: #3e3e1a; color: #fff59d; }
  .log-cat.config { background: #1a3e3e; color: #80cbc4; }
  .log-desc { color: var(--text); flex: 1; }
  .log-hex { color: var(--text-dim); font-size: 0.85em; opacity: 0.5; }
  .log-ch {
    display: inline-block;
    background: var(--surface2);
    color: var(--text-dim);
    padding: 0 4px;
    border-radius: 2px;
    font-size: 0.85em;
    min-width: 18px;
    text-align: center;
  }

  /* SoundFont list */
  .sf-list {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .sf-item {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 10px;
    background: var(--surface2);
    border-radius: var(--radius);
    cursor: pointer;
    transition: all 0.15s;
    border: 1px solid transparent;
  }
  .sf-item:hover { border-color: var(--accent2); }
  .sf-item.active { border-color: var(--green); background: rgba(0,214,126,0.1); }
  .sf-item .sf-idx {
    color: var(--text-dim);
    font-size: 0.75em;
    min-width: 20px;
  }
  .sf-item .sf-name {
    flex: 1;
    font-size: 0.8em;
  }
  .sf-item .sf-badge {
    font-size: 0.65em;
    padding: 2px 6px;
    border-radius: 3px;
    background: var(--green);
    color: #000;
    display: none;
  }
  .sf-item.active .sf-badge { display: inline; }

  /* Playlist */
  .pl-item {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 12px;
    cursor: pointer;
    border-bottom: 1px solid rgba(255,255,255,0.03);
    transition: background 0.15s;
    font-size: 0.8em;
  }
  .pl-item:hover { background: var(--surface2); }
  .pl-item.active { background: rgba(233,69,96,0.15); }
  .pl-item.playing { background: rgba(0,214,126,0.1); }
  .pl-item .pl-num { color: var(--text-dim); min-width: 24px; font-size: 0.85em; }
  .pl-item .pl-game { color: var(--accent); font-size: 0.85em; }
  .pl-item .pl-title { color: var(--text); flex: 1; }
  .pl-item .pl-playing-badge {
    font-size: 0.65em;
    padding: 2px 6px;
    border-radius: 3px;
    background: var(--green);
    color: #000;
    display: none;
    animation: pulse 1.5s ease-in-out infinite;
  }
  .pl-item.playing .pl-playing-badge { display: inline; }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.5; } }
</style>
</head>
<body>

<h1>MT32-PI CONTROL</h1>
<p class="subtitle">Roland MT-32 / SoundFont Synthesizer &middot; PiSound Edition</p>

<div class="connection-bar">
  <input type="text" id="ip-input" placeholder="mt32-pi IP address" />
  <button onclick="setIP()">Connect</button>
  <span class="status disconnected" id="conn-status">Not connected</span>
</div>

<div class="grid">

  <!-- Synth Engine -->
  <div class="card">
    <h2>Synth Engine</h2>
    <div class="btn-row">
      <button id="btn-mt32" class="active" onclick="switchSynth(0)">MT-32</button>
      <button id="btn-sf" onclick="switchSynth(1)">SoundFont</button>
    </div>

    <div id="mt32-options">
      <p style="font-size:0.75em; color:var(--text-dim); margin-bottom:6px;">ROM Set</p>
      <div class="btn-row">
        <button id="rom-0" class="active" onclick="switchROM(0)">Old (v1.x)</button>
        <button id="rom-1" onclick="switchROM(1)">New (v2.x)</button>
        <button id="rom-2" onclick="switchROM(2)">CM-32L</button>
      </div>
      <div style="font-size:0.65em; color:var(--text-dim); margin-top:4px;" id="rom-info">
        Original MT-32 sound &middot; Best for early DOS games (1987-1990)
      </div>
    </div>

    <div id="sf-options" style="display:none;">
      <p style="font-size:0.75em; color:var(--text-dim); margin-bottom:6px;">SoundFonts</p>
      <div class="sf-list" id="sf-list">
        <div style="font-size:0.75em; color:var(--text-dim);">Connecting to scan SoundFonts...</div>
      </div>
    </div>

    <div class="btn-row" style="margin-top: 10px;">
      <button onclick="cmd('/api/mt32-reset',{})">MT-32 Reset</button>
      <button onclick="cmd('/api/gm-reset',{})">GM Reset</button>
      <button onclick="cmd('/api/gs-reset',{})">GS Reset</button>
    </div>
  </div>

  <!-- Display -->
  <div class="card">
    <h2>MT-32 Display</h2>
    <div class="display-box" id="lcd-display">mt32-pi</div>
    <div class="display-input">
      <input type="text" id="display-text" maxlength="20" placeholder="Type message (20 chars)"
             onkeydown="if(event.key==='Enter')sendDisplay()" />
      <button onclick="sendDisplay()">Send</button>
    </div>
  </div>

  <!-- Master Controls -->
  <div class="card">
    <h2>Master Controls</h2>
    <div class="slider-group">
      <label><span>MT-32 Master Volume</span><span id="master-vol-val">100</span></label>
      <input type="range" min="0" max="100" value="100" id="master-vol"
             oninput="document.getElementById('master-vol-val').textContent=this.value"
             onchange="cmd('/api/mt32-volume',{volume:+this.value})" />
    </div>

    <div class="row">
      <label>Stereo</label>
      <button id="stereo-normal" class="active" onclick="setStereo(0)">Normal</button>
      <button id="stereo-reversed" onclick="setStereo(1)">Reversed</button>
    </div>

    <div style="margin-top:12px;">
      <button class="danger" onclick="if(confirm('Reboot mt32-pi?'))cmd('/api/reboot',{})">Reboot</button>
    </div>
  </div>

  <!-- Reverb -->
  <div class="card">
    <h2>MT-32 Reverb</h2>
    <div class="row">
      <label>Mode</label>
      <select id="reverb-mode">
        <option value="0">Room</option>
        <option value="1">Hall</option>
        <option value="2">Plate</option>
        <option value="3">Tap Delay</option>
      </select>
    </div>
    <div class="slider-group">
      <label><span>Time</span><span id="rev-time-val">5</span></label>
      <input type="range" min="0" max="7" value="5" id="reverb-time"
             oninput="document.getElementById('rev-time-val').textContent=this.value" />
    </div>
    <div class="slider-group">
      <label><span>Level</span><span id="rev-level-val">3</span></label>
      <input type="range" min="0" max="7" value="3" id="reverb-level"
             oninput="document.getElementById('rev-level-val').textContent=this.value" />
    </div>
    <button onclick="sendReverb()">Apply Reverb</button>
  </div>

  <!-- Channel Mixer -->
  <div class="card" style="grid-column: span 2;">
    <h2>Channel Mixer</h2>
    <div style="display:flex; gap:8px; margin-bottom:8px; align-items:center;">
      <label style="font-size:0.75em; color:var(--text-dim);">Channels</label>
      <button style="font-size:0.7em; padding:4px 8px;" onclick="showChannels(0)">1-8</button>
      <button style="font-size:0.7em; padding:4px 8px;" onclick="showChannels(8)">9-16</button>
    </div>
    <div class="channel-grid" id="mixer"></div>
    <div style="margin-top:8px;">
      <label style="font-size:0.75em; color:var(--text-dim);">Pan</label>
    </div>
    <div class="channel-grid" id="pan-mixer" style="margin-top:4px;"></div>
  </div>

  <!-- MIDI Player -->
  <div class="card" style="grid-column: span 2;">
    <h2>MIDI Jukebox <span id="player-status" style="float:right; color:var(--text-dim); font-size:0.85em; text-transform:none;">Stopped</span></h2>

    <!-- Now Playing -->
    <div id="now-playing" style="display:none; margin-bottom:12px;">
      <div style="display:flex; align-items:center; gap:10px; margin-bottom:6px;">
        <span style="font-size:0.75em; color:var(--green);" id="np-name">-</span>
      </div>
      <div style="display:flex; align-items:center; gap:8px;">
        <span style="font-size:0.65em; color:var(--text-dim); min-width:35px;" id="np-time">0:00</span>
        <div style="flex:1; height:6px; background:var(--surface2); border-radius:3px; overflow:hidden;">
          <div id="np-progress" style="height:100%; width:0%; background:var(--accent); border-radius:3px; transition:width 0.5s;"></div>
        </div>
        <span style="font-size:0.65em; color:var(--text-dim); min-width:35px;" id="np-duration">0:00</span>
      </div>
    </div>

    <!-- Transport -->
    <div class="btn-row" style="margin-bottom:12px;">
      <button onclick="playerPrev()" title="Previous">&#9198;</button>
      <button onclick="playerStop()" title="Stop">&#9209;</button>
      <button onclick="playerPause()" id="btn-pause" title="Pause">&#9208;</button>
      <button onclick="playerPlaySelected()" id="btn-play" title="Play" style="background:var(--green); color:#000; border-color:var(--green);">&#9654; Play</button>
      <button onclick="playerNext()" title="Next">&#9197;</button>
    </div>

    <!-- Playlist -->
    <div style="max-height:250px; overflow-y:auto; border:1px solid var(--surface2); border-radius:var(--radius);" id="playlist-container">
      <div style="padding:12px; color:var(--text-dim); text-align:center; font-size:0.8em;">Loading playlist...</div>
    </div>
  </div>

  <!-- Activity Log -->
  <div class="card" style="grid-column: span 2;">
    <h2>MIDI Activity Log <span id="log-count" style="float:right; color:var(--text-dim); font-size:0.85em; text-transform:none;">0 events</span></h2>
    <div class="activity-log" id="activity-log">
      <div style="color:var(--text-dim); padding:8px; text-align:center;">Waiting for MIDI activity...</div>
    </div>
    <div style="margin-top:6px; display:flex; gap:6px;">
      <button style="font-size:0.7em; padding:4px 10px;" onclick="clearLog()">Clear</button>
      <label style="font-size:0.7em; color:var(--text-dim); display:flex; align-items:center; gap:4px;">
        <input type="checkbox" id="show-hex" style="margin:0;" /> Show hex
      </label>
      <label style="font-size:0.7em; color:var(--text-dim); display:flex; align-items:center; gap:4px;">
        <input type="checkbox" id="autoscroll" checked style="margin:0;" /> Autoscroll
      </label>
    </div>
  </div>

  <!-- Keyboard -->
  <div class="card" style="grid-column: span 2;">
    <h2>Test Keyboard</h2>
    <div class="row">
      <label>Channel</label>
      <select id="kb-channel">
        <option value="0">1 (Parts)</option>
        <option value="1" selected>2 (MT-32 Part 1)</option>
        <option value="2">3</option>
        <option value="3">4</option>
        <option value="4">5</option>
        <option value="5">6</option>
        <option value="6">7</option>
        <option value="7">8</option>
        <option value="8">9</option>
        <option value="9">10 (Rhythm)</option>
        <option value="10">11</option>
        <option value="11">12</option>
        <option value="12">13</option>
        <option value="13">14</option>
        <option value="14">15</option>
        <option value="15">16</option>
      </select>
      <label>Octave</label>
      <button onclick="shiftOctave(-1)">-</button>
      <span id="octave-display">4</span>
      <button onclick="shiftOctave(1)">+</button>
      <label>Velocity</label>
      <input type="range" min="1" max="127" value="100" id="velocity" style="width:100px;" />
    </div>
    <div class="row">
      <label>Instrument</label>
      <select id="kb-instrument" style="flex:1; max-width:400px;" onchange="changeInstrument()"></select>
      <span id="inst-current" style="font-size:0.7em; color:var(--green);"></span>
    </div>
    <div class="keyboard" id="keyboard"></div>
    <button style="margin-top:8px;" onclick="allNotesOff()">All Notes Off</button>
  </div>

</div>

<div class="toast" id="toast"></div>

<script>
let currentOctave = 4;
let channelOffset = 0;
const volumes = Array(16).fill(100);
const pans = Array(16).fill(64);
let lastLogId = 0;
let totalEvents = 0;
let activeSF = 0;
let channelActivity = {};
let currentSynthMode = 0; // 0=MT-32, 1=SoundFont

// MT-32 instrument names (Groups 1-8, 16 instruments each = 128 total)
const MT32_INSTRUMENTS = [
  // Group 1 - Piano
  'AcouPiano1','AcouPiano2','AcouPiano3','ElecPiano1','ElecPiano2','ElecPiano3','Honkytonk','Elec Org 1',
  // Group 2 - Organ
  'Elec Org 2','Church Org1','Church Org2','Church Org3','Accordion','Harpsi 1','Harpsi 2','Harpsi 3',
  // Group 3 - Keyboard
  'Clavi 1','Clavi 2','Clavi 3','Celesta 1','Celesta 2','Syn Brass1','Syn Brass2','Syn Brass3',
  // Group 4 - Synth Brass
  'Syn Brass4','Syn Bass 1','Syn Bass 2','Syn Bass 3','Syn Bass 4','Fantasy','Harmo Pan','Chorale',
  // Group 5 - Synth
  'Glasses','Soundtrack','Atmosphere','Warm Bell','Funny Vox','Echo Bell','Ice Rain','Oboe 2001',
  // Group 6 - Synth
  'Echo Pan','Dr. Solo','Schooldaze','Bellsinger','Square Wave','Str Sect 1','Str Sect 2','Str Sect 3',
  // Group 7 - Strings
  'Pizzicato','Violin 1','Violin 2','Cello 1','Cello 2','Contrabass','Harp 1','Harp 2',
  // Group 8 - Guitar/Bass
  'Guitar 1','Guitar 2','Elec Gtr 1','Elec Gtr 2','Sitar','Acou Bass1','Acou Bass2','Elec Bass1',
  // Group 9 - Bass/Wind
  'Elec Bass2','Slap Bass1','Slap Bass2','Fretless 1','Fretless 2','Flute 1','Flute 2','Piccolo 1',
  // Group 10 - Wind
  'Piccolo 2','Recorder','Pan Pipes','Sax 1','Sax 2','Sax 3','Sax 4','Clarinet 1',
  // Group 11 - Pipe
  'Clarinet 2','Oboe','Engl Horn','Bassoon','Harmonica','Trumpet 1','Trumpet 2','Trombone 1',
  // Group 12 - Brass
  'Trombone 2','Fr Horn 1','Fr Horn 2','Tuba','Brs Sect 1','Brs Sect 2','Vibe 1','Vibe 2',
  // Group 13 - Percussion
  'Syn Malet1','WindBell','Glock','Tube Bell','Xylophone','Marimba','Koto','Sho',
  // Group 14 - Ethnic
  'Shakuhachi','Whistle 1','Whistle 2','BottleBlow','BreathPipe','Timpani','MelodicTom','Deep Snare',
  // Group 15 - Effects
  'Elec Perc1','Elec Perc2','Taiko','Taiko Rim','Cymbal','Castanets','Triangle','Orche Hit',
  // Group 16 - Effects
  'Telephone','Bird Tweet','OneNoteJam','WaterBells','JungleTune','Nails on Blackboard','Baby Breath','Nails',
];

// General MIDI instrument names (for SoundFont mode)
const GM_INSTRUMENTS = [
  // Piano (0-7)
  'Acoustic Grand Piano','Bright Acoustic Piano','Electric Grand Piano','Honky-tonk Piano',
  'Electric Piano 1','Electric Piano 2','Harpsichord','Clavinet',
  // Chromatic Percussion (8-15)
  'Celesta','Glockenspiel','Music Box','Vibraphone','Marimba','Xylophone','Tubular Bells','Dulcimer',
  // Organ (16-23)
  'Drawbar Organ','Percussive Organ','Rock Organ','Church Organ',
  'Reed Organ','Accordion','Harmonica','Tango Accordion',
  // Guitar (24-31)
  'Nylon Guitar','Steel Guitar','Jazz Electric Guitar','Clean Electric Guitar',
  'Muted Electric Guitar','Overdriven Guitar','Distortion Guitar','Guitar Harmonics',
  // Bass (32-39)
  'Acoustic Bass','Finger Electric Bass','Pick Electric Bass','Fretless Bass',
  'Slap Bass 1','Slap Bass 2','Synth Bass 1','Synth Bass 2',
  // Strings (40-47)
  'Violin','Viola','Cello','Contrabass','Tremolo Strings','Pizzicato Strings','Orchestral Harp','Timpani',
  // Ensemble (48-55)
  'String Ensemble 1','String Ensemble 2','Synth Strings 1','Synth Strings 2',
  'Choir Aahs','Voice Oohs','Synth Choir','Orchestra Hit',
  // Brass (56-63)
  'Trumpet','Trombone','Tuba','Muted Trumpet','French Horn','Brass Section','Synth Brass 1','Synth Brass 2',
  // Reed (64-71)
  'Soprano Sax','Alto Sax','Tenor Sax','Baritone Sax','Oboe','English Horn','Bassoon','Clarinet',
  // Pipe (72-79)
  'Piccolo','Flute','Recorder','Pan Flute','Blown Bottle','Shakuhachi','Whistle','Ocarina',
  // Synth Lead (80-87)
  'Lead 1 (Square)','Lead 2 (Sawtooth)','Lead 3 (Calliope)','Lead 4 (Chiff)',
  'Lead 5 (Charang)','Lead 6 (Voice)','Lead 7 (Fifths)','Lead 8 (Bass+Lead)',
  // Synth Pad (88-95)
  'Pad 1 (New Age)','Pad 2 (Warm)','Pad 3 (Polysynth)','Pad 4 (Choir)',
  'Pad 5 (Bowed)','Pad 6 (Metallic)','Pad 7 (Halo)','Pad 8 (Sweep)',
  // Synth Effects (96-103)
  'FX 1 (Rain)','FX 2 (Soundtrack)','FX 3 (Crystal)','FX 4 (Atmosphere)',
  'FX 5 (Brightness)','FX 6 (Goblins)','FX 7 (Echoes)','FX 8 (Sci-Fi)',
  // Ethnic (104-111)
  'Sitar','Banjo','Shamisen','Koto','Kalimba','Bagpipe','Fiddle','Shanai',
  // Percussive (112-119)
  'Tinkle Bell','Agogo','Steel Drums','Woodblock','Taiko Drum','Melodic Tom','Synth Drum','Reverse Cymbal',
  // Sound Effects (120-127)
  'Guitar Fret Noise','Breath Noise','Seashore','Bird Tweet','Telephone Ring','Helicopter','Applause','Gunshot',
];

const ROM_INFO = {
  0: 'Original MT-32 sound \u00b7 Best for early DOS games (1987-1990)',
  1: 'Revised MT-32 sound \u00b7 Subtle differences, some games prefer this',
  2: 'CM-32L \u00b7 Extended MT-32 with extra sound effects & GM compatibility'
};

// --- API ---
async function cmd(path, body) {
  try {
    const r = await fetch(path, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)
    });
    const data = await r.json();
    if (data.ok) toast(data.result);
    else toast('Error: ' + data.error);
    return data;
  } catch(e) {
    toast('Network error');
  }
}

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), 2000);
}

// --- Connection ---
async function setIP() {
  const ip = document.getElementById('ip-input').value.trim();
  if (!ip) return;
  const r = await cmd('/api/set-ip', {ip});
  if (r && r.ok) {
    document.getElementById('conn-status').textContent = ip;
    document.getElementById('conn-status').className = 'status connected';
    localStorage.setItem('mt32pi-ip', ip);
    // Fetch SoundFont names
    setTimeout(loadSoundFonts, 1500);
  }
}

// --- SoundFont list ---
async function loadSoundFonts() {
  try {
    const r = await fetch('/api/soundfonts');
    const data = await r.json();
    buildSFList(data.names);
  } catch(e) {}
}

function buildSFList(names) {
  const list = document.getElementById('sf-list');
  if (!names || names.length === 0) {
    // Fallback - show what we know is installed
    names = ['GeneralUser GS v1.511'];
  }
  list.innerHTML = '';
  names.forEach((name, i) => {
    const item = document.createElement('div');
    item.className = 'sf-item' + (i === activeSF ? ' active' : '');
    item.id = 'sf-item-' + i;
    item.onclick = () => switchSF(i);
    item.innerHTML = `
      <span class="sf-idx">#${i}</span>
      <span class="sf-name">${name}</span>
      <span class="sf-badge">ACTIVE</span>`;
    list.appendChild(item);
  });
}

function switchSF(i) {
  cmd('/api/switch-soundfont', {index: i});
  activeSF = i;
  document.querySelectorAll('.sf-item').forEach((el, idx) => {
    el.className = 'sf-item' + (idx === i ? ' active' : '');
  });
}

// --- Instrument selector ---
function buildInstrumentList() {
  const sel = document.getElementById('kb-instrument');
  sel.innerHTML = '';
  const instruments = currentSynthMode === 0 ? MT32_INSTRUMENTS : GM_INSTRUMENTS;
  instruments.forEach((name, i) => {
    const opt = document.createElement('option');
    opt.value = i;
    opt.textContent = `${i}: ${name}`;
    sel.appendChild(opt);
  });
}

function changeInstrument() {
  const ch = +document.getElementById('kb-channel').value;
  const prog = +document.getElementById('kb-instrument').value;
  const instruments = currentSynthMode === 0 ? MT32_INSTRUMENTS : GM_INSTRUMENTS;
  cmd('/api/program-change', {channel: ch, program: prog});
  document.getElementById('inst-current').textContent = instruments[prog] || '';
}

// --- Synth switching ---
function switchSynth(s) {
  currentSynthMode = s;
  cmd('/api/switch-synth', {synth: s});
  document.getElementById('btn-mt32').className = s === 0 ? 'active' : '';
  document.getElementById('btn-sf').className = s === 1 ? 'active' : '';
  document.getElementById('mt32-options').style.display = s === 0 ? '' : 'none';
  document.getElementById('sf-options').style.display = s === 1 ? '' : 'none';
  buildInstrumentList();
}

function switchROM(r) {
  cmd('/api/switch-romset', {romset: r});
  for (let i = 0; i < 3; i++)
    document.getElementById('rom-'+i).className = i === r ? 'active' : '';
  document.getElementById('rom-info').innerHTML = ROM_INFO[r] || '';
}

function setStereo(s) {
  cmd('/api/reverse-stereo', {reversed: s});
  document.getElementById('stereo-normal').className = s === 0 ? 'active' : '';
  document.getElementById('stereo-reversed').className = s === 1 ? 'active' : '';
}

// --- Display ---
function sendDisplay() {
  const text = document.getElementById('display-text').value;
  document.getElementById('lcd-display').textContent = text.substring(0, 20).padEnd(20);
  cmd('/api/display-text', {text});
  document.getElementById('display-text').value = '';
}

// --- Reverb ---
function sendReverb() {
  cmd('/api/mt32-reverb', {
    mode: +document.getElementById('reverb-mode').value,
    time: +document.getElementById('reverb-time').value,
    level: +document.getElementById('reverb-level').value
  });
}

// --- Mixer ---
function buildMixer() {
  const mixer = document.getElementById('mixer');
  const panMixer = document.getElementById('pan-mixer');
  mixer.innerHTML = '';
  panMixer.innerHTML = '';
  for (let i = 0; i < 8; i++) {
    const ch = channelOffset + i;
    const strip = document.createElement('div');
    strip.className = 'channel-strip';
    const isActive = channelActivity[ch] && (Date.now() - channelActivity[ch] < 2000);
    strip.innerHTML = `
      <span class="ch-label ${isActive ? 'active' : ''}" id="ch-label-${ch}">${ch+1}</span>
      <input type="range" min="0" max="127" value="${volumes[ch]}"
             oninput="this.nextElementSibling.textContent=this.value"
             onchange="setChVol(${ch}, +this.value)" />
      <span class="ch-val">${volumes[ch]}</span>`;
    mixer.appendChild(strip);
    const pstrip = document.createElement('div');
    pstrip.className = 'channel-strip';
    pstrip.innerHTML = `
      <span class="ch-label">${ch+1}</span>
      <input type="range" min="0" max="127" value="${pans[ch]}" style="writing-mode:horizontal-tb; direction:ltr; height:6px; width:100%;"
             oninput="this.nextElementSibling.textContent=panLabel(+this.value)"
             onchange="setChPan(${ch}, +this.value)" />
      <span class="ch-val">${panLabel(pans[ch])}</span>`;
    panMixer.appendChild(pstrip);
  }
}

function panLabel(v) {
  if (v === 64) return 'C';
  return v < 64 ? 'L'+(64-v) : 'R'+(v-64);
}

function setChVol(ch, v) {
  volumes[ch] = v;
  cmd('/api/channel-volume', {channel: ch, volume: v});
}

function setChPan(ch, v) {
  pans[ch] = v;
  cmd('/api/channel-pan', {channel: ch, pan: v});
}

function showChannels(offset) {
  channelOffset = offset;
  buildMixer();
}

// --- Activity Log ---
function pollActivity() {
  fetch('/api/activity?since=' + lastLogId)
    .then(r => r.json())
    .then(events => {
      if (events.length === 0) return;
      const log = document.getElementById('activity-log');
      const showHex = document.getElementById('show-hex').checked;
      const autoscroll = document.getElementById('autoscroll').checked;

      // Remove placeholder if first events
      if (totalEvents === 0 && events.length > 0) {
        log.innerHTML = '';
      }

      events.forEach(e => {
        lastLogId = Math.max(lastLogId, e.id);
        totalEvents++;

        const entry = document.createElement('div');
        entry.className = 'log-entry';

        let html = `<span class="log-time">${e.time}</span>`;
        html += `<span class="log-cat ${e.cat}">${e.cat}</span>`;
        if (e.ch !== null && e.ch !== undefined) {
          html += `<span class="log-ch">${e.ch + 1}</span>`;
          // Flash channel label
          flashChannel(e.ch);
        }
        html += `<span class="log-desc">${e.desc}</span>`;
        if (showHex && e.hex) {
          html += `<span class="log-hex">${e.hex}</span>`;
        }
        entry.innerHTML = html;
        log.appendChild(entry);

        // Trim old entries in DOM
        while (log.children.length > 200) {
          log.removeChild(log.firstChild);
        }
      });

      document.getElementById('log-count').textContent = totalEvents + ' events';

      if (autoscroll) {
        log.scrollTop = log.scrollHeight;
      }
    })
    .catch(() => {});
}

function flashChannel(ch) {
  channelActivity[ch] = Date.now();
  const label = document.getElementById('ch-label-' + ch);
  if (label) {
    label.classList.add('active');
    setTimeout(() => {
      if (Date.now() - channelActivity[ch] >= 1500) {
        label.classList.remove('active');
      }
    }, 1500);
  }
}

function clearLog() {
  document.getElementById('activity-log').innerHTML =
    '<div style="color:var(--text-dim); padding:8px; text-align:center;">Log cleared</div>';
  totalEvents = 0;
  document.getElementById('log-count').textContent = '0 events';
}

// --- Keyboard ---
const NOTE_NAMES = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'];
const BLACK_KEYS = [1, 3, 6, 8, 10];

function buildKeyboard() {
  const kb = document.getElementById('keyboard');
  kb.innerHTML = '';
  for (let oct = 0; oct < 2; oct++) {
    for (let n = 0; n < 12; n++) {
      const midi = (currentOctave + oct) * 12 + n;
      if (midi > 127) continue;
      if (BLACK_KEYS.includes(n)) continue;
      const wrapper = document.createElement('div');
      wrapper.className = 'key-wrapper';
      const white = document.createElement('div');
      white.className = 'key';
      white.dataset.note = midi;
      white.onmousedown = (e) => { e.preventDefault(); noteOn(midi); white.classList.add('pressed'); };
      white.onmouseup = () => { noteOff(midi); white.classList.remove('pressed'); };
      white.onmouseleave = () => { noteOff(midi); white.classList.remove('pressed'); };
      wrapper.appendChild(white);
      if (n + 1 < 12 && BLACK_KEYS.includes(n + 1)) {
        const blackMidi = midi + 1;
        const black = document.createElement('div');
        black.className = 'key black';
        black.style.left = '65%';
        black.style.width = '70%';
        black.dataset.note = blackMidi;
        black.onmousedown = (e) => { e.preventDefault(); noteOn(blackMidi); black.classList.add('pressed'); };
        black.onmouseup = () => { noteOff(blackMidi); black.classList.remove('pressed'); };
        black.onmouseleave = () => { noteOff(blackMidi); black.classList.remove('pressed'); };
        wrapper.appendChild(black);
      }
      kb.appendChild(wrapper);
    }
  }
}

function noteOn(note) {
  const ch = +document.getElementById('kb-channel').value;
  const vel = +document.getElementById('velocity').value;
  cmd('/api/note-on', {channel: ch, note, velocity: vel});
}

function noteOff(note) {
  const ch = +document.getElementById('kb-channel').value;
  cmd('/api/note-off', {channel: ch, note});
}

function shiftOctave(d) {
  currentOctave = Math.max(0, Math.min(8, currentOctave + d));
  document.getElementById('octave-display').textContent = currentOctave;
  buildKeyboard();
}

function allNotesOff() {
  const ch = +document.getElementById('kb-channel').value;
  cmd('/api/all-notes-off', {channel: ch});
}

// Computer keyboard mapping
const KEY_MAP = {
  'a': 0, 'w': 1, 's': 2, 'e': 3, 'd': 4, 'f': 5, 't': 6,
  'g': 7, 'y': 8, 'h': 9, 'u': 10, 'j': 11, 'k': 12
};
const keysDown = new Set();

document.addEventListener('keydown', (e) => {
  if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return;
  const n = KEY_MAP[e.key.toLowerCase()];
  if (n !== undefined && !keysDown.has(e.key.toLowerCase())) {
    keysDown.add(e.key.toLowerCase());
    noteOn(currentOctave * 12 + n);
  }
  if (e.key === 'z') shiftOctave(-1);
  if (e.key === 'x') shiftOctave(1);
});

document.addEventListener('keyup', (e) => {
  const n = KEY_MAP[e.key.toLowerCase()];
  if (n !== undefined) {
    keysDown.delete(e.key.toLowerCase());
    noteOff(currentOctave * 12 + n);
  }
});

// --- MIDI Player ---
let playlist = [];
let selectedTrack = -1;
let currentPlayingTrack = -1;

async function loadPlaylist() {
  try {
    const r = await cmd('/api/player/playlist', {});
    if (r && r.ok) {
      playlist = r.result;
      renderPlaylist();
    }
  } catch(e) {}
}

function renderPlaylist() {
  const container = document.getElementById('playlist-container');
  if (!playlist || playlist.length === 0) {
    container.innerHTML = '<div style="padding:12px; color:var(--text-dim); text-align:center; font-size:0.8em;">No MIDI files found in library</div>';
    return;
  }
  container.innerHTML = '';
  playlist.forEach((track, i) => {
    const item = document.createElement('div');
    item.className = 'pl-item' + (i === selectedTrack ? ' active' : '') + (i === currentPlayingTrack ? ' playing' : '');
    item.id = 'pl-' + i;
    item.ondblclick = () => { selectedTrack = i; playerPlaySelected(); };
    item.onclick = () => { selectedTrack = i; renderPlaylist(); };

    // Parse "Game - Title" format
    const parts = track.name.split(' - ');
    const game = parts.length > 1 ? parts[0] : '';
    const title = parts.length > 1 ? parts.slice(1).join(' - ') : track.name;

    item.innerHTML = `
      <span class="pl-num">${i + 1}</span>
      ${game ? `<span class="pl-game">${game}</span>` : ''}
      <span class="pl-title">${title}</span>
      <span class="pl-playing-badge">PLAYING</span>`;
    container.appendChild(item);
  });
}

async function playerPlaySelected() {
  if (selectedTrack < 0 && playlist.length > 0) selectedTrack = 0;
  if (selectedTrack < 0 || selectedTrack >= playlist.length) return;
  currentPlayingTrack = selectedTrack;
  const track = playlist[selectedTrack];
  await cmd('/api/player/play', {file: track.file});
  document.getElementById('now-playing').style.display = '';
  document.getElementById('np-name').textContent = track.name;
  renderPlaylist();
}

async function playerStop() {
  await cmd('/api/player/stop', {});
  currentPlayingTrack = -1;
  document.getElementById('now-playing').style.display = 'none';
  renderPlaylist();
}

async function playerPause() {
  await cmd('/api/player/pause', {});
}

function playerNext() {
  if (playlist.length === 0) return;
  selectedTrack = (selectedTrack + 1) % playlist.length;
  playerPlaySelected();
}

function playerPrev() {
  if (playlist.length === 0) return;
  selectedTrack = (selectedTrack - 1 + playlist.length) % playlist.length;
  playerPlaySelected();
}

function formatTime(s) {
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return m + ':' + (sec < 10 ? '0' : '') + sec;
}

async function pollPlayerStatus() {
  try {
    const r = await fetch('/api/player/status');
    const data = await r.json();
    const statusEl = document.getElementById('player-status');
    const statusMap = {playing: 'Playing', paused: 'Paused', stopped: 'Stopped'};
    statusEl.textContent = statusMap[data.status] || data.status;
    statusEl.style.color = data.status === 'playing' ? 'var(--green)' :
                           data.status === 'paused' ? 'var(--orange)' : 'var(--text-dim)';

    if (data.status === 'playing' || data.status === 'paused') {
      document.getElementById('now-playing').style.display = '';
      document.getElementById('np-time').textContent = formatTime(data.position);
      document.getElementById('np-duration').textContent = formatTime(data.duration);
      const pct = data.duration > 0 ? (data.position / data.duration * 100) : 0;
      document.getElementById('np-progress').style.width = pct + '%';
      if (data.track_name) {
        document.getElementById('np-name').textContent = data.track_name;
      }
    } else if (data.status === 'stopped' && currentPlayingTrack >= 0) {
      // Track finished - auto-advance
      currentPlayingTrack = -1;
      document.getElementById('now-playing').style.display = 'none';
      renderPlaylist();
    }
  } catch(e) {}
}

// --- Init ---
window.addEventListener('load', () => {
  const saved = localStorage.getItem('mt32pi-ip');
  if (saved) {
    document.getElementById('ip-input').value = saved;
  }
  buildMixer();
  buildKeyboard();
  buildSFList([]);
  buildInstrumentList();
  loadPlaylist();

  // Poll activity log every 500ms
  setInterval(pollActivity, 500);
  // Poll player status every 500ms
  setInterval(pollPlayerStatus, 500);
});
</script>
</body>
</html>
"""

if __name__ == "__main__":
    # Scan SoundFonts on startup if IP provided
    if MT32_PI_IP:
        print(f"Target: {MT32_PI_IP}:{MT32_PI_PORT}")
        threading.Thread(target=scan_soundfonts, daemon=True).start()
        threading.Thread(target=scan_roms, daemon=True).start()
    else:
        print("No IP specified - set it from the web UI or pass as argument")
        print(f"Usage: python3 {sys.argv[0]} <mt32-pi-ip-address>")

    # Scan MIDI library
    pl = scan_midi_library()
    print(f"MIDI library: {MIDI_DIR} ({len(pl)} tracks)")

    print(f"\n  Open http://localhost:{WEB_PORT} in your browser\n")

    server = HTTPServer(("0.0.0.0", WEB_PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()
