"""One-time Spotify sign-in for spotify-playlist-sync's own Spotify app (SPOTIFY_CLIENT_ID).

Run it on a computer with a browser (stdlib only):
    uv run --no-project python spotify_login.py CLIENT_ID [OUT]
It prints a Spotify sign-in link, waits for Spotify to send the browser back to
http://127.0.0.1:8888/callback (the app's Redirect URI), and writes the login to OUT
(default spotify-token.json). Copy that file to the mirror's state dir; see docs/MUSIC.md.
Uses PKCE, so the app has no secret to store.
"""
import base64, hashlib, json, os, secrets, sys, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
import time

REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "playlist-read-private playlist-read-collaborative"


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    client_id, out = sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else "spotify-token.json"
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    print("Sign in to Spotify with the account that collaborates on the mirrored playlists:\n"
          "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
              "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT, "scope": SCOPES,
              "state": state, "code_challenge_method": "S256", "code_challenge": challenge}), flush=True)

    got = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if urllib.parse.urlsplit(self.path).path == "/callback" and q.get("state") == [state]:
                got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(("Signed in; you can close this page." if "code" in got
                              else "Spotify sign-in failed: " + got.get("error", "unexpected request")).encode())

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 8888), Handler)
    server.timeout = 30
    deadline = time.time() + 900
    while not got:
        if time.time() > deadline:
            sys.exit("timed out waiting for Spotify")
        server.handle_request()
    if "code" not in got:
        sys.exit(f"Spotify sign-in failed: {got.get('error')}")

    req = urllib.request.Request("https://accounts.spotify.com/api/token", urllib.parse.urlencode({
        "grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT,
        "client_id": client_id, "code_verifier": verifier}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as r:
        tok = json.load(r)
    me = urllib.request.Request("https://api.spotify.com/v1/me",
                                headers={"Authorization": f"Bearer {tok['access_token']}"})
    with urllib.request.urlopen(me, timeout=60) as r:
        user = json.load(r)
    with open(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"refresh_token": tok["refresh_token"], "access_token": tok["access_token"],
                   "expires": time.time() + int(tok.get("expires_in", 3600))}, f)
    print(f"Signed in as {user.get('display_name') or user.get('id')}; wrote {out}")


if __name__ == "__main__":
    main()
