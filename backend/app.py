#!/usr/bin/env python3
"""Reen API and local development server."""
import json
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import subprocess
import tempfile
import http.cookies
import html
import time
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
import uuid
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
DB_PATH = BACKEND_DIR / "reen.sqlite3"
MEDIA_DIR = BACKEND_DIR / "media"
PORT = int(os.environ.get("REEN_PORT", "8765"))
PASSWORD_ITERATIONS = 310000
DISCOVERY_CACHE = {}
DISCOVERY_CACHE_TTL = 600


class GeminiTemporaryError(RuntimeError):
    """A retryable network or rate-limit issue while a Gemini job is still alive."""


class PostgresConnection:
    """Keep the existing SQLite-style query calls working with PostgreSQL."""
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, parameters=()):
        return self.connection.execute(sql.replace("?", "%s"), parameters)

    def executemany(self, sql, parameters):
        cursor = self.connection.cursor()
        cursor.executemany(sql.replace("?", "%s"), parameters)
        return cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.connection.rollback() if exc_type else self.connection.commit()
        finally:
            self.connection.close()
        return False


def db():
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("The production database driver is missing. Redeploy with backend requirements installed.") from exc
        return PostgresConnection(psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10))
    if os.environ.get("VERCEL"):
        raise RuntimeError("Reen's database is not connected yet. Add DATABASE_URL in the Vercel project settings.")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def is_postgres():
    return bool(os.environ.get("DATABASE_URL"))


def script_ai_config():
    """Return the configured script provider, using OpenRouter by default."""
    provider = os.environ.get("REEN_SCRIPT_PROVIDER", "openrouter").strip().lower()
    if provider == "openrouter":
        return {
            "provider": provider,
            "key": os.environ.get("OPENROUTER_API_KEY", "").strip(),
            "model": os.environ.get("REEN_OPENROUTER_MODEL", "nvidia/nemotron-3.5-super-vl:free").strip(),
            "url": "https://openrouter.ai/api/v1/responses",
        }
    if provider == "openai":
        return {
            "provider": provider,
            "key": os.environ.get("OPENAI_API_KEY", "").strip(),
            "model": os.environ.get("OPENAI_MODEL", "gpt-6.2-sol").strip(),
            "url": "https://api.openai.com/v1/responses",
        }
    return {"provider": provider, "key": "", "model": "", "url": ""}


def script_ai_enabled():
    return bool(script_ai_config()["key"])


