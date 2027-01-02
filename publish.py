"""Daily poster: sends the next video in the queue to YouTube and Instagram.

Queue = every .mp4 with a matching .txt, in topic and part order.
uploaded.json    = already on YouTube
ig_uploaded.json = already on Instagram
Set DRY_RUN=true to check the keys and show what is next, without posting.
"""
import glob
import json
import os
import re
import sys
import time
from urllib.parse import quote

import requests

YT_DONE = "uploaded.json"
IG_DONE = "ig_uploaded.json"
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"


def natural_key(path):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", path.lower())]


def load(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f)


def save(path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def next_video(done):
    for video in sorted(glob.glob("./*.mp4"), key=natural_key):
        if video not in done and os.path.exists(video[:-4] + ".txt"):
            return video
    return None


def read_text(video):
    with open(video[:-4] + ".txt", encoding="utf-8") as f:
        lines = f.read().strip().splitlines()
    return lines[0].strip()[:100], "\n".join(lines[1:]).strip()


def check(r):
    if not r.ok:
        # Only the response body: request URLs can contain tokens.
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")
    return r


# ---------- YouTube ----------
def yt_token():
    r = requests.post("https://oauth2.googleapis.com/token", timeout=60, data={
        "client_id": os.environ["YTP_CLIENT_ID"].strip(),
        "client_secret": os.environ["YTP_CLIENT_SECRET"].strip(),
        "refresh_token": os.environ["YTP_REFRESH_TOKEN"].strip(),
        "grant_type": "refresh_token",
    })
    return check(r).json()["access_token"]


def yt_upload(token, video):
    title, description = read_text(video)
    meta = {
        "snippet": {"title": title, "description": description, "categoryId": "28"},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},
    }
    start = check(requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4"},
        data=json.dumps(meta), timeout=60))
    with open(video, "rb") as f:
        res = check(requests.put(start.headers["Location"], data=f,
                                 headers={"Content-Type": "video/mp4"}, timeout=900))
    return res.json()["id"]


# ---------- Instagram ----------
def ig_account():
    token = os.environ["IG_ACCESS_TOKEN"].strip()
    if token.startswith("IG"):  # token from Instagram login
        base = "https://graph.instagram.com/v23.0"
        who = check(requests.get(f"{base}/me", timeout=60, params={
            "fields": "user_id,username", "access_token": token})).json()
        user_id = who["user_id"]
    else:  # token from Facebook / business login
        base = "https://graph.facebook.com/v23.0"
        user_id = "17841459529830626"
        who = check(requests.get(f"{base}/{user_id}", timeout=60, params={
            "fields": "username", "access_token": token})).json()
    print("Instagram account:", who.get("username"))
    return base, user_id, token


def ig_caption(video):
    title, description = read_text(video)
    title = re.sub(r"\(Part \d+/\d+\)|#shorts", "", title, flags=re.I).strip()
    description = re.sub(r"#shorts\b", "#reels", description, flags=re.I)
    return f"{title}\n\n{description}"


def ig_upload(account, video):
    base, user_id, token = account
    repo = os.environ["GITHUB_REPOSITORY"]
    sha = os.environ["GITHUB_SHA"]
    url = f"https://raw.githubusercontent.com/{repo}/{sha}/{quote(video[2:])}"
    box = check(requests.post(f"{base}/{user_id}/media", timeout=120, data={
        "media_type": "REELS", "video_url": url, "caption": ig_caption(video),
        "is_ai_generated": "true", "share_to_feed": "true",
        "access_token": token})).json()["id"]
    for _ in range(60):
        status = check(requests.get(f"{base}/{box}", timeout=60, params={
            "fields": "status_code,status", "access_token": token})).json()
        if status.get("status_code") == "FINISHED":
            break
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video: {status}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram was still processing after 10 minutes")
    return check(requests.post(f"{base}/{user_id}/media_publish", timeout=120, data={
        "creation_id": box, "access_token": token})).json()["id"]


def run(name, done_file, login, upload):
    done = load(done_file)
    video = next_video(done)
    try:
        account = login()
        print(f"{name}: keys OK. Next in queue: {video or 'nothing'}")
        if DRY_RUN or not video:
            return True
        post_id = upload(account, video)
        done.append(video)
        save(done_file, done)
        print(f"{name}: posted {video} as {post_id}")
        return True
    except Exception as e:
        print(f"::error::{name} failed: {type(e).__name__}: {e if isinstance(e, (RuntimeError, KeyError)) else ''}")
        return False


if __name__ == "__main__":
    ok = [run("YouTube", YT_DONE, yt_token, yt_upload),
          run("Instagram", IG_DONE, ig_account, ig_upload)]
    sys.exit(0 if all(ok) else 1)
