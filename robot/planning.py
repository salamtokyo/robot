"""Lecture et contrôle du planning (planning.csv + legendes/ + medias/)."""
import csv
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PARIS = ZoneInfo("Europe/Paris")
TYPES = {"reel", "carrousel", "image"}
STATUTS = {"pret", "brouillon", "annule"}
IMG_EXT = {".jpg", ".jpeg"}
VID_EXT = {".mp4", ".mov"}


def load(root=None):
    root = root or ROOT
    rows = []
    with open(root / "planning.csv", newline="", encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            if not r.get("id") or r["id"].startswith("#"):
                continue
            r["_ligne"] = i
            rows.append(r)
    return rows


def when(row):
    return datetime.strptime(f"{row['date']} {row['heure']}", "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)


def files(row, root=None):
    root = root or ROOT
    d = root / "medias" / row["id"]
    allf = sorted(p for p in d.iterdir() if p.is_file()) if d.is_dir() else []
    images = [p for p in allf if p.suffix.lower() in IMG_EXT and p.stem.lower() != "cover"]
    videos = [p for p in allf if p.suffix.lower() in VID_EXT]
    cover = next((p for p in allf if p.stem.lower() == "cover" and p.suffix.lower() in IMG_EXT), None)
    alt = d / "alt.txt"
    alts = alt.read_text(encoding="utf-8").splitlines() if alt.exists() else []
    items = sorted(images + videos) if row["type"] == "carrousel" else None
    return {"images": images, "videos": videos, "cover": cover, "alts": alts, "items": items}


def caption(row, root=None):
    root = root or ROOT
    p = root / "legendes" / f"{row['id']}.txt"
    return p.read_text(encoding="utf-8").strip() if p.exists() else None


def load_state(root=None):
    root = root or ROOT
    p = root / "etat" / "publies.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_state(state, root=None):
    root = root or ROOT
    p = root / "etat" / "publies.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _image_problems(p):
    out = []
    size = p.stat().st_size
    if size > 8 * 1024 * 1024:
        out.append(f"{p.name} : {size/1e6:.1f} Mo (max 8 Mo)")
    try:
        from PIL import Image
        with Image.open(p) as im:
            if im.format != "JPEG":
                out.append(f"{p.name} : format {im.format}, il faut du JPEG")
            w, h = im.size
            ratio = w / h
            if ratio < 0.8 - 0.005 or ratio > 1.91 + 0.005:
                out.append(f"{p.name} : ratio {w}x{h} hors 4:5 à 1,91:1")
    except ImportError:
        pass
    return out


def _video_problems(p):
    out = []
    size = p.stat().st_size
    if size > 300 * 1024 * 1024:
        out.append(f"{p.name} : {size/1e6:.0f} Mo (max 300 Mo)")
    import shutil
    import subprocess
    if shutil.which("ffprobe"):
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                "format=duration:stream=codec_type,codec_name,width,height",
                                "-of", "json", str(p)], capture_output=True, text=True, timeout=60)
            info = json.loads(r.stdout or "{}")
            dur = float(info.get("format", {}).get("duration", 0))
            if dur and not 3 <= dur <= 900:
                out.append(f"{p.name} : durée {dur:.1f} s (3 s à 15 min)")
            for s in info.get("streams", []):
                if s.get("codec_type") == "video":
                    if s.get("codec_name") not in ("h264", "hevc"):
                        out.append(f"{p.name} : codec vidéo {s.get('codec_name')} (H.264 ou HEVC)")
                    if (s.get("width") or 0) > 1920:
                        out.append(f"{p.name} : largeur {s.get('width')} px (max 1920)")
                if s.get("codec_type") == "audio" and s.get("codec_name") != "aac":
                    out.append(f"{p.name} : audio {s.get('codec_name')} (AAC attendu)")
        except Exception as e:  # ffprobe absent ou fichier illisible
            out.append(f"{p.name} : lecture impossible ({e})")
    return out


def check(row, root=None):
    """Renvoie la liste des problèmes qui empêcheraient la publication."""
    root = root or ROOT
    pb = []
    if row.get("type") not in TYPES:
        pb.append(f"type « {row.get('type')} » inconnu ({', '.join(sorted(TYPES))})")
        return pb
    if row.get("statut", "pret") not in STATUTS:
        pb.append(f"statut « {row.get('statut')} » inconnu ({', '.join(sorted(STATUTS))})")
    try:
        when(row)
    except ValueError:
        pb.append("date/heure invalides (AAAA-MM-JJ et HH:MM)")
    cap = caption(row, root)
    if cap is None:
        pb.append(f"légende manquante : legendes/{row['id']}.txt")
    else:
        if len(cap) > 2200:
            pb.append(f"légende de {len(cap)} caractères (max 2 200)")
        if len(re.findall(r"#\w", cap)) > 30:
            pb.append("plus de 30 hashtags")
        if len(re.findall(r"@\w", cap)) > 20:
            pb.append("plus de 20 mentions @")
    f = files(row, root)
    if row["type"] == "reel":
        if len(f["videos"]) != 1:
            pb.append(f"un reel demande exactement 1 vidéo dans medias/{row['id']}/ (trouvé {len(f['videos'])})")
        for v in f["videos"]:
            pb += _video_problems(v)
        if f["cover"]:
            pb += [x for x in _image_problems(f["cover"]) if "ratio" not in x]
    elif row["type"] == "image":
        if len(f["images"]) != 1 or f["videos"]:
            pb.append(f"une image demande exactement 1 JPEG dans medias/{row['id']}/")
        for p in f["images"]:
            pb += _image_problems(p)
    else:
        n = len(f["items"])
        if not 2 <= n <= 20:
            pb.append(f"un carrousel demande 2 à 20 fichiers (trouvé {n})")
        for p in f["items"]:
            pb += _image_problems(p) if p.suffix.lower() in IMG_EXT else _video_problems(p)
    return pb