def init_db():
    with db() as c:
        if os.environ.get("DATABASE_URL"):
            # Serialize cold-start schema creation across concurrent serverless instances.
            c.execute("SELECT pg_advisory_xact_lock(782314509127)")
            c.execute("CREATE TABLE IF NOT EXISTS users (id BIGSERIAL PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)")
            c.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub TEXT")
            c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google_sub_unique ON users(google_sub)")
            c.execute("CREATE TABLE IF NOT EXISTS workspaces (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS memberships (workspace_id BIGINT NOT NULL REFERENCES workspaces(id), user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, role TEXT NOT NULL CHECK(role IN ('owner','admin','editor','viewer')), created_at TEXT NOT NULL, PRIMARY KEY(workspace_id,user_id))")
            c.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at TEXT NOT NULL, created_at TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS youtube_channels (user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, channel_id TEXT NOT NULL, channel_title TEXT NOT NULL, access_token TEXT NOT NULL, refresh_token TEXT NOT NULL, expires_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS settings (workspace_id BIGINT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(workspace_id,key))")
            c.execute("CREATE TABLE IF NOT EXISTS stories (id BIGSERIAL PRIMARY KEY, workspace_id BIGINT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE, title TEXT NOT NULL, format TEXT NOT NULL DEFAULT 'Long-form · 6–8 minutes', status TEXT NOT NULL DEFAULT 'Idea', sources TEXT NOT NULL DEFAULT '[]', script TEXT NOT NULL DEFAULT '', publish_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, voiceover_path TEXT NOT NULL DEFAULT '', video_path TEXT NOT NULL DEFAULT '', characters_json TEXT NOT NULL DEFAULT '[]', voice_style TEXT NOT NULL DEFAULT 'documentary')")
            c.execute("CREATE TABLE IF NOT EXISTS video_jobs (id TEXT PRIMARY KEY, workspace_id BIGINT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE, story_id BIGINT NOT NULL REFERENCES stories(id) ON DELETE CASCADE, status TEXT NOT NULL, resolution TEXT NOT NULL, duration REAL NOT NULL, estimate_usd REAL NOT NULL, scenes_json TEXT NOT NULL, interactions_json TEXT NOT NULL DEFAULT '[]', clips_json TEXT NOT NULL DEFAULT '[]', error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, provider TEXT NOT NULL DEFAULT 'gemini', provider_job_id TEXT NOT NULL DEFAULT '')")
            c.execute("ALTER TABLE video_jobs ADD COLUMN IF NOT EXISTS provider TEXT NOT NULL DEFAULT 'gemini'")
            c.execute("ALTER TABLE video_jobs ADD COLUMN IF NOT EXISTS provider_job_id TEXT NOT NULL DEFAULT ''")
            defaults = {"niche": "Unsolved history and forgotten places", "audience": "Curious adults who enjoy well-researched stories", "region": "US", "language": "English", "schedule": "Friday · 6:00 PM", "niche_selected": "true"}
            for workspace in c.execute("SELECT id FROM workspaces").fetchall():
                for key, value in defaults.items():
                    c.execute("INSERT INTO settings(workspace_id,key,value) VALUES(?,?,?) ON CONFLICT(workspace_id,key) DO NOTHING", (workspace["id"], key, value))
            return
        c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)")
        user_cols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        if "google_sub" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google_sub_unique ON users(google_sub)")
        c.execute("CREATE TABLE IF NOT EXISTS workspaces (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created_at TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS memberships (workspace_id INTEGER NOT NULL REFERENCES workspaces(id), user_id INTEGER NOT NULL REFERENCES users(id), role TEXT NOT NULL CHECK(role IN ('owner','admin','editor','viewer')), created_at TEXT NOT NULL, PRIMARY KEY(workspace_id,user_id))")
        c.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at TEXT NOT NULL, created_at TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS youtube_channels (user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, channel_id TEXT NOT NULL, channel_title TEXT NOT NULL, access_token TEXT NOT NULL, refresh_token TEXT NOT NULL, expires_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        c.execute("INSERT OR IGNORE INTO workspaces(id,name,created_at) VALUES(1,'Legacy workspace',?)", (datetime.now(timezone.utc).isoformat(),))
        c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        cols = [r[1] for r in c.execute("PRAGMA table_info(settings)")]
        if "workspace_id" not in cols:
            c.execute("ALTER TABLE settings RENAME TO settings_legacy")
            c.execute("CREATE TABLE settings (workspace_id INTEGER NOT NULL REFERENCES workspaces(id), key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(workspace_id,key))")
            c.execute("INSERT INTO settings(workspace_id,key,value) SELECT 1,key,value FROM settings_legacy")
            c.execute("DROP TABLE settings_legacy")
        c.execute("CREATE TABLE IF NOT EXISTS stories (id INTEGER PRIMARY KEY AUTOINCREMENT, workspace_id INTEGER NOT NULL REFERENCES workspaces(id), title TEXT NOT NULL, format TEXT NOT NULL DEFAULT 'Long-form · 6–8 minutes', status TEXT NOT NULL DEFAULT 'Idea', sources TEXT NOT NULL DEFAULT '[]', script TEXT NOT NULL DEFAULT '', publish_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS video_jobs (id TEXT PRIMARY KEY, workspace_id INTEGER NOT NULL REFERENCES workspaces(id), story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE, status TEXT NOT NULL, resolution TEXT NOT NULL, duration REAL NOT NULL, estimate_usd REAL NOT NULL, scenes_json TEXT NOT NULL, interactions_json TEXT NOT NULL DEFAULT '[]', clips_json TEXT NOT NULL DEFAULT '[]', error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, provider TEXT NOT NULL DEFAULT 'gemini', provider_job_id TEXT NOT NULL DEFAULT '')")
        video_cols = [r[1] for r in c.execute("PRAGMA table_info(video_jobs)")]
        if "provider" not in video_cols:
            c.execute("ALTER TABLE video_jobs ADD COLUMN provider TEXT NOT NULL DEFAULT 'gemini'")
        if "provider_job_id" not in video_cols:
            c.execute("ALTER TABLE video_jobs ADD COLUMN provider_job_id TEXT NOT NULL DEFAULT ''")
        story_cols = [r[1] for r in c.execute("PRAGMA table_info(stories)")]
        if "workspace_id" not in story_cols:
            c.execute("ALTER TABLE stories ADD COLUMN workspace_id INTEGER NOT NULL DEFAULT 1 REFERENCES workspaces(id)")
        if "voiceover_path" not in story_cols:
            c.execute("ALTER TABLE stories ADD COLUMN voiceover_path TEXT NOT NULL DEFAULT ''")
        if "video_path" not in story_cols:
            c.execute("ALTER TABLE stories ADD COLUMN video_path TEXT NOT NULL DEFAULT ''")
        if "characters_json" not in story_cols:
            c.execute("ALTER TABLE stories ADD COLUMN characters_json TEXT NOT NULL DEFAULT '[]'")
        if "voice_style" not in story_cols:
            c.execute("ALTER TABLE stories ADD COLUMN voice_style TEXT NOT NULL DEFAULT 'documentary'")
        defaults = {"niche": "Unsolved history and forgotten places", "audience": "Curious adults who enjoy well-researched stories", "region": "US", "language": "English", "schedule": "Friday · 6:00 PM", "niche_selected": "true"}
        for workspace in c.execute("SELECT id FROM workspaces").fetchall():
            for k, v in defaults.items():
                c.execute("INSERT INTO settings(workspace_id,key,value) VALUES(?,?,?) ON CONFLICT(workspace_id,key) DO NOTHING", (workspace["id"],k,v))


def settings_dict(workspace_id):
    with db() as c:
        return {r["key"]: r["value"] for r in c.execute("SELECT key,value FROM settings WHERE workspace_id=?", (workspace_id,))}


def story_dict(r):
    d = dict(r)
    d["sources"] = json.loads(d["sources"] or "[]")
    d["characters"] = json.loads(d.pop("characters_json", "[]") or "[]")
    d["has_voiceover"] = bool(d.pop("voiceover_path", ""))
    video_path = d.pop("video_path", "")
    d["has_video"] = bool(video_path)
    d["video_type"] = "video/mp4" if str(video_path).lower().endswith(".mp4") else "video/webm"
    return d


def media_path(workspace_id, story_id, ext):
    folder = MEDIA_DIR / ("workspace_" + str(workspace_id))
    folder.mkdir(parents=True, exist_ok=True)
    return folder / ("story_" + str(story_id) + "." + ext)


def media_upload(workspace_id, story_id, ext, content, content_type):
    if os.environ.get("VERCEL"):
        pathname = "reen/workspaces/%s/stories/%s.%s" % (workspace_id, story_id, ext)
        try:
            from vercel.blob import sync as blob
            result = blob.put_blob(pathname, content, access="private", content_type=content_type, allow_overwrite=True)
            return result.url
        except Exception as error:
            print("[reen] private blob upload failed:", repr(error))
            raise RuntimeError("Private Vercel Blob is not connected to this project. Connect the store to Reen and redeploy.") from error
    file_path = media_path(workspace_id, story_id, ext)
    file_path.write_bytes(content)
    return str(file_path)


def media_read(storage_path):
    if str(storage_path).startswith("https://"):
        try:
            from vercel.blob import sync as blob
            result = blob.get_blob(storage_path, access="private")
            return result.body[:150_000_001]
        except Exception as error:
            print("[reen] private blob download failed:", repr(error))
            raise RuntimeError("Could not read private media from Vercel Blob. Check the store connection.") from error
    file_path = Path(storage_path)
    if not file_path.is_file():
        raise FileNotFoundError(storage_path)
    return file_path.read_bytes()


def media_delete(storage_path):
    if not storage_path:
        return
    if str(storage_path).startswith("https://"):
        try:
            from vercel.blob import sync as blob
            blob.delete_blob(storage_path)
        except Exception as error:
            print("[reen] private blob cleanup failed:", repr(error))
        return
    try:
        Path(storage_path).unlink(missing_ok=True)
    except OSError:
        pass


def json2video_api(api_key, path, method="GET", body=None, timeout=45):
    headers = {"x-api-key": api_key, "Accept": "application/json"}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request("https://api.json2video.com/v2/" + path.lstrip("/"), data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(2_000_000)
    except urllib.error.HTTPError as error:
        detail = error.read(1600).decode("utf-8", "replace")
        print("[reen] JSON2Video API request failed:", error.code, detail)
        raise RuntimeError("JSON2Video request failed (HTTP %d). Check the API key, account credits, and render settings." % error.code) from error
    except urllib.error.URLError as error:
        raise RuntimeError("Could not reach JSON2Video. Try again shortly.") from error
    try:
        return json.loads(raw or b"{}")
    except json.JSONDecodeError as error:
        raise RuntimeError("JSON2Video returned an unreadable response.") from error


def json2video_upload_audio(api_key, audio, story_id, job_id):
    name = "reen-story-%s-%s.mp3" % (story_id, job_id.replace("-", ""))
    result = json2video_api(api_key, "media/file", "POST", {"name": name, "contentType": "audio/mpeg", "size": len(audio), "folder": "temp"})
    upload_url, file_url = result.get("uploadUrl"), result.get("fileUrl")
    if not upload_url or not file_url:
        raise RuntimeError("JSON2Video did not provide an audio upload URL.")
    request = urllib.request.Request(upload_url, data=audio, headers={"Content-Type": "audio/mpeg"}, method="PUT")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            response.read(1024)
    except (urllib.error.HTTPError, urllib.error.URLError) as error:
        print("[reen] JSON2Video audio upload failed:", repr(error))
        raise RuntimeError("Could not upload narration to JSON2Video.") from error
    return file_url


def json2video_upload_video(api_key, video, story_id, job_id, scene_number):
    name = "reen-scene-%s-%s-%02d.mp4" % (story_id, job_id.replace("-", ""), scene_number)
    result = json2video_api(api_key, "media/file", "POST", {"name": name, "contentType": "video/mp4", "size": len(video), "folder": "temp"})
    upload_url, file_url = result.get("uploadUrl"), result.get("fileUrl")
    if not upload_url or not file_url:
        raise RuntimeError("JSON2Video did not provide an upload URL for an AI scene.")
    request = urllib.request.Request(upload_url, data=video, headers={"Content-Type": "video/mp4"}, method="PUT")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            response.read(1024)
    except (urllib.error.HTTPError, urllib.error.URLError) as error:
        print("[reen] JSON2Video scene upload failed:", repr(error))
        raise RuntimeError("Could not transfer a generated scene to JSON2Video.") from error
    return file_url


def runway_client():
    try:
        from runwayml import RunwayML
    except ImportError as error:
        raise RuntimeError("The Runway Python SDK is missing. Redeploy the backend with its requirements installed.") from error
    return RunwayML(api_key=os.environ.get("RUNWAYML_API_SECRET"))


def runway_value(task, key, default=None):
    return task.get(key, default) if isinstance(task, dict) else getattr(task, key, default)


def runway_start_scene(prompt):
    model = os.environ.get("RUNWAY_VIDEO_MODEL", "seedance2_5")
    task = runway_client().text_to_video.create(model=model, prompt_text=prompt, ratio="1280:720", duration=5)
    task_id = runway_value(task, "id")
    if not task_id:
        raise RuntimeError("Runway did not return a video task ID.")
    return str(task_id)


def runway_get_task(task_id):
    return runway_client().tasks.retrieve(task_id)


def runway_scene_prompt(title, narration, cast, index, total):
    cast_text = ", ".join(str(character) for character in cast[:6]) if isinstance(cast, list) else str(cast)
    return ("Generate a 5-second cinematic live-action documentary shot for a YouTube story. "
            "Show the people and objects physically performing the action described; prioritize visible motion, "
            "natural body movement, expressive faces, realistic lighting and a moving but controlled camera. "
            "Use a historically plausible setting and wardrobe when the narration calls for it. "
            "Do not show written words, captions, signs, logos, title cards, interfaces, or diagrams. "
            "The scene will be joined to separately recorded narration, so generate no dialogue or music. "
            "Keep the visual style coherent across scenes. Story title: %s. Selected character roles: %s. "
            "Scene %d of %d. Visual action to portray: %s") % (str(title)[:180], cast_text[:220], index, total, str(narration)[:900])


def json2video_scene_html(title, narration, index, total):
    title = html.escape(str(title)[:90])
    narration = html.escape(" ".join(str(narration).split())[:190])
    topic = (title + " " + narration).lower()
    stage_names = ("INTAKE", "COMPRESSION", "POWER", "EXHAUST")
    if re.search(r"piston|engine|cylinder|combustion|four.strokes?", topic):
        stage = stage_names[(index - 1) % len(stage_names)]
        piston_y = (270, 205, 270, 205)[(index - 1) % 4]
        valve_left = "#52c5e8" if stage == "INTAKE" else "#eaf0f2"
        valve_right = "#ef815e" if stage == "EXHAUST" else "#eaf0f2"
        flame = '<path d="M870 250 C835 220 855 185 880 170 C874 205 918 202 902 245 Z" fill="#ffb44b"><animate attributeName="opacity" values=".25;1;.25" dur=".8s" repeatCount="indefinite"/></path>' if stage == "POWER" else ""
        return """<html><head><style>*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 70%% 45%%,#16354a,#08131d 68%%);font-family:Arial,sans-serif;color:#edf4f4}.wrap{width:1280px;height:720px;padding:62px 72px;position:relative;overflow:hidden}.eyebrow{color:#61d1dc;font-size:18px;letter-spacing:5px;font-weight:bold}.title{font-size:46px;line-height:1.08;margin:23px 0 16px;max-width:500px;font-weight:700}.copy{font-size:22px;line-height:1.42;color:#b7cbd2;max-width:500px}.stage{margin-top:32px;color:#ffcf72;letter-spacing:4px;font-weight:bold;font-size:17px}.diagram{position:absolute;right:58px;top:40px;width:650px;height:630px}.tag{position:absolute;bottom:45px;right:72px;color:#75909b;font-size:13px;letter-spacing:2px}</style></head><body><div class="wrap"><div class="eyebrow">MECHANICS · SCENE %02d / %02d</div><div class="title">%s</div><div class="copy">%s</div><div class="stage">%s STROKE</div><svg class="diagram" viewBox="0 0 650 630"><defs><linearGradient id="cyl" x2="0" y2="1"><stop stop-color="#315a6c"/><stop offset="1" stop-color="#132c3a"/></linearGradient></defs><rect x="164" y="88" width="322" height="430" rx="28" fill="url(#cyl)" stroke="#87aeba" stroke-width="5"/><path d="M205 108H445" stroke="#c9dce0" stroke-width="9" stroke-linecap="round"/><path d="M265 60v56m118-56v56" stroke="%s" stroke-width="20" stroke-linecap="round"/><circle cx="265" cy="61" r="23" fill="%s"/><circle cx="383" cy="61" r="23" fill="%s"/><rect x="200" y="%d" width="250" height="92" rx="18" fill="#91b7c1" stroke="#e0f2f0" stroke-width="5"><animate attributeName="y" values="%d;%d;%d" dur="3s" repeatCount="indefinite"/></rect><path d="M325 %dL340 500" stroke="#f0bd62" stroke-width="22" stroke-linecap="round"><animate attributeName="d" values="M325 %dL340 500;M325 %dL340 500;M325 %dL340 500" dur="3s" repeatCount="indefinite"/></path><circle cx="340" cy="530" r="58" fill="#253f4b" stroke="#f0bd62" stroke-width="14"/><circle cx="340" cy="530" r="13" fill="#f0bd62"/><path d="M325 530h-90" stroke="#f0bd62" stroke-width="12" stroke-linecap="round"/><path d="M232 530a108 108 0 1 1 10 42" fill="none" stroke="#567884" stroke-width="5" stroke-dasharray="9 12"/>%s<text x="102" y="590" fill="#9eb6bf" font-size="17">CRANKSHAFT ROTATION</text><text x="495" y="130" fill="#88a8b2" font-size="17">INTAKE</text><text x="495" y="166" fill="#88a8b2" font-size="17">EXHAUST</text><path d="M470 129h-28m28 36h-28" stroke="#88a8b2" stroke-width="3"/><path d="M232 218v48m0 0-13-18m13 18 13-18" stroke="#50d1ed" stroke-width="8" fill="none"/><text x="32" y="246" fill="#50d1ed" font-size="18">AIR / FUEL</text></svg><div class="tag">ILLUSTRATIVE MOTION GRAPHIC · NOT TO SCALE</div></div></body></html>""" % (index, total, title, narration, stage, valve_left, valve_left, valve_right, piston_y, piston_y, piston_y + 42, piston_y, piston_y + 92, piston_y + 92, piston_y + 42, piston_y + 92, flame)
    accent = ("#73d4c0", "#88b9ff", "#ffc576", "#f28f9a")[(index - 1) % 4]
    return """<html><head><style>*{box-sizing:border-box}body{margin:0;background:#09151c;color:#ecf4f3;font-family:Arial,sans-serif}.canvas{width:1280px;height:720px;padding:66px 78px;position:relative;overflow:hidden;background:radial-gradient(ellipse at 78%% 50%%,#163142 0,#0a1922 54%%,#071118 100%%)}.grid{position:absolute;inset:0;opacity:.15;background-image:linear-gradient(#8bb0bb 1px,transparent 1px),linear-gradient(90deg,#8bb0bb 1px,transparent 1px);background-size:54px 54px;mask-image:linear-gradient(90deg,transparent,black)}.eyebrow{position:relative;color:%s;font-size:17px;letter-spacing:5px;font-weight:bold}.title{position:relative;margin-top:28px;font-size:46px;max-width:700px;line-height:1.08}.copy{position:relative;margin-top:24px;color:#bdcbd1;font-size:24px;line-height:1.45;max-width:680px}.orb{position:absolute;right:180px;top:172px;width:270px;height:270px;border:2px solid %s;border-radius:50%%;opacity:.78;box-shadow:0 0 48px %s55,inset 0 0 45px %s22;animation:float 5s ease-in-out infinite}.orb:before,.orb:after{content:'';position:absolute;border:1px solid %s;border-radius:50%%;inset:34px;animation:spin 12s linear infinite}.orb:after{inset:76px;border-style:dashed;animation-direction:reverse}.core{position:absolute;left:50%%;top:50%%;width:34px;height:34px;transform:translate(-50%%,-50%%);border-radius:50%%;background:%s;box-shadow:0 0 35px %s}.lines{position:absolute;right:86px;bottom:78px;display:flex;align-items:end;gap:10px;height:100px}.lines i{display:block;width:10px;border-radius:7px;background:%s;opacity:.8;animation:pulse 1.6s ease-in-out infinite alternate}.lines i:nth-child(2n){animation-delay:.4s}.lines i:nth-child(3n){animation-delay:.8s}.count{position:absolute;right:80px;top:72px;color:#8ba0aa;font-size:14px;letter-spacing:3px}@keyframes float{50%%{transform:translateY(-13px) scale(1.025)}}@keyframes spin{to{transform:rotate(360deg)}}@keyframes pulse{to{height:90%%;opacity:.4}}</style></head><body><div class="canvas"><div class="grid"></div><div class="eyebrow">REEN EXPLAINER · %02d</div><div class="title">%s</div><div class="copy">%s</div><div class="orb"><div class="core"></div></div><div class="lines">%s</div><div class="count">SCENE %d / %d</div></div></body></html>""" % (accent, accent, accent, accent, accent, accent, accent, accent, index, title, narration, "".join("<i style='height:%d%%'></i>" % (28 + ((index * 17 + j * 23) % 64)) for j in range(9)), index, total)


def json2video_movie_payload(title, scenes, audio_url, resolution, story_id):
    movie_scenes = [{"duration": scene["duration"], "background-color": "#09151c", "elements": [{"type": "html", "html": json2video_scene_html(title, scene["text"], index + 1, len(scenes)), "width": 1280, "height": 720, "duration": scene["duration"], "cache": False}]} for index, scene in enumerate(scenes)]
    return {"resolution": "sd" if resolution == "360p" else "hd", "quality": "medium", "cache": False, "scenes": movie_scenes, "elements": [{"type": "audio", "src": audio_url, "duration": -2, "volume": 1}], "client-data": {"product": "Reen", "story_id": story_id}}


def json2video_footage_payload(scenes, scene_assets, audio_url, resolution, story_id):
    movie_scenes = []
    for scene, asset in zip(scenes, scene_assets):
        movie_scenes.append({
            "duration": scene["duration"],
            "transition": {"style": "fade", "duration": 0.35},
            "elements": [{"type": "video", "src": asset, "duration": scene["duration"], "muted": True, "resize": "cover", "cache": True}],
        })
    return {"resolution": "sd" if resolution == "360p" else "hd", "quality": "low", "cache": False, "scenes": movie_scenes, "elements": [{"type": "audio", "src": audio_url, "duration": -2, "volume": 1}], "client-data": {"product": "Reen", "story_id": story_id}}


def json2video_status(api_key, project_id):
    query = urllib.parse.urlencode({"project": project_id, "format": "simple"})
    data = json2video_api(api_key, "movies?" + query, "GET")
    movie = data.get("movie") or {}
    if not movie:
        raise RuntimeError(data.get("message") or "JSON2Video did not return the render status.")
    return movie


def json2video_render_result(api_key, project_id):
    movie = json2video_status(api_key, project_id)
    if movie.get("status") == "error":
        raise RuntimeError(movie.get("message") or "JSON2Video could not render this movie.")
    if movie.get("status") == "timeout":
        raise RuntimeError("JSON2Video rendering timed out. Start a new generation to retry.")
    return movie


def audio_duration(audio):
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as error:
        raise RuntimeError("Video assembly needs the bundled FFmpeg runtime. Redeploy the backend dependencies.") from error
    with tempfile.NamedTemporaryFile(suffix=".mp3") as file:
        file.write(audio)
        file.flush()
        probe = subprocess.run([ffmpeg, "-hide_banner", "-i", file.name], capture_output=True, text=True, timeout=20)
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr)
    if not match:
        raise RuntimeError("Could not read the narration length. Regenerate the voiceover and try again.")
    return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))


