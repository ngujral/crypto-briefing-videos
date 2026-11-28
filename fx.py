"""fx.py - motion & sound helpers for the daily Crypto Market Briefing.

Frames are 1280x720: top panel y 0-539, caption band y 540-719.
All functions shell out to ffmpeg; clips are 30 fps H.264, no audio.

    import sys; sys.path.insert(0, "<dir>"); import fx
    fx.still_clip("frame.png", 9.4, "c07.mp4")                  # slow zoom on top panel + soft fade-in
    fx.chart_clip(vals, labels, "frame.png", 9.4, "c08.mp4",     # line draws itself in ~2 s, then holds
                  color="#F7931A", title="BTC • 30 days", support=58000, resistance=65000, fmt="${:,.0f}")
    fx.concat(["c01.mp4", ...], "video_noaudio.mp4")
    fx.music_bed(total_seconds, "music.wav")                     # original synthesized ambient pad (no copyright)
    fx.finish("video_noaudio.mp4", "voice.wav", "music.wav", "final.mp4",
              sections=[(0.0, "HOOK"), (7.9, "BITCOIN"), ...])   # ducked music + progress bar + section ticks
"""
import os, subprocess, tempfile, shutil
import numpy as np

BG = "#090C13"; CARD = "#101725"; BORDER = "#222935"; TXT = "#E6EAF0"; MUT = "#8C94A0"
GOLD = "#EAB308"; FPS = 30


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr[-1500:])


def still_clip(frame_png, dur, out, zoom=0.035, fade=0.25):
    """Slow push-in on the top panel only (caption band stays still), plus a short fade from BG."""
    n = max(1, int(round(dur * FPS)))
    z = f"1+{zoom}*on/{n}"
    flt = (
        f"[0:v]split[a][b];"
        f"[a]crop=1280:540:0:0,scale=2560:1080,"
        f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1280x540:fps={FPS}[top];"
        f"[b]crop=1280:180:0:540,loop=loop={n}:size=1:start=0,setpts=N/{FPS}/TB,fps={FPS}[bot];"
        f"[top][bot]vstack,fade=t=in:st=0:d={fade}:color=0x090C13,format=yuv420p[v]"
    )
    _run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", frame_png,
          "-filter_complex", flt, "-map", "[v]", "-frames:v", str(n), "-r", str(FPS),
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", out])


