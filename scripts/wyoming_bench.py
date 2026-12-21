#!/usr/bin/env python3
"""Time Wyoming TTS and STT from inside HA (e.g. the SSH add-on), standard library only.

  python3 wyoming_bench.py tts HOST:PORT VOICE "text" out.wav      -> synthesize, report time to first audio + total
  python3 wyoming_bench.py stt HOST:PORT LANG in.wav [repeats]     -> transcribe, report text + seconds after audio-stop

Audio for STT must be 16 kHz 16-bit mono WAV (TTS output is resampled crudely if not).
"""
import array, json, socket, sys, time, wave

def send(sock, type_, data=None, payload=b""):
    hdr = {"type": type_, "data": data or {}}
    if payload:
        hdr["payload_length"] = len(payload)
    sock.sendall((json.dumps(hdr) + "\n").encode() + payload)

def recv(f):
    line = f.readline()
    if not line:
        return None, None, b""
    hdr = json.loads(line)
    data = hdr.get("data") or {}
    if hdr.get("data_length"):
        data.update(json.loads(f.read(hdr["data_length"])))
    payload = f.read(hdr["payload_length"]) if hdr.get("payload_length") else b""
    return hdr["type"], data, payload

def connect(addr):
    host, port = addr.rsplit(":", 1)
    s = socket.create_connection((host, int(port)), timeout=120)
    return s, s.makefile("rb")

def tts(addr, voice, text, out):
    s, f = connect(addr)
    t0 = time.monotonic(); first = None; audio = b""; rate = width = ch = None
    send(s, "synthesize", {"text": text, "voice": {"name": voice}})
    while True:
        t, d, p = recv(f)
        if t is None or t == "audio-stop":
            break
        if t == "audio-start":
            rate, width, ch = d["rate"], d["width"], d["channels"]
        elif t == "audio-chunk":
            first = first or time.monotonic()
            audio += p
    total = time.monotonic() - t0
    if rate != 16000:  # 16-bit mono assumed (Piper): linear resample to 16 kHz
        src = array.array("h", audio); n = int(len(src) * 16000 / rate)
        dst = array.array("h", (src[min(int(i * rate / 16000), len(src) - 1)] for i in range(n)))
        audio = dst.tobytes()
    with wave.open(out, "wb") as w:
        w.setnchannels(ch); w.setsampwidth(width); w.setframerate(16000); w.writeframes(audio)
    print(json.dumps({"first_audio_s": round((first or time.monotonic()) - t0, 3), "total_s": round(total, 3),
                      "audio_s": round(len(audio) / (2 * 16000), 2)}))

def stt(addr, lang, path, repeats=1):
    with wave.open(path, "rb") as w:
        rate, width, ch, pcm = w.getframerate(), w.getsampwidth(), w.getnchannels(), w.readframes(w.getnframes())
    for i in range(repeats):
        s, f = connect(addr)
        send(s, "transcribe", {"language": lang})
        send(s, "audio-start", {"rate": rate, "width": width, "channels": ch})
        step = rate * width * ch // 25  # 40 ms like the tablet
        for o in range(0, len(pcm), step):
            send(s, "audio-chunk", {"rate": rate, "width": width, "channels": ch}, pcm[o:o + step])
        t0 = time.monotonic()
        send(s, "audio-stop")
        while True:
            t, d, _ = recv(f)
            if t is None or t == "transcript":
                break
        print(json.dumps({"run": i + 1, "after_stop_s": round(time.monotonic() - t0, 3), "text": (d or {}).get("text")}, ensure_ascii=False))
        s.close()

if __name__ == "__main__":
    a = sys.argv
    if a[1] == "tts":
        tts(a[2], a[3], a[4], a[5])
    else:
        stt(a[2], a[3], a[4], int(a[5]) if len(a) > 5 else 1)