def split_video_narration(narration, clip_count):
    words = narration.split()
    if not words:
        return []
    return [" ".join(words[(len(words) * i) // clip_count:(len(words) * (i + 1)) // clip_count]) for i in range(clip_count)]


def gemini_interaction(api_key, prompt, duration, resolution):
    body = {
        "model": os.environ.get("GEMINI_VIDEO_MODEL", "gemini-omni-1.2-flash"),
        "background": True,
        "store": True,
        "input": [{"type": "text", "text": prompt}],
        "response_format": {"type": "video", "delivery": "inline", "aspect_ratio": "16:9", "resolution": resolution, "duration": str(duration) + "s"},
        "generation_config": {"video_config": {"task": "text_to_video"}},
    }
    request = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/interactions", data=json.dumps(body).encode(), headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read(1600).decode("utf-8", "replace")
        print("[reen] Gemini video request failed:", error.code, detail)
        if error.code == 429 or error.code >= 500:
            raise GeminiTemporaryError("Gemini is temporarily busy. Reen will retry the scene job shortly.") from error
        raise RuntimeError("Gemini could not start video generation. Check the API key, paid access, and model availability.") from error
    except urllib.error.URLError as error:
        raise GeminiTemporaryError("Gemini is temporarily unreachable. Reen will retry the scene job shortly.") from error
    interaction_id = result.get("id")
    if not interaction_id:
        raise RuntimeError("Gemini did not return a video job ID.")
    return interaction_id


def gemini_interaction_result(api_key, interaction_id):
    url = "https://generativelanguage.googleapis.com/v1beta/interactions/" + urllib.parse.quote(interaction_id, safe="")
    request = urllib.request.Request(url, headers={"x-goog-api-key": api_key}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read(1200).decode("utf-8", "replace")
        print("[reen] Gemini video poll failed:", error.code, detail)
        if error.code == 429 or error.code >= 500:
            raise GeminiTemporaryError("Gemini is temporarily busy. Reen will retry checking this scene shortly.") from error
        raise RuntimeError("Could not retrieve the Gemini video job. Check the API key and Gemini API access.") from error
    except urllib.error.URLError as error:
        raise GeminiTemporaryError("Gemini is temporarily unreachable. Reen will retry checking this scene shortly.") from error


def gemini_cancel_interaction(api_key, interaction_id):
    url = "https://generativelanguage.googleapis.com/v1beta/interactions/" + urllib.parse.quote(interaction_id, safe="") + ":cancel"
    request = urllib.request.Request(url, data=b"", headers={"x-goog-api-key": api_key}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15):
            return True
    except (urllib.error.HTTPError, urllib.error.URLError) as error:
        print("[reen] Gemini scene cancellation was not confirmed:", interaction_id, repr(error))
        return False


def video_from_interaction(interaction):
    for step in interaction.get("steps", []):
        for content in step.get("content", []):
            if content.get("type") == "video" and content.get("data"):
                try:
                    return base64.b64decode(content["data"], validate=True)
                except (ValueError, TypeError):
                    break
    return None


def video_job_response(job):
    clips = json.loads(job["clips_json"] or "[]")
    scenes = json.loads(job["scenes_json"] or "[]")
    provider = job["provider"]
    done = len(scenes) if provider == "json2video" and job["status"] == "complete" else (0 if provider == "json2video" else len(clips))
    previews = ["/api/video/jobs/%s/scenes/%d" % (job["id"], index + 1) for index in range(len(clips))] if provider in ("gemini", "runway_json2video") else []
    return {"id": job["id"], "status": job["status"], "provider": provider, "done": done, "total": len(scenes), "scenes": previews, "resolution": job["resolution"], "error": job["error"] or "", "video_url": "/api/media/%s/video" % job["story_id"] if job["status"] == "complete" else ""}


def cleanup_video_clips(job):
    for path in json.loads(job["clips_json"] or "[]"):
        media_delete(path)


def compose_video_job(job, workspace_id, story):
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as error:
        raise RuntimeError("Video assembly needs the bundled FFmpeg runtime. Redeploy the backend dependencies.") from error
    clips = json.loads(job["clips_json"] or "[]")
    with tempfile.TemporaryDirectory(prefix="reen-video-") as folder:
        inputs = []
        for index, clip_path in enumerate(clips):
            path = Path(folder) / ("scene-%03d.mp4" % index)
            path.write_bytes(media_read(clip_path))
            inputs.append(path)
        voice_path = Path(folder) / "narration.mp3"
        voice_path.write_bytes(media_read(story["voiceover_path"]))
        output = Path(folder) / "reen-final.mp4"
        concat_list = Path(folder) / "scenes.txt"
        concat_list.write_text("".join("file '%s'\n" % path for path in inputs))
        copied = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-i", str(voice_path), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(output)], capture_output=True, text=True, timeout=45)
        if copied.returncode == 0 and output.exists() and output.stat().st_size:
            final_path = media_upload(workspace_id, job["story_id"], "mp4", output.read_bytes(), "video/mp4")
            media_delete(story["video_path"])
            with db() as connection:
                connection.execute("UPDATE stories SET video_path=?,updated_at=? WHERE id=? AND workspace_id=?", (final_path, datetime.now(timezone.utc).isoformat(), job["story_id"], workspace_id))
            return
        if output.exists(): output.unlink()
        print("[reen] FFmpeg fast video assembly fallback:", (copied.stderr or "")[-1200:])
        height = 360 if job["resolution"] == "360p" else 720
        width = 640 if height == 360 else 1280
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
        for path in inputs:
            command += ["-i", str(path)]
        audio_index = len(inputs)
        command += ["-i", str(voice_path)]
        filters = []
        labels = []
        for index in range(len(inputs)):
            label = "v%d" % index
            filters.append("[%d:v:0]scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,fps=24,setsar=1,format=yuv420p,setpts=PTS-STARTPTS[%s]" % (index, width, height, width, height, label))
            labels.append("[" + label + "]")
        filters.append("%sconcat=n=%d:v=1:a=0[outv]" % ("".join(labels), len(inputs)))
        command += ["-filter_complex", ";".join(filters), "-map", "[outv]", "-map", "%d:a:0" % audio_index, "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(output)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=240)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Combining the scenes took too long on this backend. Try 360p or shorten the story.") from error
        if result.returncode != 0 or not output.exists() or not output.stat().st_size:
            print("[reen] FFmpeg video assembly failed:", (result.stderr or "")[-2400:])
            raise RuntimeError("Could not combine the Gemini scenes and narration into an MP4.")
        final_path = media_upload(workspace_id, job["story_id"], "mp4", output.read_bytes(), "video/mp4")
    media_delete(story["video_path"])
    with db() as connection:
        connection.execute("UPDATE stories SET video_path=?,updated_at=? WHERE id=? AND workspace_id=?", (final_path, datetime.now(timezone.utc).isoformat(), job["story_id"], workspace_id))


def extract_narration(script):
    script = str(script or "")
    match = re.search(r"VIDEO SCRIPT\s*[—-]\s*NARRATION ONLY\s*\n(.*?)\nEND NARRATION", script, re.I | re.S)
    if match:
        script = match.group(1)
    if script.lstrip().upper().startswith("WORKING TITLE"):
        return ""
    speaker_label = re.compile(r"^\s*(?:\*\*)?(?:narrator|voice[- ]?over|voiceover|host|speaker|storyteller|historian|investigator|local\s+witness|local\s+guide|story\s+subject)(?:\*\*)?(?:\s+(?:says|speaks|reads)\b\s*[:,—–-]?\s*|\s*[:,—–-]\s*)", re.I)
    nonspoken_headings = {"working title", "channel niche", "intended audience", "editorial angle", "story outline", "research leads", "fact check notes", "fact-check notes", "sources", "references", "end narration"}
    spoken_lines = []
    for line in str(script).replace("\r\n", "\n").splitlines():
        line = re.sub(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)", "", line)
        line = re.sub(r"^\s*#{1,6}\s*", "", line)
        if line.strip().rstrip(":").strip().lower() in nonspoken_headings:
            continue
        line = speaker_label.sub("", line).strip()
        if line:
            spoken_lines.append(line)
    return "\n".join(spoken_lines).strip()


def narration_word_count(script):
    return len(re.findall(r"\b[\w’'-]+\b", extract_narration(script), re.UNICODE))


def minimum_narration_words(video_format):
    text = str(video_format or "").lower()
    minute_range = re.search(r"(\d+)\s*(?:-|–|—|to)\s*(\d+)\s*(?:minutes?|mins?)", text)
    if minute_range:
        return max(40, int(minute_range.group(1)) * 100)
    minutes = re.search(r"(\d+)\s*(?:minutes?|mins?)", text)
    if minutes:
        return max(40, int(minutes.group(1)) * 100)
    seconds = re.search(r"(\d+)\s*(?:seconds?|secs?)", text)
    if seconds:
        return max(40, int(seconds.group(1)) * 2)
    if "short" in text:
        return 50
    return 250


def password_hash(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return "pbkdf2_sha256$%d$%s$%s" % (PASSWORD_ITERATIONS, salt.hex(), digest.hex())


def password_matches(password, stored):
    try:
        scheme, rounds, salt, expected = stored.split("$", 3)
        if scheme != "pbkdf2_sha256": return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


class Handler(SimpleHTTPRequestHandler):
    server_version = "ReenLocal/0.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND_DIR), **kwargs)

    def log_message(self, fmt, *args):
        print("[reen] " + fmt % args)

    def send_json(self, obj, status=200, headers=None):
        raw = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            for header_value in value if isinstance(value, (list, tuple)) else (value,):
                self.send_header(key, header_value)
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self):
        n = int(self.headers.get("Content-Length", "0"))
        if n > 1_000_000:
            raise ValueError("Request too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def session_user(self):
        cookie = http.cookies.SimpleCookie()
        try: cookie.load(self.headers.get("Cookie", ""))
        except http.cookies.CookieError: return None
        morsel = cookie.get("reen_session")
        if not morsel: return None
        token_hash = hashlib.sha256(morsel.value.encode()).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        with db() as c:
            row = c.execute("SELECT u.id,u.email,m.workspace_id,m.role,w.name AS workspace_name FROM sessions s JOIN users u ON u.id=s.user_id JOIN memberships m ON m.user_id=u.id JOIN workspaces w ON w.id=m.workspace_id WHERE s.token_hash=? AND s.expires_at>? ORDER BY m.created_at LIMIT 1", (token_hash, now)).fetchone()
        return dict(row) if row else None

    def make_session(self, user_id):
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        now = datetime.now(timezone.utc)
        expires = datetime.fromtimestamp(now.timestamp() + 60*60*24*30, timezone.utc).isoformat()
        with db() as c:
            c.execute("INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)", (token_hash,user_id,expires,now.isoformat()))
        secure = "; Secure" if os.environ.get("REEN_SECURE_COOKIE") == "1" or os.environ.get("VERCEL") else ""
        return {"Set-Cookie": "reen_session=" + token + "; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000" + secure}

    def clear_session(self):
        cookie = http.cookies.SimpleCookie()
        try: cookie.load(self.headers.get("Cookie", ""))
        except http.cookies.CookieError: pass
        morsel = cookie.get("reen_session")
        if morsel:
            with db() as c:
                c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(morsel.value.encode()).hexdigest(),))
        secure = "; Secure" if os.environ.get("REEN_SECURE_COOKIE") == "1" or os.environ.get("VERCEL") else ""
        return {"Set-Cookie": "reen_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0" + secure}

    def valid_origin(self):
        if self.headers.get("Sec-Fetch-Site") == "cross-site": return False
        origin = self.headers.get("Origin")
        return not origin or urllib.parse.urlsplit(origin).netloc == self.headers.get("Host")

    def redirect(self, location, headers=None):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            for header_value in value if isinstance(value, (list, tuple)) else (value,):
                self.send_header(key, header_value)
        self.end_headers()

    def google_redirect_uri(self):
        configured = os.environ.get("GOOGLE_REDIRECT_URI")
        if configured:
            return configured
        host = self.headers.get("Host", "")
        if not host:
            raise RuntimeError("Google sign-in could not determine this site's host.")
        scheme = "https" if os.environ.get("VERCEL") or self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https" else "http"
        return scheme + "://" + host + "/api/auth/google/callback"

    def google_state_cookie(self, state, clear=False):
        secure = "; Secure" if os.environ.get("VERCEL") or os.environ.get("REEN_SECURE_COOKIE") == "1" else ""
        if clear:
            return "reen_google_state=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0" + secure
        return "reen_google_state=" + state + "; Path=/; HttpOnly; SameSite=Lax; Max-Age=600" + secure

    def youtube_redirect_uri(self):
        configured = os.environ.get("GOOGLE_YOUTUBE_REDIRECT_URI")
        if configured:
            return configured
        host = self.headers.get("Host", "")
        if not host:
            raise RuntimeError("YouTube authorization could not determine this site's host.")
        scheme = "https" if os.environ.get("VERCEL") or self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https" else "http"
        return scheme + "://" + host + "/api/youtube/callback"

    def youtube_state_cookie(self, state, user_id="", clear=False):
        secure = "; Secure" if os.environ.get("VERCEL") or os.environ.get("REEN_SECURE_COOKIE") == "1" else ""
        suffix = "=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0" if clear else "=" + state + "; Path=/; HttpOnly; SameSite=Lax; Max-Age=600"
        if not clear:
            suffix = "=" + state + "." + str(user_id) + "; Path=/; HttpOnly; SameSite=Lax; Max-Age=600"
        return "reen_youtube_state" + suffix + secure

    def encrypt_youtube_token(self, token):
        key = os.environ.get("TOKEN_ENCRYPTION_KEY")
        if not key:
            raise RuntimeError("YouTube token encryption is not configured. Add TOKEN_ENCRYPTION_KEY in Vercel.")
        from cryptography.fernet import Fernet
        return Fernet(key.encode()).encrypt(token.encode()).decode()

    def youtube_connect_start(self):
        identity = self.session_user()
        if not identity:
            return self.redirect("/?auth_error=signin_required")
        client_id = os.environ.get("GOOGLE_CLIENT_ID")
        if not client_id or not os.environ.get("GOOGLE_CLIENT_SECRET") or not os.environ.get("TOKEN_ENCRYPTION_KEY"):
            return self.redirect("/?youtube_error=not_configured")
        try:
            redirect_uri = self.youtube_redirect_uri()
        except RuntimeError:
            return self.redirect("/?youtube_error=not_configured")
        state = secrets.token_urlsafe(32)
        params = urllib.parse.urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly",
            "state": state,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
        })
        return self.redirect("https://accounts.google.com/o/oauth2/v2/auth?" + params, {"Set-Cookie": self.youtube_state_cookie(state, identity["id"])})

    def youtube_connect_callback(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        clear_state = self.youtube_state_cookie("", clear=True)
        if query.get("error"):
            return self.redirect("/?youtube_error=cancelled", {"Set-Cookie": clear_state})
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except http.cookies.CookieError:
            cookie = http.cookies.SimpleCookie()
        state_cookie = cookie.get("reen_youtube_state")
        code = (query.get("code") or [""])[0]
        state = (query.get("state") or [""])[0]
        cookie_state, separator, cookie_user_id = state_cookie.value.partition(".") if state_cookie else ("", "", "")
        if not code or not separator or not state or not hmac.compare_digest(cookie_state, state):
            return self.redirect("/?youtube_error=state", {"Set-Cookie": clear_state})
        identity = self.session_user()
        if not identity or str(identity["id"]) != cookie_user_id:
            return self.redirect("/?auth_error=signin_required", {"Set-Cookie": clear_state})
        try:
            token_request = urllib.request.Request("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
                "code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                "redirect_uri": self.youtube_redirect_uri(), "grant_type": "authorization_code",
            }).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
            with urllib.request.urlopen(token_request, timeout=20) as response:
                tokens = json.loads(response.read(100_000))
            access_token = tokens.get("access_token")
            if not access_token:
                raise ValueError("Google returned no access token")
            channel_request = urllib.request.Request("https://youtube.googleapis.com/youtube/v3/channels?part=snippet&mine=true", headers={"Authorization": "Bearer " + access_token})
            with urllib.request.urlopen(channel_request, timeout=20) as response:
                channels = json.loads(response.read(200_000)).get("items", [])
            if not channels:
                raise ValueError("No YouTube channel was found for the authorized Google account")
            channel = channels[0]
            refresh_token = tokens.get("refresh_token")
            if not refresh_token:
                with db() as c:
                    old = c.execute("SELECT refresh_token FROM youtube_channels WHERE user_id=?", (identity["id"],)).fetchone()
                if old:
                    refresh_token = self.decrypt_youtube_token(old["refresh_token"])
            if not refresh_token:
                raise ValueError("Google did not provide offline access. Reconnect and approve access again.")
            now = datetime.now(timezone.utc)
            expires_at = datetime.fromtimestamp(now.timestamp() + int(tokens.get("expires_in", 3600)), timezone.utc).isoformat()
            with db() as c:
                c.execute("INSERT INTO youtube_channels(user_id,channel_id,channel_title,access_token,refresh_token,expires_at,updated_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET channel_id=excluded.channel_id,channel_title=excluded.channel_title,access_token=excluded.access_token,refresh_token=excluded.refresh_token,expires_at=excluded.expires_at,updated_at=excluded.updated_at", (identity["id"], str(channel["id"]), str(channel.get("snippet", {}).get("title", "YouTube channel")), self.encrypt_youtube_token(access_token), self.encrypt_youtube_token(refresh_token), expires_at, now.isoformat()))
        except Exception as error:
            print("[reen] YouTube authorization failed:", repr(error))
            return self.redirect("/?youtube_error=connect_failed", {"Set-Cookie": clear_state})
        return self.redirect("/?youtube_connected=1", {"Set-Cookie": clear_state})

    def decrypt_youtube_token(self, token):
        from cryptography.fernet import Fernet
        return Fernet(os.environ["TOKEN_ENCRYPTION_KEY"].encode()).decrypt(token.encode()).decode()

    def youtube_status(self):
        identity = self.session_user()
        if not identity:
            return self.send_json({"error": "Please sign in."}, 401)
        with db() as c:
            row = c.execute("SELECT channel_id,channel_title,updated_at FROM youtube_channels WHERE user_id=?", (identity["id"],)).fetchone()
        return self.send_json({"connected": bool(row), "channel": dict(row) if row else None})

    def youtube_disconnect(self):
        identity = self.session_user()
        if not identity:
            return self.send_json({"error": "Please sign in."}, 401)
        with db() as c:
            row = c.execute("SELECT refresh_token FROM youtube_channels WHERE user_id=?", (identity["id"],)).fetchone()
            c.execute("DELETE FROM youtube_channels WHERE user_id=?", (identity["id"],))
        if row:
            try:
                token = self.decrypt_youtube_token(row["refresh_token"])
                req = urllib.request.Request("https://oauth2.googleapis.com/revoke", data=urllib.parse.urlencode({"token": token}).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
                urllib.request.urlopen(req, timeout=10).close()
            except Exception as error:
                print("[reen] YouTube token revoke failed:", repr(error))
        return self.send_json({"ok": True})

    def youtube_upload_access_token(self, user_id):
        with db() as c:
            channel = c.execute("SELECT access_token,refresh_token,expires_at FROM youtube_channels WHERE user_id=?", (user_id,)).fetchone()
        if not channel:
            raise RuntimeError("Connect your YouTube channel in Settings before publishing.")
        expires = datetime.fromisoformat(channel["expires_at"].replace("Z", "+00:00"))
        if expires.timestamp() > time.time() + 90:
            return self.decrypt_youtube_token(channel["access_token"])
        token_request = urllib.request.Request("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
            "client_id": os.environ.get("GOOGLE_CLIENT_ID", ""),
            "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
            "refresh_token": self.decrypt_youtube_token(channel["refresh_token"]),
            "grant_type": "refresh_token",
        }).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        try:
            with urllib.request.urlopen(token_request, timeout=20) as response:
                tokens = json.loads(response.read(100_000))
        except urllib.error.HTTPError as error:
            detail = json.loads(error.read(100_000) or b"{}")
            if detail.get("error") == "invalid_grant":
                raise RuntimeError("Your YouTube authorization expired. Disconnect and reconnect the channel in Settings.")
            raise RuntimeError("Could not refresh YouTube authorization. Reconnect the channel in Settings.")
        access = tokens.get("access_token")
        if not access:
            raise RuntimeError("Google did not return an upload authorization. Reconnect your YouTube channel.")
        now = datetime.now(timezone.utc)
        expires_at = datetime.fromtimestamp(now.timestamp() + int(tokens.get("expires_in", 3600)), timezone.utc).isoformat()
        with db() as c:
            c.execute("UPDATE youtube_channels SET access_token=?,expires_at=?,updated_at=? WHERE user_id=?", (self.encrypt_youtube_token(access), expires_at, now.isoformat(), user_id))
        return access

    def youtube_upload_start(self, identity, data):
        story_id = int(data.get("id", 0))
        with db() as c:
            story = c.execute("SELECT title,sources FROM stories WHERE id=? AND workspace_id=?", (story_id, identity["workspace_id"])).fetchone()
        if not story:
            return self.send_json({"error": "Story not found in this workspace."}, 404)
        mime = str(data.get("mime_type", ""))
        if mime.split(";", 1)[0].strip() not in ("video/webm", "video/mp4"):
            return self.send_json({"error": "Reen can publish WebM or MP4 video files."}, 415)
        size = int(data.get("size", 0))
        if size < 1024 or size > 2 * 1024 * 1024 * 1024:
            return self.send_json({"error": "The video file is empty or exceeds Reen's 2 GB upload limit."}, 413)
        title = str(data.get("title", story["title"])).strip()[:100] or "Reen video"
        privacy = str(data.get("privacy", "private"))
        if privacy not in ("private", "unlisted", "public"):
            return self.send_json({"error": "Choose private, unlisted, or public visibility."}, 400)
        sources = json.loads(story["sources"] or "[]")
        source_lines = [str(item.get("url", "")) for item in sources if isinstance(item, dict) and item.get("url")]
        description = "Created with Reen." + ("\n\nSources:\n" + "\n".join(source_lines[:12]) if source_lines else "")
        metadata = json.dumps({"snippet": {"title": title, "description": description, "categoryId": "22"}, "status": {"privacyStatus": privacy}}).encode()
        request = urllib.request.Request("https://youtube.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", data=metadata, headers={
            "Authorization": "Bearer " + self.youtube_upload_access_token(identity["id"]),
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": mime,
            "X-Upload-Content-Length": str(size),
        }, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                upload_url = response.headers.get("Location", "")
        except urllib.error.HTTPError as error:
            detail = error.read(3000).decode("utf-8", "replace")
            print("[reen] YouTube upload session failed:", error.code, detail)
            return self.send_json({"error": "YouTube could not start the upload. Check that YouTube Data API v3 is enabled and the connected account has upload access."}, 502)
        if not upload_url:
            return self.send_json({"error": "YouTube did not return an upload session. Please try again."}, 502)
        parsed = urllib.parse.urlsplit(upload_url)
        if parsed.scheme != "https" or parsed.hostname not in ("youtube.googleapis.com", "www.googleapis.com") or parsed.path != "/upload/youtube/v3/videos" or not urllib.parse.parse_qs(parsed.query).get("upload_id"):
            return self.send_json({"error": "YouTube returned an invalid upload session."}, 502)
        return self.send_json({"upload_url": upload_url})

    def youtube_upload_chunk(self, identity):
        upload_url = self.headers.get("X-YouTube-Upload-Url", "")
        parsed = urllib.parse.urlsplit(upload_url)
        if parsed.scheme != "https" or parsed.hostname not in ("youtube.googleapis.com", "www.googleapis.com") or parsed.path != "/upload/youtube/v3/videos" or not urllib.parse.parse_qs(parsed.query).get("upload_id"):
            return self.send_json({"error": "Invalid YouTube upload session. Restart the upload."}, 400)
        mime = self.headers.get("Content-Type", "")
        if mime.split(";", 1)[0].strip() not in ("video/webm", "video/mp4"):
            return self.send_json({"error": "Unsupported video format."}, 415)
        content_range = self.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range)
        length = int(self.headers.get("Content-Length", "0"))
        if not match or length < 1 or length > 4 * 1024 * 1024 or int(match.group(2)) - int(match.group(1)) + 1 != length or int(match.group(3)) > 2 * 1024 * 1024 * 1024:
            return self.send_json({"error": "Invalid upload chunk. Restart the upload."}, 400)
        raw = self.rfile.read(length)
        if len(raw) != length:
            return self.send_json({"error": "The video chunk was incomplete. Retry the upload."}, 400)
        request = urllib.request.Request(upload_url, data=raw, headers={
            "Authorization": "Bearer " + self.youtube_upload_access_token(identity["id"]),
            "Content-Type": mime,
            "Content-Range": content_range,
        }, method="PUT")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read(200_000) or b"{}")
                video_id = result.get("id")
                if not video_id:
                    return self.send_json({"error": "YouTube completed the upload without returning a video ID."}, 502)
                return self.send_json({"done": True, "video_id": video_id, "video_url": "https://www.youtube.com/watch?v=" + urllib.parse.quote(str(video_id), safe="")})
        except urllib.error.HTTPError as error:
            if error.code == 308:
                uploaded = error.headers.get("Range", "")
                range_match = re.fullmatch(r"bytes=0-(\d+)", uploaded)
                next_offset = int(range_match.group(1)) + 1 if range_match else 0
                if next_offset <= int(match.group(1)):
                    return self.send_json({"error": "YouTube did not confirm the uploaded chunk. Retry the upload."}, 502)
                return self.send_json({"done": False, "next_offset": next_offset})
            detail = error.read(3000).decode("utf-8", "replace")
            print("[reen] YouTube video upload failed:", error.code, detail)
            if error.code in (401, 403):
                return self.send_json({"error": "YouTube rejected the upload permission. Reconnect the channel and confirm upload access in Google."}, 403)
            return self.send_json({"error": "YouTube rejected a video upload chunk. Check the channel, video format, and API setup."}, 502)

    def google_login_start(self):
        client_id = os.environ.get("GOOGLE_CLIENT_ID")
        if not client_id or not os.environ.get("GOOGLE_CLIENT_SECRET"):
            return self.redirect("/?auth_error=google_not_configured")
        try:
            redirect_uri = self.google_redirect_uri()
        except RuntimeError:
            return self.redirect("/?auth_error=google_not_configured")
        state = secrets.token_urlsafe(32)
        params = urllib.parse.urlencode({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        })
        location = "https://accounts.google.com/o/oauth2/v2/auth?" + params
        return self.redirect(location, {"Set-Cookie": self.google_state_cookie(state)})

    def google_login_callback(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        clear_state = self.google_state_cookie("", clear=True)
        if query.get("error"):
            return self.redirect("/?auth_error=google_cancelled", {"Set-Cookie": clear_state})
        code = (query.get("code") or [""])[0]
        returned_state = (query.get("state") or [""])[0]
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except http.cookies.CookieError:
            cookie = http.cookies.SimpleCookie()
        state_cookie = cookie.get("reen_google_state")
        if not code or not state_cookie or not returned_state or not hmac.compare_digest(state_cookie.value, returned_state):
            return self.redirect("/?auth_error=google_state", {"Set-Cookie": clear_state})

        client_id = os.environ.get("GOOGLE_CLIENT_ID")
        client_secret = os.environ.get("GOOGLE_CLIENT_SECRET")
        if not client_id or not client_secret:
            return self.redirect("/?auth_error=google_not_configured", {"Set-Cookie": clear_state})

        try:
            token_body = urllib.parse.urlencode({
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": self.google_redirect_uri(),
                "grant_type": "authorization_code",
            }).encode()
            token_request = urllib.request.Request(
                "https://oauth2.googleapis.com/token",
                data=token_body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(token_request, timeout=15) as response:
                tokens = json.loads(response.read(100_000))
            access_token = tokens.get("access_token")
            if not access_token:
                raise ValueError("Google did not return an access token.")
            profile_request = urllib.request.Request(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": "Bearer " + access_token},
            )
            with urllib.request.urlopen(profile_request, timeout=15) as response:
                profile = json.loads(response.read(100_000))
        except Exception as error:
            print("[reen] Google sign-in exchange failed:", repr(error))
            return self.redirect("/?auth_error=google_failed", {"Set-Cookie": clear_state})

        google_sub = str(profile.get("sub", ""))
        email = str(profile.get("email", "")).strip().lower()
        email_verified = profile.get("email_verified") is True
        if not google_sub or not email_verified or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            return self.redirect("/?auth_error=google_email", {"Set-Cookie": clear_state})

        now = datetime.now(timezone.utc).isoformat()
        try:
            with db() as c:
                if is_postgres():
                    c.execute("SELECT pg_advisory_xact_lock(782314509128)")
                user = c.execute("SELECT id FROM users WHERE google_sub=?", (google_sub,)).fetchone()
                if user:
                    user_id = user["id"]
                else:
                    user = c.execute("SELECT id,google_sub FROM users WHERE email=?", (email,)).fetchone()
                    if user:
                        return self.redirect("/?auth_error=google_account_conflict", {"Set-Cookie": clear_state})
                    else:
                        workspace_name = (str(profile.get("name", "")).strip()[:65] or email.split("@", 1)[0]) + "'s workspace"
                        insert_user = "INSERT INTO users(email,password_hash,created_at,google_sub) VALUES(?,?,?,?)" + (" RETURNING id" if is_postgres() else "")
                        cur = c.execute(insert_user, (email, "oauth_only$" + secrets.token_urlsafe(32), now, google_sub))
                        user_id = cur.fetchone()["id"] if is_postgres() else cur.lastrowid
                        insert_workspace = "INSERT INTO workspaces(name,created_at) VALUES(?,?)" + (" RETURNING id" if is_postgres() else "")
                        cur = c.execute(insert_workspace, (workspace_name, now))
                        workspace_id = cur.fetchone()["id"] if is_postgres() else cur.lastrowid
                        c.execute("INSERT INTO memberships(workspace_id,user_id,role,created_at) VALUES(?,?, 'owner',?)", (workspace_id, user_id, now))
                        defaults = {"niche": "Unsolved history and forgotten places", "audience": "Curious adults who enjoy well-researched stories", "region": "US", "language": "English", "schedule": "Friday · 6:00 PM", "niche_selected": "true"}
                        c.executemany("INSERT INTO settings(workspace_id,key,value) VALUES(?,?,?)", [(workspace_id, key, value) for key, value in defaults.items()])
        except Exception as error:
            print("[reen] Google account setup failed:", repr(error))
            return self.redirect("/?auth_error=google_failed", {"Set-Cookie": clear_state})

        headers = {"Set-Cookie": [self.make_session(user_id)["Set-Cookie"], clear_state]}
        return self.redirect("/", headers)

    def start_video_job(self, identity, data):
        story_id = int(data.get("id", 0))
        resolution = str(data.get("resolution", "360p"))
        if resolution not in ("360p", "720p"):
            return self.send_json({"error": "Choose 360p or 720p video quality."}, 400)
        api_key = os.environ.get("JSON2VIDEO_API_KEY")
        runway_key = os.environ.get("RUNWAYML_API_SECRET")
        if not runway_key:
            return self.send_json({"error": "AI footage generation needs RUNWAYML_API_SECRET in the Reen backend environment."}, 503)
        if not api_key:
            return self.send_json({"error": "Final video assembly needs JSON2VIDEO_API_KEY in the Reen backend environment."}, 503)
        with db() as connection:
            story = connection.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (story_id, identity["workspace_id"])).fetchone()
            active = connection.execute("SELECT * FROM video_jobs WHERE story_id=? AND workspace_id=? AND status IN ('starting','running','assembling') ORDER BY created_at DESC LIMIT 1", (story_id, identity["workspace_id"])).fetchone()
        if not story:
            return self.send_json({"error": "Story not found in this workspace."}, 404)
        if not story["voiceover_path"]:
            return self.send_json({"error": "Generate the ElevenLabs narration before creating the scene videos."}, 400)
        if active:
            response = video_job_response(active)
            response["resumed"] = True
            return self.send_json(response, 202)
        narration = extract_narration(story["script"] or "")
        minimum_words = minimum_narration_words(story["format"])
        if not narration or narration_word_count(story["script"] or "") < minimum_words:
            return self.send_json({"error": "Write the complete spoken story before generating video. This %s format needs at least %d spoken words; an outline or a few lines is not enough." % (story["format"], minimum_words)}, 400)
        try:
            duration = audio_duration(media_read(story["voiceover_path"]))
        except RuntimeError as error:
            return self.send_json({"error": str(error)}, 503)
        count = max(1, min(30, int((duration + 4) // 5)))
        estimate = 0.0
        chunks = split_video_narration(narration, count)
        scenes, remaining = [], duration
        for index, text in enumerate(chunks):
            seconds = round(remaining, 2) if index == len(chunks) - 1 else min(5.0, round(duration - sum(s["duration"] for s in scenes), 2))
            if seconds <= 0:
                seconds = min(5.0, round(duration, 2))
            scenes.append({"text": text, "duration": seconds})
            remaining -= seconds
        job_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with db() as connection:
            connection.execute("INSERT INTO video_jobs(id,workspace_id,story_id,status,resolution,duration,estimate_usd,scenes_json,interactions_json,clips_json,error,created_at,updated_at,provider,provider_job_id) VALUES(?,?,?,'starting',?,?,?,?, '[]','[]','',?,?,'runway_json2video','')", (job_id, identity["workspace_id"], story_id, resolution, duration, estimate, json.dumps(scenes), now, now))
        try:
            cast = json.loads(story["characters_json"] or "[]")
            prompt = runway_scene_prompt(story["title"], scenes[0]["text"], cast, 1, len(scenes))
            task_id = runway_start_scene(prompt)
        except Exception as error:
            error_text = str(error)
            print("[reen] Runway scene submission failed:", repr(error))
            if "not have enough credits" in error_text.lower() or "insufficient credits" in error_text.lower():
                message = "Runway has insufficient API credits. Add credits to the Developer Portal project used by RUNWAYML_API_SECRET, then start a new generation."
                status = 402
            else:
                message = "Runway could not start scene generation. Check the Runway API key, project credits, and Runtime Logs."
                status = 502
            with db() as connection:
                connection.execute("UPDATE video_jobs SET status='failed',error=?,updated_at=? WHERE id=? AND workspace_id=?", (message, datetime.now(timezone.utc).isoformat(), job_id, identity["workspace_id"]))
            return self.send_json({"error": message}, status)
        with db() as connection:
            connection.execute("UPDATE video_jobs SET status='running',interactions_json=?,updated_at=? WHERE id=? AND workspace_id=?", (json.dumps([{"task_id": task_id}]), datetime.now(timezone.utc).isoformat(), job_id, identity["workspace_id"]))
        return self.send_json({"id": job_id, "status": "running", "done": 0, "total": len(scenes), "resolution": resolution, "provider": "runway_json2video"}, 202)

    def cancel_all_video_jobs(self, identity):
        with db() as connection:
            jobs = connection.execute("SELECT * FROM video_jobs WHERE workspace_id=? AND status IN ('starting','running','assembling')", (identity["workspace_id"],)).fetchall()
        if not jobs:
            return self.send_json({"cancelled": 0, "gemini_cancel_failures": 0, "provider_cancel_unavailable": 0, "story_ids": []})
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        now = datetime.now(timezone.utc).isoformat()
        cancelled, failures, provider_cancel_unavailable, story_ids = 0, 0, 0, []
        for job in jobs:
            with db() as connection:
                result = connection.execute("UPDATE video_jobs SET status='cancelled',error='Cancelled by user.',updated_at=? WHERE id=? AND workspace_id=? AND status IN ('starting','running','assembling')", (now, job["id"], identity["workspace_id"]))
            if getattr(result, "rowcount", 1) == 0:
                continue
            cancelled += 1
            story_ids.append(job["story_id"])
            if job["provider"] in ("json2video", "runway_json2video"):
                provider_cancel_unavailable += 1
            elif api_key:
                for interaction_id in json.loads(job["interactions_json"] or "[]"):
                    if not gemini_cancel_interaction(api_key, interaction_id): failures += 1
            else:
                failures += len(json.loads(job["interactions_json"] or "[]"))
            cleanup_video_clips(job)
        return self.send_json({"cancelled": cancelled, "gemini_cancel_failures": failures, "provider_cancel_unavailable": provider_cancel_unavailable, "story_ids": story_ids})

    def advance_json2video_job(self, identity, job, story):
        api_key = os.environ.get("JSON2VIDEO_API_KEY")
        if not api_key:
            return self.send_json({"error": "JSON2VIDEO_API_KEY is not configured on the backend."}, 503)
        try:
            movie = json2video_render_result(api_key, job["provider_job_id"])
            state = movie.get("status")
            if state in ("pending", "running"):
                return self.send_json(video_job_response(job))
            if state != "done":
                raise RuntimeError(movie.get("message") or "JSON2Video could not finish rendering this video.")
            video_url = movie.get("url", "")
            parsed = urllib.parse.urlparse(video_url)
            if parsed.scheme != "https" or not parsed.netloc:
                raise RuntimeError("JSON2Video finished without a valid MP4 download link.")
            request = urllib.request.Request(video_url, headers={"User-Agent": "ReenVideoRenderer/1.0"})
            with urllib.request.urlopen(request, timeout=90) as response:
                video_bytes = response.read(150_000_001)
            if not video_bytes or len(video_bytes) > 150_000_000 or b"ftyp" not in video_bytes[:32]:
                raise RuntimeError("JSON2Video returned an invalid or oversized MP4 video.")
            final_path = media_upload(identity["workspace_id"], job["story_id"], "mp4", video_bytes, "video/mp4")
            with db() as connection:
                connection.execute("UPDATE stories SET video_path=?,updated_at=? WHERE id=? AND workspace_id=?", (final_path, datetime.now(timezone.utc).isoformat(), job["story_id"], identity["workspace_id"]))
                connection.execute("UPDATE video_jobs SET status='complete',updated_at=? WHERE id=? AND workspace_id=? AND status IN ('starting','running','assembling')", (datetime.now(timezone.utc).isoformat(), job["id"], identity["workspace_id"]))
            media_delete(story["video_path"])
            try:
                json2video_api(api_key, "movies?" + urllib.parse.urlencode({"project": job["provider_job_id"]}), "DELETE")
            except RuntimeError as error:
                print("[reen] JSON2Video output cleanup deferred:", repr(error))
            with db() as connection:
                complete = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job["id"], identity["workspace_id"])).fetchone()
            return self.send_json(video_job_response(complete))
        except (RuntimeError, urllib.error.URLError, urllib.error.HTTPError) as error:
            print("[reen] JSON2Video render failed:", repr(error))
            with db() as connection:
                connection.execute("UPDATE video_jobs SET status='failed',error=?,updated_at=? WHERE id=? AND workspace_id=? AND status IN ('starting','running','assembling')", (str(error)[:600] or "JSON2Video render failed.", datetime.now(timezone.utc).isoformat(), job["id"], identity["workspace_id"]))
            with db() as connection:
                failed = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job["id"], identity["workspace_id"])).fetchone()
            return self.send_json(video_job_response(failed))

    def advance_runway_video_job(self, identity, job, story):
        runway_key = os.environ.get("RUNWAYML_API_SECRET")
        json2video_key = os.environ.get("JSON2VIDEO_API_KEY")
        if not runway_key:
            return self.send_json({"error": "RUNWAYML_API_SECRET is not configured on the backend."}, 503)
        if not json2video_key:
            return self.send_json({"error": "JSON2VIDEO_API_KEY is not configured on the backend."}, 503)
        scenes = json.loads(job["scenes_json"] or "[]")
        clips = json.loads(job["clips_json"] or "[]")
        tasks = json.loads(job["interactions_json"] or "[]")
        try:
            if len(tasks) > len(clips):
                scene_index = len(clips)
                active_task = tasks[scene_index]
                if active_task.get("video_url"):
                    raise RuntimeError("A scene is already complete. Reopen the story and resume generation.")
                task = runway_get_task(active_task["task_id"])
                state = str(runway_value(task, "status", "PENDING")).upper()
                if state in ("PENDING", "THROTTLED", "RUNNING"):
                    return self.send_json(video_job_response(job))
                if state in ("FAILED", "CANCELED"):
                    detail = runway_value(task, "failure") or runway_value(task, "error") or ""
                    raise RuntimeError("Runway could not generate scene %d%s. Start a new generation to retry." % (scene_index + 1, (": " + str(detail)) if detail else ""))
                if state != "SUCCEEDED":
                    return self.send_json(video_job_response(job))
                output = runway_value(task, "output", []) or []
                video_url = output[0] if output else ""
                if isinstance(video_url, dict):
                    video_url = video_url.get("url") or video_url.get("uri") or ""
                parsed = urllib.parse.urlparse(str(video_url))
                if parsed.scheme != "https" or not parsed.netloc:
                    raise RuntimeError("Runway completed scene %d without a valid video URL." % (scene_index + 1))
                request = urllib.request.Request(video_url, headers={"User-Agent": "ReenRunway/1.0"})
                with urllib.request.urlopen(request, timeout=90) as response:
                    video_bytes = response.read(100_000_001)
                if not video_bytes or len(video_bytes) > 100_000_000 or b"ftyp" not in video_bytes[:32]:
                    raise RuntimeError("Runway returned an invalid or oversized MP4 for scene %d." % (scene_index + 1))
                clip_path = media_upload(identity["workspace_id"], job["story_id"], "runway_%s_%02d.mp4" % (job["id"].replace("-", ""), scene_index + 1), video_bytes, "video/mp4")
                asset_url = json2video_upload_video(json2video_key, video_bytes, job["story_id"], job["id"], scene_index + 1)
                clips.append(clip_path)
                tasks[scene_index] = {"task_id": active_task["task_id"], "video_url": asset_url}
                with db() as connection:
                    connection.execute("UPDATE video_jobs SET clips_json=?,interactions_json=?,updated_at=? WHERE id=? AND workspace_id=? AND status='running'", (json.dumps(clips), json.dumps(tasks), datetime.now(timezone.utc).isoformat(), job["id"], identity["workspace_id"]))
                job = dict(job)
                job["clips_json"], job["interactions_json"] = json.dumps(clips), json.dumps(tasks)
            if len(clips) < len(scenes):
                scene_index = len(clips)
                cast = json.loads(story["characters_json"] or "[]") if story else []
                prompt = runway_scene_prompt(story["title"] if story else "Story", scenes[scene_index]["text"], cast, scene_index + 1, len(scenes))
                task_id = runway_start_scene(prompt)
                tasks.append({"task_id": task_id})
                with db() as connection:
                    connection.execute("UPDATE video_jobs SET interactions_json=?,updated_at=? WHERE id=? AND workspace_id=? AND status='running'", (json.dumps(tasks), datetime.now(timezone.utc).isoformat(), job["id"], identity["workspace_id"]))
                with db() as connection:
                    current = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job["id"], identity["workspace_id"])).fetchone()
                return self.send_json(video_job_response(current))
            if len(tasks) < len(scenes) or any(not task.get("video_url") for task in tasks):
                return self.send_json(video_job_response(job))
            audio_url = json2video_upload_audio(json2video_key, media_read(story["voiceover_path"]), job["story_id"], job["id"])
            movie = json2video_footage_payload(scenes, [task["video_url"] for task in tasks], audio_url, job["resolution"], job["story_id"])
            result = json2video_api(json2video_key, "movies", "POST", movie, timeout=60)
            project_id = str(result.get("project", ""))
            if not result.get("success") or len(project_id) != 16:
                raise RuntimeError(result.get("message") or "JSON2Video did not return an assembly project ID.")
            with db() as connection:
                connection.execute("UPDATE video_jobs SET status='assembling',provider_job_id=?,updated_at=? WHERE id=? AND workspace_id=? AND status='running'", (project_id, datetime.now(timezone.utc).isoformat(), job["id"], identity["workspace_id"]))
                current = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job["id"], identity["workspace_id"])).fetchone()
            return self.send_json(video_job_response(current))
        except Exception as error:
            print("[reen] Runway video job failed:", repr(error))
            with db() as connection:
                connection.execute("UPDATE video_jobs SET status='failed',error=?,updated_at=? WHERE id=? AND workspace_id=? AND status IN ('starting','running','assembling')", (str(error)[:600] or "Runway video generation failed.", datetime.now(timezone.utc).isoformat(), job["id"], identity["workspace_id"]))
            with db() as connection:
                failed = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job["id"], identity["workspace_id"])).fetchone()
            return self.send_json(video_job_response(failed))

    def gemini_scene_prompt(self, title, narration, cast, index, total):
        return ("Generate a cinematic live-action story scene for a YouTube documentary. Scene %d of %d. "
                "Show real human characters physically acting out the narrated beat; natural movement, expressive faces, "
                "period-appropriate clothing and setting when relevant, realistic documentary cinematography, restrained "
                "camera movement, 16:9 landscape. Maintain recurring character identities and visual style across scenes. "
                "No captions, titles, logos, UI, or readable text. Silent visual coverage because the final edit uses a separate voiceover.\n"
                "Story: %s\nSelected cast roles: %s\nNarration beat: %s") % (index, total, title[:220], cast[:240], narration[:2200])

    def advance_video_job(self, identity, job_id):
        with db() as connection:
            job = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job_id, identity["workspace_id"])).fetchone()
            story = connection.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (job["story_id"], identity["workspace_id"])).fetchone() if job else None
        if not job:
            return self.send_json({"error": "Video job not found."}, 404)
        if job["status"] in ("complete", "failed", "cancelled"):
            return self.send_json(video_job_response(job))
        if job["provider"] == "json2video":
            return self.advance_json2video_job(identity, job, story)
        if job["provider"] == "runway_json2video":
            if job["status"] == "assembling":
                return self.advance_json2video_job(identity, job, story)
            return self.advance_runway_video_job(identity, job, story)
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            return self.send_json({"error": "GEMINI_API_KEY is not configured on the backend."}, 503)
        scenes = json.loads(job["scenes_json"] or "[]")
        clips = json.loads(job["clips_json"] or "[]")
        interactions = json.loads(job["interactions_json"] or "[]")
        now = datetime.now(timezone.utc).isoformat()
        try:
            if job["status"] == "assembling":
                compose_video_job(job, identity["workspace_id"], story)
                with db() as connection:
                    connection.execute("UPDATE video_jobs SET status='complete',updated_at=? WHERE id=? AND workspace_id=?", (datetime.now(timezone.utc).isoformat(), job_id, identity["workspace_id"]))
                cleanup_video_clips(job)
                with db() as connection:
                    job = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job_id, identity["workspace_id"])).fetchone()
                return self.send_json(video_job_response(job))
            if len(clips) < len(scenes):
                if len(interactions) <= len(clips):
                    scene_index = len(interactions)
                    with db() as connection:
                        story = connection.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (job["story_id"], identity["workspace_id"])).fetchone()
                    cast = json.loads(story["characters_json"] or "[]") if story else []
                    prompt = self.gemini_scene_prompt(story["title"] if story else "Story", scenes[scene_index]["text"], ", ".join(cast) or "Narrator and story subject", scene_index + 1, len(scenes))
                    interactions.append(gemini_interaction(api_key, prompt, scenes[scene_index]["duration"], job["resolution"]))
                    with db() as connection:
                        connection.execute("UPDATE video_jobs SET interactions_json=?,updated_at=? WHERE id=? AND workspace_id=?", (json.dumps(interactions), datetime.now(timezone.utc).isoformat(), job_id, identity["workspace_id"]))
                    return self.send_json(video_job_response(job))
                result = gemini_interaction_result(api_key, interactions[len(clips)])
                state = result.get("status", "in_progress")
                if state in ("failed", "incomplete", "cancelled"):
                    raise RuntimeError("Gemini could not complete scene %d. Start a new generation to retry." % (len(clips) + 1))
                if state != "completed":
                    return self.send_json(video_job_response(job))
                clip_bytes = video_from_interaction(result)
                if not clip_bytes or b"ftyp" not in clip_bytes[:32]:
                    raise RuntimeError("Gemini finished the scene but returned no playable MP4 video.")
                clip_path = media_upload(identity["workspace_id"], job["story_id"], "clip_%s_%02d" % (job_id, len(clips) + 1), clip_bytes, "video/mp4")
                clips.append(clip_path)
                job = dict(job)
                job["clips_json"] = json.dumps(clips)
                if len(clips) == len(scenes):
                    with db() as connection:
                        connection.execute("UPDATE video_jobs SET clips_json=?,status='assembling',updated_at=? WHERE id=? AND workspace_id=?", (json.dumps(clips), now, job_id, identity["workspace_id"]))
                    current_job = dict(job)
                    current_job.update(clips_json=json.dumps(clips), status="assembling")
                    compose_video_job(current_job, identity["workspace_id"], story)
                    with db() as connection:
                        connection.execute("UPDATE video_jobs SET status='complete',updated_at=? WHERE id=? AND workspace_id=?", (datetime.now(timezone.utc).isoformat(), job_id, identity["workspace_id"]))
                    current_job["clips_json"] = json.dumps(clips)
                    cleanup_video_clips(current_job)
                else:
                    with db() as connection:
                        connection.execute("UPDATE video_jobs SET clips_json=?,interactions_json=?,updated_at=? WHERE id=? AND workspace_id=?", (json.dumps(clips), json.dumps(interactions), now, job_id, identity["workspace_id"]))
                    if len(interactions) - len(clips) < 3 and len(interactions) < len(scenes):
                        next_index = len(interactions)
                        with db() as connection:
                            story = connection.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (job["story_id"], identity["workspace_id"])).fetchone()
                        cast = json.loads(story["characters_json"] or "[]") if story else []
                        prompt = self.gemini_scene_prompt(story["title"] if story else "Story", scenes[next_index]["text"], ", ".join(cast) or "Narrator and story subject", next_index + 1, len(scenes))
                        next_interaction = gemini_interaction(api_key, prompt, scenes[next_index]["duration"], job["resolution"])
                        interactions.append(next_interaction)
                        with db() as connection:
                            connection.execute("UPDATE video_jobs SET interactions_json=?,updated_at=? WHERE id=? AND workspace_id=?", (json.dumps(interactions), datetime.now(timezone.utc).isoformat(), job_id, identity["workspace_id"]))
        except GeminiTemporaryError as error:
            print("[reen] retryable Gemini video job issue:", repr(error))
        except Exception as error:
            print("[reen] video job failed:", repr(error))
            with db() as connection:
                connection.execute("UPDATE video_jobs SET status='failed',error=?,updated_at=? WHERE id=? AND workspace_id=?", (str(error)[:600] or "Video generation failed.", datetime.now(timezone.utc).isoformat(), job_id, identity["workspace_id"]))
            cleanup_video_clips(job)
        with db() as connection:
            job = connection.execute("SELECT * FROM video_jobs WHERE id=? AND workspace_id=?", (job_id, identity["workspace_id"])).fetchone()
        return self.send_json(video_job_response(job))

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/public-config":
            measurement_id = os.environ.get("GA4_MEASUREMENT_ID", "")
            if not re.fullmatch(r"G-[A-Z0-9]+", measurement_id):
                measurement_id = ""
            return self.send_json({"ga4_measurement_id": measurement_id})
        if path == "/api/youtube/connect":
            return self.youtube_connect_start()
        if path == "/api/youtube/callback":
            return self.youtube_connect_callback()
        if path == "/api/youtube/status":
            return self.youtube_status()
        if path == "/api/auth/google":
            return self.google_login_start()
        if path == "/api/auth/google/callback":
            return self.google_login_callback()
        if path == "/api/state":
            identity = self.session_user()
            if not identity: return self.send_json({"error": "Please sign in."}, 401)
            with db() as c:
                stories = [story_dict(r) for r in c.execute("SELECT * FROM stories WHERE workspace_id=? ORDER BY updated_at DESC", (identity["workspace_id"],))]
            profile = settings_dict(identity["workspace_id"])
            return self.send_json({"me": {"email": identity["email"], "workspace": identity["workspace_name"], "role": identity["role"]}, "settings": profile, "onboarding_complete": True, "stories": stories, "ai_enabled": script_ai_enabled()})
        if path == "/api/me":
            identity = self.session_user()
            if not identity: return self.send_json({"error": "Please sign in."}, 401)
            return self.send_json({"email": identity["email"], "workspace": identity["workspace_name"], "role": identity["role"]})
        if path == "/api/discover":
            identity = self.session_user()
            if not identity: return self.send_json({"error": "Please sign in."}, 401)
            return self.discover(identity["workspace_id"])
        job_match = re.fullmatch(r"/api/video/jobs/([0-9a-f-]{36})", path)
        if job_match:
            identity = self.session_user()
            if not identity: return self.send_json({"error": "Please sign in."}, 401)
            return self.advance_video_job(identity, job_match.group(1))
        scene_match = re.fullmatch(r"/api/video/jobs/([0-9a-f-]{36})/scenes/(\d+)", path)
        if scene_match:
            identity = self.session_user()
            if not identity: return self.send_json({"error": "Please sign in."}, 401)
            job_id, scene_number = scene_match.group(1), int(scene_match.group(2))
            with db() as connection:
                job = connection.execute("SELECT story_id,clips_json FROM video_jobs WHERE id=? AND workspace_id=?", (job_id, identity["workspace_id"])).fetchone()
            clips = json.loads(job["clips_json"] or "[]") if job else []
            if not job or scene_number < 1 or scene_number > len(clips): return self.send_error(404)
            try:
                raw = media_read(clips[scene_number - 1])
            except (FileNotFoundError, urllib.error.HTTPError):
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Disposition", "inline; filename=reen-scene-%d.mp4" % scene_number)
            self.end_headers()
            self.wfile.write(raw)
            return
        media_match = re.fullmatch(r"/api/media/(\d+)/(voiceover|video)", path)
        if media_match:
            identity = self.session_user()
            if not identity: return self.send_json({"error": "Please sign in."}, 401)
            story_id, kind = int(media_match.group(1)), media_match.group(2)
            with db() as c:
                row = c.execute("SELECT voiceover_path,video_path FROM stories WHERE id=? AND workspace_id=?", (story_id,identity["workspace_id"])).fetchone()
            field = "voiceover_path" if kind == "voiceover" else "video_path"
            if not row or not row[field]: return self.send_error(404)
            ext = "mp3" if kind == "voiceover" else ("mp4" if str(row[field]).lower().endswith(".mp4") else "webm")
            try:
                raw = media_read(row[field])
            except (FileNotFoundError, urllib.error.HTTPError):
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg" if kind == "voiceover" else ("video/mp4" if ext == "mp4" else "video/webm"))
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Content-Disposition", "inline; filename=reen-story." + ext)
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == "/":
            path = "/index.html"
        if path not in ("/index.html", "/app.js", "/analytics.js", "/favicon.svg", "/og-image.svg", "/sitemap.xml", "/robots.txt"):
            return self.send_error(404)
        file_path = FRONTEND_DIR / path.lstrip("/")
        raw = file_path.read_bytes()
        self.send_response(200)
        content_type = {"/index.html": "text/html; charset=utf-8", "/app.js": "text/javascript; charset=utf-8", "/analytics.js": "text/javascript; charset=utf-8", "/favicon.svg": "image/svg+xml", "/og-image.svg": "image/svg+xml", "/sitemap.xml": "application/xml; charset=utf-8", "/robots.txt": "text/plain; charset=utf-8"}[path]
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/youtube/disconnect":
            if not self.valid_origin(): return self.send_json({"error": "Request origin not allowed."}, 403)
            return self.youtube_disconnect()
        try:
            if not self.valid_origin(): return self.send_json({"error": "Request origin was rejected."}, 403)
            if path == "/api/youtube/upload/chunk":
                identity = self.session_user()
                if not identity: return self.send_json({"error": "Please sign in."}, 401)
                return self.youtube_upload_chunk(identity)
            video_match = re.fullmatch(r"/api/media/(\d+)/video", path)
            if video_match:
                identity = self.session_user()
                if not identity: return self.send_json({"error": "Please sign in."}, 401)
                length = int(self.headers.get("Content-Length", "0"))
                if length < 4 or length > 150_000_000: return self.send_json({"error": "Video must be under 150 MB."}, 413)
                if not self.headers.get("Content-Type", "").startswith("video/webm"): return self.send_json({"error": "Expected a WebM video preview."}, 415)
                story_id = int(video_match.group(1))
                with db() as c: row = c.execute("SELECT id FROM stories WHERE id=? AND workspace_id=?", (story_id,identity["workspace_id"])).fetchone()
                if not row: return self.send_json({"error": "Story not found in this workspace."}, 404)
                raw = self.rfile.read(length)
                if len(raw) != length or not raw.startswith(b"\x1a\x45\xdf\xa3"):
                    return self.send_json({"error": "The browser did not return a valid WebM video."}, 400)
                video_path = media_upload(identity["workspace_id"], story_id, "webm", raw, "video/webm")
                with db() as c: c.execute("UPDATE stories SET video_path=?,updated_at=? WHERE id=? AND workspace_id=?", (video_path,datetime.now(timezone.utc).isoformat(),story_id,identity["workspace_id"]))
                return self.send_json({"ok": True, "video_url": "/api/media/%d/video" % story_id})
            data = self.read_json()
            if path == "/api/signup":
                email = str(data.get("email", "")).strip().lower()
                password = str(data.get("password", ""))
                workspace_name = str(data.get("workspace", "My workspace")).strip()[:80] or "My workspace"
                if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or len(email) > 254:
                    return self.send_json({"error": "Enter a valid email address."}, 400)
                if len(password) < 8:
                    return self.send_json({"error": "Use a password with at least 8 characters."}, 400)
                if not re.search(r"[A-Z]", password):
                    return self.send_json({"error": "Include at least one uppercase letter in your password."}, 400)
                if not re.search(r"[0-9]", password):
                    return self.send_json({"error": "Include at least one number in your password."}, 400)
                if not re.search(r"[^A-Za-z0-9\s]", password):
                    return self.send_json({"error": "Include at least one special character in your password."}, 400)
                if password != str(data.get("confirm_password", "")):
                    return self.send_json({"error": "The passwords do not match."}, 400)
                now = datetime.now(timezone.utc).isoformat()
                try:
                    with db() as c:
                        user_sql = "INSERT INTO users(email,password_hash,created_at) VALUES(?,?,?)" + (" RETURNING id" if is_postgres() else "")
                        cur = c.execute(user_sql, (email,password_hash(password),now))
                        user_id = cur.fetchone()["id"] if is_postgres() else cur.lastrowid
                        workspace_sql = "INSERT INTO workspaces(name,created_at) VALUES(?,?)" + (" RETURNING id" if is_postgres() else "")
                        cur = c.execute(workspace_sql, (workspace_name,now))
                        ws = cur.fetchone()["id"] if is_postgres() else cur.lastrowid
                        c.execute("INSERT INTO memberships(workspace_id,user_id,role,created_at) VALUES(?,?, 'owner',?)", (ws,user_id,now))
                        defaults = {"niche": "Unsolved history and forgotten places", "audience": "Curious adults who enjoy well-researched stories", "region": "US", "language": "English", "schedule": "Friday · 6:00 PM", "niche_selected": "true"}
                        c.executemany("INSERT INTO settings(workspace_id,key,value) VALUES(?,?,?)", [(ws,k,v) for k,v in defaults.items()])
                except Exception as error:
                    is_duplicate = isinstance(error, sqlite3.IntegrityError) or error.__class__.__name__ in ("UniqueViolation", "IntegrityError")
                    if not is_duplicate: raise
                    return self.send_json({"error": "An account with that email already exists."}, 409)
                return self.send_json({"email":email,"workspace":workspace_name,"role":"owner"},201,self.make_session(user_id))
            if path == "/api/login":
                email = str(data.get("email", "")).strip().lower(); password = str(data.get("password", ""))
                with db() as c: user = c.execute("SELECT id,password_hash FROM users WHERE email=?", (email,)).fetchone()
                if not user or not password_matches(password, user["password_hash"]):
                    time.sleep(0.25)
                    return self.send_json({"error": "Email or password is incorrect."}, 401)
                with db() as c:
                    ws = c.execute("SELECT w.name,m.role FROM memberships m JOIN workspaces w ON w.id=m.workspace_id WHERE m.user_id=? ORDER BY m.created_at LIMIT 1", (user["id"],)).fetchone()
                headers=self.make_session(user["id"])
                return self.send_json({"email":email,"workspace":ws["name"] if ws else "My workspace","role":ws["role"] if ws else "owner"},200,headers)
            if path == "/api/logout":
                return self.send_json({"ok": True}, 200, self.clear_session())
            identity = self.session_user()
            if not identity: return self.send_json({"error": "Please sign in."}, 401)
            workspace_id = identity["workspace_id"]
            if path == "/api/video/cancel-all": return self.cancel_all_video_jobs(identity)
            if path == "/api/video/estimate":
                story_id = int(data.get("id", 0))
                resolution = str(data.get("resolution", "360p"))
                if resolution not in ("360p", "720p"):
                    return self.send_json({"error": "Choose 360p or 720p video quality."}, 400)
                with db() as connection:
                    story = connection.execute("SELECT voiceover_path FROM stories WHERE id=? AND workspace_id=?", (story_id, workspace_id)).fetchone()
                if not story: return self.send_json({"error": "Story not found in this workspace."}, 404)
                if not story["voiceover_path"]: return self.send_json({"error": "Generate the ElevenLabs narration before estimating video cost."}, 400)
                duration = audio_duration(media_read(story["voiceover_path"]))
                count = max(4, min(30, int((duration + 14) // 15)))
                seconds = max(1, int(duration + 0.999))
                return self.send_json({"duration": duration, "clips": count, "render_seconds": seconds, "estimated_credits": seconds, "resolution": resolution, "provider": "json2video"})
            if path == "/api/video/start": return self.start_video_job(identity, data)
            if path == "/api/youtube/upload/start": return self.youtube_upload_start(identity, data)
            if path == "/api/niche-ideas":
                profile = settings_dict(workspace_id)
                key = os.environ.get("OPENAI_API_KEY")
                if not key: return self.send_json({"error": "Niche idea generation needs OPENAI_API_KEY on the Reen backend."}, 503)
                prompt = "Suggest 8 distinct, viable YouTube channel niches for this creator. Current interest: " + profile.get("niche", "open to ideas") + ". Audience: " + profile.get("audience", "general viewers") + ". Region: " + profile.get("region", "global") + ". Avoid generic categories; each niche should be narrow enough for repeatable original stories and research. Return ONLY a JSON array of objects with string fields name and description."
                model = os.environ.get("OPENAI_MODEL", "gpt-6.2-sol")
                req = urllib.request.Request("https://api.openai.com/v1/responses", data=json.dumps({"model":model,"input":prompt}).encode(), headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"}, method="POST")
                try:
                    with urllib.request.urlopen(req, timeout=90) as resp: result=json.loads(resp.read())
                except urllib.error.HTTPError as e:
                    print("[reen] niche generation failed:", e.code, e.read(1000).decode("utf-8", "replace"))
                    return self.send_json({"error": "Niche idea generation failed. Check the OpenAI key, model, and account access."}, 502)
                text = "\n".join(part.get("text","") for item in result.get("output",[]) for part in item.get("content",[]) if part.get("type")=="output_text")
                try:
                    ideas=json.loads(text)
                except json.JSONDecodeError:
                    match=re.search(r"\[.*\]",text,re.S)
                    ideas=json.loads(match.group(0)) if match else []
                ideas=[{"name":str(x.get("name",""))[:80],"description":str(x.get("description",""))[:220]} for x in ideas if isinstance(x,dict) and x.get("name") and x.get("description")][:12]
                return self.send_json({"ideas":ideas})
            if path == "/api/voiceover":
                story_id = int(data.get("id", 0))
                with db() as c: row = c.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (story_id,workspace_id)).fetchone()
                if not row: return self.send_json({"error": "Story not found in this workspace."}, 404)
                with db() as c: active_job = c.execute("SELECT id FROM video_jobs WHERE story_id=? AND workspace_id=? AND status IN ('starting','running','assembling') LIMIT 1", (story_id,workspace_id)).fetchone()
                if active_job: return self.send_json({"error": "Wait for the current AI video job to finish before replacing its narration."}, 409)
                story = story_dict(row)
                script = extract_narration(story.get("script", ""))
                minimum_words = minimum_narration_words(row["format"])
                if not script or len(re.findall(r"\b[\w’'-]+\b", script, re.UNICODE)) < minimum_words: return self.send_json({"error": "Write the complete spoken story before generating voiceover. This %s format needs at least %d spoken words; an outline or a few lines is not enough." % (row["format"], minimum_words)}, 400)
                if len(script) > 40000: return self.send_json({"error": "The script is longer than the voice service supports. Shorten it before generating narration."}, 400)
                api_key = os.environ.get("ELEVENLABS_API_KEY")
                if not api_key: return self.send_json({"error": "Voice generation needs an ELEVENLABS_API_KEY on the Reen server."}, 503)
                voice_id = os.environ.get("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")
                model_id = os.environ.get("ELEVENLABS_MODEL", "eleven_flash_v2_5")
                voice_url = "https://api.elevenlabs.io/v1/text-to-speech/" + urllib.parse.quote(voice_id, safe="") + "?output_format=mp3_44100_128"
                voice_style = str(data.get("voice_style", story.get("voice_style", "documentary")))
                styles = {"documentary": {"stability": 0.68, "similarity_boost": 0.75}, "warm": {"stability": 0.42, "similarity_boost": 0.75}, "dramatic": {"stability": 0.28, "similarity_boost": 0.75, "style": 0.55}}
                if voice_style not in styles: voice_style = "documentary"
                body = json.dumps({"text": script, "model_id": model_id, "voice_settings": styles[voice_style]}).encode()
                req = urllib.request.Request(voice_url, data=body, headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"}, method="POST")
                try:
                    with urllib.request.urlopen(req, timeout=120) as resp: audio = resp.read(100_000_001)
                except urllib.error.HTTPError as e:
                    print("[reen] voice generation failed:", e.code, e.read(1000).decode("utf-8", "replace"))
                    return self.send_json({"error": "Voice generation failed. Check the ElevenLabs key, voice ID, and account access."}, 502)
                if len(audio) > 100_000_000: return self.send_json({"error": "The generated narration is too large."}, 413)
                with db() as c:
                    old = c.execute("SELECT video_path FROM stories WHERE id=? AND workspace_id=?", (story_id,workspace_id)).fetchone()
                audio_path = media_upload(workspace_id, story_id, "mp3", audio, "audio/mpeg")
                if old: media_delete(old["video_path"])
                with db() as c: c.execute("UPDATE stories SET voiceover_path=?,video_path='',updated_at=? WHERE id=? AND workspace_id=?", (audio_path,datetime.now(timezone.utc).isoformat(),story_id,workspace_id))
                return self.send_json({"ok": True, "voiceover_url": "/api/media/%d/voiceover" % story_id, "ai_generated": True})
            if path == "/api/settings":
                allowed = {"niche", "audience", "region", "language", "schedule"}
                with db() as c:
                    for k, v in data.items():
                        if k in allowed and isinstance(v, str):
                            c.execute("INSERT INTO settings(workspace_id,key,value) VALUES(?,?,?) ON CONFLICT(workspace_id,key) DO UPDATE SET value=excluded.value", (workspace_id,k, v[:500]))
                    if isinstance(data.get("niche"), str) and data["niche"].strip():
                        c.execute("INSERT INTO settings(workspace_id,key,value) VALUES(?, 'niche_selected','true') ON CONFLICT(workspace_id,key) DO UPDATE SET value='true'", (workspace_id,))
                return self.send_json({"settings": settings_dict(workspace_id)})
            if path == "/api/stories":
                title = str(data.get("title", "")).strip()[:240]
                if not title:
                    return self.send_json({"error": "Enter a story idea."}, 400)
                now = datetime.now(timezone.utc).isoformat()
                with db() as c:
                    insert_sql = "INSERT INTO stories(workspace_id,title,format,status,sources,created_at,updated_at) VALUES(?,?,?,?,?,?,?)" + (" RETURNING id" if is_postgres() else "")
                    cur = c.execute(insert_sql, (workspace_id,title, str(data.get("format", "Long-form · 6–8 minutes"))[:100], "Idea", json.dumps(data.get("sources", [])[:12]), now, now))
                    story_id = cur.fetchone()["id"] if is_postgres() else cur.lastrowid
                    story = story_dict(c.execute("SELECT * FROM stories WHERE id=?", (story_id,)).fetchone())
                return self.send_json({"story": story}, 201)
            m = re.fullmatch(r"/api/stories/(\d+)", path)
            if m:
                sid = int(m.group(1)); fields = {k: data[k] for k in ("title", "format", "status", "script", "publish_at", "sources", "voice_style", "characters") if k in data}
                if "sources" in fields: fields["sources"] = json.dumps(fields["sources"])
                if "characters" in fields: fields["characters_json"] = json.dumps(fields.pop("characters"))
                if not fields: return self.send_json({"error": "No fields to update."}, 400)
                with db() as c: existing = c.execute("SELECT title,script,voice_style,characters_json,voiceover_path,video_path FROM stories WHERE id=? AND workspace_id=?", (sid,workspace_id)).fetchone()
                if not existing: return self.send_json({"error": "Story not found."}, 404)
                invalidate_voice = ("script" in fields and fields["script"] != existing["script"]) or ("title" in fields and fields["title"] != existing["title"]) or ("voice_style" in fields and fields["voice_style"] != existing["voice_style"])
                invalidate_video = invalidate_voice or ("characters_json" in fields and fields["characters_json"] != existing["characters_json"])
                if invalidate_video:
                    with db() as c: active_job = c.execute("SELECT id FROM video_jobs WHERE story_id=? AND workspace_id=? AND status IN ('starting','running','assembling') LIMIT 1", (sid,workspace_id)).fetchone()
                    if active_job: return self.send_json({"error": "Wait for the current AI video job to finish before changing its script, cast, or voice."}, 409)
                if invalidate_voice:
                    fields["voiceover_path"] = ""
                if invalidate_video:
                    fields["video_path"] = ""
                fields["updated_at"] = datetime.now(timezone.utc).isoformat()
                with db() as c:
                    c.execute("UPDATE stories SET " + ",".join(k + "=?" for k in fields) + " WHERE id=? AND workspace_id=?", list(fields.values()) + [sid,workspace_id])
                    row = c.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (sid,workspace_id)).fetchone()
                if not row: return self.send_json({"error": "Story not found."}, 404)
                if invalidate_video:
                    if invalidate_voice: media_delete(existing["voiceover_path"])
                    media_delete(existing["video_path"])
                return self.send_json({"story": story_dict(row)})
            if path == "/api/draft":
                story = data.get("story", {})
                if not story.get("id"): return self.send_json({"error": "Save the story before drafting."}, 400)
                with db() as c: owned = c.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (int(story["id"]),workspace_id)).fetchone()
                if not owned: return self.send_json({"error": "Story not found in this workspace."}, 404)
                text = self.generate_draft(story_dict(owned), workspace_id)
                now = datetime.now(timezone.utc).isoformat()
                with db() as c:
                    c.execute("UPDATE stories SET script=?,status='In review',voiceover_path='',video_path='',updated_at=? WHERE id=? AND workspace_id=?", (text, now, int(story["id"]),workspace_id))
                media_delete(owned["voiceover_path"])
                media_delete(owned["video_path"])
                return self.send_json({"script": text, "ai_enabled": script_ai_enabled()})
            if path == "/api/schedule":
                sid = int(data.get("id", 0)); when = str(data.get("publish_at", ""))[:40]
                with db() as c:
                    c.execute("UPDATE stories SET publish_at=?,status='Scheduled',updated_at=? WHERE id=? AND workspace_id=?", (when, datetime.now(timezone.utc).isoformat(), sid,workspace_id))
                    row = c.execute("SELECT * FROM stories WHERE id=? AND workspace_id=?", (sid,workspace_id)).fetchone()
                if not row: return self.send_json({"error": "Story not found."}, 404)
                return self.send_json({"story": story_dict(row), "message": "Saved to Reen's local planning calendar. YouTube upload is not connected yet."})
            return self.send_json({"error": "Not found."}, 404)
        except RuntimeError as e:
            return self.send_json({"error": str(e)}, 503)
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            return self.send_json({"error": str(e)}, 400)
        except Exception as e:
            print("[reen] request error:", repr(e))
            return self.send_json({"error": "Something went wrong. Check the local server log."}, 500)

    def discover(self, workspace_id):
        s = settings_dict(workspace_id)
        query = urllib.parse.quote(s.get("niche", "history"))
        region = s.get("region", "US").upper()
        lang = "en" if s.get("language", "English").lower().startswith("en") else s.get("language", "en")[:2].lower()
        cache_key = (query, region, lang)
        cached = DISCOVERY_CACHE.get(cache_key)
        if cached and time.time() - cached[0] < DISCOVERY_CACHE_TTL:
            result = dict(cached[1]); result["cached"] = True
            return self.send_json(result)
        url = "https://news.google.com/rss/search?q=" + query + "&hl=" + urllib.parse.quote(lang) + "&gl=" + urllib.parse.quote(region) + "&ceid=" + urllib.parse.quote(region + ":" + lang)
        req = urllib.request.Request(url, headers={"User-Agent": "ReenCreatorResearch/0.1 (local app)"})
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                root = ET.fromstring(resp.read(2_000_000))
            items = []
            for item in root.findall("./channel/item")[:25]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = re.sub("<[^>]*>", " ", item.findtext("description") or "")
                desc = " ".join(desc.split())[:500]
                source = item.find("source")
                pub = (item.findtext("pubDate") or "").strip()
                items.append({"title": title, "url": link, "description": desc, "source": (source.text if source is not None else "News source"), "published": pub})
            result = {"items": items, "query": s.get("niche"), "provider": "Google News RSS", "note": "Recent news matches, not YouTube view or search-volume rankings. Verify each source before using it."}
            DISCOVERY_CACHE[cache_key] = (time.time(), result)
            return self.send_json(result)
        except Exception as e:
            print("[reen] discovery error:", repr(e))
            if cached:
                result = dict(cached[1]); result["cached"] = True; result["stale"] = True
                result["note"] = "Showing cached coverage because the news feed is temporarily unavailable. Verify each source before using it."
                return self.send_json(result)
            return self.send_json({"error": "Could not reach the public news feed. Check your internet connection and try again."}, 502)

    def generate_draft(self, story, workspace_id):
        sources = story.get("sources", [])
        profile = settings_dict(workspace_id)
        niche = profile.get("niche", "General stories")
        audience = profile.get("audience", "General viewers")
        language = profile.get("language", "English")
        video_format = str(story.get("format", "Long-form · 6–8 minutes"))
        characters = story.get("characters", [])
        character_line = ", ".join(characters) if characters else "No added characters; use a narrator-led documentary approach."
        source_text = "\n".join("- " + str(x.get("title", "")) + " | " + str(x.get("source", "")) + " | " + str(x.get("url", "")) + "\n  " + str(x.get("description", "")) for x in sources[:8]) or "No sources supplied. Do not state unsupported specifics; mark research gaps clearly."
        prompt = (
            "You are Reen's scriptwriter. Create a genuinely niche-specific, original YouTube script.\n"
            "CHANNEL NICHE: " + niche + "\n"
            "INTENDED AUDIENCE: " + audience + "\n"
            "LANGUAGE: Write naturally in " + language + ".\n"
            "VIDEO FORMAT: " + video_format + "\n"
            "STORY TOPIC: " + str(story.get("title", "")) + "\n\n"
            "SELECTED CHARACTERS / ROLES: " + character_line + "\n"
            "First establish why this particular story matters to this niche and audience. Make that connection clear in the hook, framing, examples, and takeaway; do not merely mention the niche in the introduction. If the topic or sources do not meaningfully fit the niche, say so and suggest a better niche-relevant angle instead of forcing a connection. Use an engaging but accurate narrative voice suited to the audience and format.\n\n"
            "RESEARCH LEADS (unverified; they are not proof):\n" + source_text + "\n\n"
            "Return these sections exactly: WORKING TITLE; NICHE-SPECIFIC ANGLE; VIDEO SCRIPT — NARRATION ONLY; the complete spoken narration; END NARRATION; FACT-CHECK NOTES (NOT NARRATED). Write the entire story word for word from opening hook through its conclusion. For a 6–8 minute format, provide at least 600 spoken words and aim for the full requested runtime. A summary, outline, beat list, teaser, or placeholder is not a script and is unacceptable. Inside narration delimiters write spoken words only: never add speaker cues such as 'Narrator says:' or 'Narrator:', headings, stage directions, or fact-check notes. Match the requested runtime as closely as the format allows. Cite relevant source URLs in fact-check notes, not in spoken narration. Never invent facts, dates, quotes, or source details. Mark uncertain claims for verification. Do not copy or closely paraphrase source wording. Add original context and commentary."
        )
        ai = script_ai_config()
        if not ai["key"]:
            key_name = "OPENROUTER_API_KEY" if ai["provider"] == "openrouter" else "OPENAI_API_KEY"
            raise RuntimeError("Script generation is not configured. Add %s to the Reen backend environment." % key_name)
        if ai["provider"] not in ("openrouter", "openai"):
            raise RuntimeError("Unsupported REEN_SCRIPT_PROVIDER. Choose openrouter or openai.")
        body = json.dumps({"model": ai["model"], "input": prompt, "store": False}).encode()
        headers = {"Authorization": "Bearer " + ai["key"], "Content-Type": "application/json"}
        if ai["provider"] == "openrouter":
            headers["X-Title"] = "Reen Script Writer"
        req = urllib.request.Request(ai["url"], data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=90) as resp: result = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            try:
                message = json.loads(detail).get("error", {}).get("message", "")
            except (json.JSONDecodeError, AttributeError):
                message = ""
            if e.code in (401, 403):
                message = ai["provider"].title() + " rejected the API key or model. Check the key and model access."
            elif e.code == 429:
                message = ai["provider"].title() + " usage limit reached. Check your account limits or try again shortly."
            raise RuntimeError(message or (ai["provider"].title() + " request failed (HTTP " + str(e.code) + ")."))
        except (urllib.error.URLError, TimeoutError):
            raise RuntimeError("Could not reach " + ai["provider"].title() + ". Check the backend network and try again.")
        out = []
        for item in result.get("output", []):
            for part in item.get("content", []):
                if part.get("type") == "output_text": out.append(part.get("text", ""))
        draft = "\n".join(out).strip()
        if not draft:
            raise RuntimeError("The script provider returned no text. Please try generating the story again.")
        minimum_words = minimum_narration_words(video_format)
        if narration_word_count(draft) < minimum_words:
            raise RuntimeError("The script provider returned an outline or an incomplete narration (%d spoken words; %d required for %s). Generate the full spoken story again before making a video." % (narration_word_count(draft), minimum_words, video_format))
        return draft


if __name__ == "__main__":
    init_db()
    print("Reen is running at http://127.0.0.1:%d" % PORT)
    print("Press Ctrl+C to stop. Data is stored in backend/reen.sqlite3.")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