def chart_clip(values, labels, frame_png, dur, out, color="#F7931A", title="", support=None,
               resistance=None, fmt="${:,.0f}", draw_seconds=2.0):
    """Animated line chart in the top panel; the line draws itself over draw_seconds, then holds.
    Caption band is taken from frame_png (bottom 180 px)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    from PIL import Image

    tmp = tempfile.mkdtemp()
    v = np.asarray(values, float)
    x = np.arange(len(v))
    nd = max(2, int(draw_seconds * FPS))
    lo, hi = v.min(), v.max()
    for s in (support, resistance):
        if s is not None:
            lo, hi = min(lo, s), max(hi, s)
    pad = (hi - lo) * 0.12 or 1
    band = Image.open(frame_png).convert("RGB").crop((0, 540, 1280, 720))

    fig = plt.figure(figsize=(12.8, 5.4), dpi=100, facecolor=BG)
    ax = fig.add_axes([0.08, 0.12, 0.88, 0.74], facecolor=CARD)
    for sp in ax.spines.values():
        sp.set_color(BORDER)
    ax.tick_params(colors=MUT, labelsize=13)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: fmt.format(y)))
    step = max(1, len(labels) // 6)
    ax.set_xticks(x[::step]); ax.set_xticklabels([labels[i] for i in x[::step]])
    ax.grid(color=BORDER, lw=0.8)
    ax.set_xlim(0, len(v) - 1); ax.set_ylim(lo - pad, hi + pad)
    fig.text(0.08, 0.92, title, color=GOLD, fontsize=20, fontweight="bold")
    for lvl, c, name in ((support, "#22C55E", "Support"), (resistance, "#EF4444", "Resistance")):
        if lvl is not None:
            ax.axhline(lvl, color=c, ls="--", lw=1.6)
            ax.text(0.3, lvl, f"{name} {fmt.format(lvl)}", color=c, fontsize=13,
                    va="bottom", ha="left", fontweight="bold")
    line, = ax.plot([], [], color=color, lw=3.2)
    fill = [None]
    dot, = ax.plot([], [], "o", color=color, ms=9)
    lab = ax.text(0, 0, "", color=TXT, fontsize=15, fontweight="bold", ha="left", va="bottom")

    for f in range(nd + 1):
        p = (f / nd)
        p = 1 - (1 - p) ** 3  # ease-out
        t = p * (len(v) - 1)
        k = int(np.floor(t))
        xs = list(x[:k + 1]); ys = list(v[:k + 1])
        if k < len(v) - 1:
            fr = t - k
            xs.append(t); ys.append(v[k] + (v[k + 1] - v[k]) * fr)
        line.set_data(xs, ys)
        if fill[0] is not None:
            fill[0].remove()
        fill[0] = ax.fill_between(xs, ys, lo - pad, color=color, alpha=0.12)
        dot.set_data([xs[-1]], [ys[-1]])
        lab.set_position((min(xs[-1], len(v) - 1) - (len(v) * 0.12 if xs[-1] > len(v) * 0.8 else 0), ys[-1] + pad * 0.15))
        lab.set_text(fmt.format(ys[-1]))
        fig.canvas.draw()
        top = Image.frombuffer("RGBA", fig.canvas.get_width_height(), fig.canvas.buffer_rgba()).convert("RGB")
        im = Image.new("RGB", (1280, 720)); im.paste(top, (0, 0)); im.paste(band, (0, 540))
        im.save(os.path.join(tmp, f"f{f:04d}.png"))
    plt.close(fig)
    n = max(1, int(round(dur * FPS)))
    hold = max(0, n - (nd + 1))
    _run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", os.path.join(tmp, "f%04d.png"),
          "-vf", f"tpad=stop_mode=clone:stop={hold},fade=t=in:st=0:d=0.25:color=0x090C13,format=yuv420p",
          "-frames:v", str(n), "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", out])
    shutil.rmtree(tmp)


def concat(clips, out):
    lst = out + ".txt"
    with open(lst, "w") as fh:
        for c in clips:
            fh.write(f"file '{os.path.abspath(c)}'\n")
    _run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
    os.remove(lst)


def music_bed(seconds, out, sr=24000, seed=None):
    """Original, synthesized ambient pad (A minor progression), soft and slow. Royalty-free by construction."""
    rng = np.random.default_rng(seed)
    chords = [[57, 60, 64, 69], [53, 57, 60, 65], [48, 52, 55, 60], [55, 59, 62, 67]]  # Am F C G
    if rng.random() < 0.5:
        chords = [[57, 60, 64, 69], [52, 55, 59, 64], [53, 57, 60, 65], [55, 59, 62, 67]]  # Am Em F G
    bar = 8.0
    n = int(seconds * sr) + sr
    t = np.arange(int(bar * sr)) / sr
    env = np.minimum(1, t / 2.5) * np.minimum(1, (bar - t) / 2.5)
    out_sig = np.zeros(n + int(bar * sr))
    i = 0; pos = 0
    while pos < n:
        seg = np.zeros_like(t)
        for m in chords[i % len(chords)]:
            f = 440 * 2 ** ((m - 69) / 12)
            for det in (-0.6, 0.6):
                seg += np.sin(2 * np.pi * (f + det) * t + rng.random() * 6.28) * 0.5
            seg += 0.25 * np.sin(2 * np.pi * f / 2 * t)
        seg *= env
        out_sig[pos:pos + len(seg)] += seg
        pos += int((bar - 2.5) * sr)  # overlap for smooth crossfades
        i += 1
    sig = out_sig[:n]
    # gentle low-pass (moving average) and slow tremolo
    k = 12
    sig = np.convolve(sig, np.ones(k) / k, mode="same")
    sig *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.07 * np.arange(len(sig)) / sr)
    sig = sig / (np.abs(sig).max() + 1e-9) * 0.5
    fade = int(3 * sr)
    sig[-fade:] *= np.linspace(1, 0, fade)
    sig[:sr] *= np.linspace(0, 1, sr)
    import soundfile as sf
    sf.write(out, sig[: int(seconds * sr)].astype(np.float32), sr)


def finish(video, voice_wav, music_wav, out, sections=None, music_db=-21, crf=24):
    """Mux voice + ducked music bed, and draw a progress bar (with section ticks) at the very bottom."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                voice_wav], capture_output=True, text=True).stdout.strip())
    vf = [f"drawbox=x=0:y=714:w=1280:h=6:color=0x222935:t=fill",
          f"drawbox=x=0:y=714:w='1280*t/{dur:.3f}':h=6:color=0xEAB308:t=fill"]
    for st, _name in (sections or [])[1:]:
        xx = int(1280 * st / dur)
        vf.append(f"drawbox=x={max(0, xx - 1)}:y=710:w=2:h=10:color=0x8C94A0:t=fill")
    af = (f"[2:a]volume={music_db}dB,aformat=channel_layouts=mono[m];"
          f"[1:a]aformat=channel_layouts=mono,asplit[v1][v2];"
          f"[m][v2]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=600[md];"
          f"[v1][md]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    _run(["ffmpeg", "-v", "error", "-y", "-i", video, "-i", voice_wav, "-i", music_wav,
          "-filter_complex", af + ";[0:v]" + ",".join(vf) + "[v]", "-map", "[v]", "-map", "[a]",
          "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", str(crf),
          "-c:a", "aac", "-b:a", "128k", "-shortest", out])


def add_music(video, music_wav, out, music_db=-23):
    """For Shorts (any size): keep video, mix a ducked music bed under the existing voice track."""
    af = (f"[1:a]volume={music_db}dB,aformat=channel_layouts=mono[m];"
          f"[0:a]aformat=channel_layouts=mono,asplit[v1][v2];"
          f"[m][v2]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=600[md];"
          f"[v1][md]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    _run(["ffmpeg", "-v", "error", "-y", "-i", video, "-i", music_wav, "-filter_complex", af,
          "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", out])
