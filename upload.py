import os
import json
import glob
import requests

FOLDER = "reality-rewired-videos"
DONE_FILE = "uploaded.json"
MAX_PER_RUN = 4


def get_access_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    })
    r.raise_for_status()
    return r.json()["access_token"]


def load_done():
    if os.path.exists(DONE_FILE):
        with open(DONE_FILE) as f:
            return json.load(f)
    return []


def save_done(done):
    with open(DONE_FILE, "w") as f:
        json.dump(done, f, indent=2)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        lines = f.read().strip().splitlines()
    title = lines[0].strip()[:100] if lines else "Untitled"
    description = "\n".join(lines[1:]).strip()
    return title, description


def upload(token, video_path, title, description, is_short):
    if is_short and "#shorts" not in description.lower():
        description = description + "\n#Shorts"
    metadata = {
        "snippet": {"title": title, "description": description, "categoryId": "22"},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": "video/mp4",
    }
    start = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers=headers,
        data=json.dumps(metadata),
    )
    start.raise_for_status()
    upload_url = start.headers["Location"]
    with open(video_path, "rb") as f:
        res = requests.put(upload_url, data=f, headers={"Content-Type": "video/mp4"})
    res.raise_for_status()
    return res.json()["id"]


def main():
    done = load_done()
    token = get_access_token()
    videos = sorted(glob.glob(FOLDER + "/*.mp4"))
    count = 0
    for video in videos:
        if video in done:
            continue
        text_path = video[:-4] + ".txt"
        if not os.path.exists(text_path):
            print("No text file yet for", video, "- skipping")
            continue
        if count >= MAX_PER_RUN:
            break
        title, description = read_text(text_path)
        is_short = "short" in os.path.basename(video).lower()
        try:
            video_id = upload(token, video, title, description, is_short)
            print("Uploaded", video, "as", video_id)
            done.append(video)
            save_done(done)
            count += 1
        except Exception as e:
            print("Failed", video, e)
            break


main()
