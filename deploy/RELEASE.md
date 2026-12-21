# Release routine

How a code change gets from your laptop to the server. The server never builds
anything: it only pulls images from Docker Hub, so **a change is not live until a
new image is pushed and the server pulls it.**

```
change code -> run tests -> build + push NEW tags -> bump tags in repo -> server pulls -> smoke test
```

Images: `vaibhavsahni0603/xooms-api` and `vaibhavsahni0603/xooms-web`. They are
versioned **separately**. Only rebuild the one you changed.

| Changed files | Rebuild |
|---|---|
| `app/*.py`, `requirements.txt`, `Dockerfile` | **api** |
| `app/frontend/**` | **web** |
| `db/`, `V4_*.sql`, `compose.prod.yaml` | neither (just `git pull` on the server; SQL only runs on an empty DB) |

## 1. Prepare (on your computer)
```bash
git checkout main && git pull origin main
git log --oneline -1          # is this the commit you mean to release?
```
Docker Desktop must be running, and `docker login -u vaibhavsahni0603` done.

## 2. Run the tests (must pass before you build)
```bash
python3 -m venv .venv && source .venv/bin/activate     # first time only
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
```
Front-end: `cd app/frontend && npm ci && npm run build` must succeed.

## 3. Pick new version numbers
**Never reuse or overwrite a tag.** Servers and Docker's cache trust that a tag
never changes. Look at the current ones in `compose.prod.yaml` and add one
(`0.1.1` -> `0.1.2`).

## 4. Build and push
`--no-cache` stops Docker reusing layers built from older files.

API (from the repo root):
```bash
docker buildx build --no-cache --platform linux/amd64,linux/arm64 \
  -t vaibhavsahni0603/xooms-api:NEW_API_TAG --push .
```

Web (from `app/frontend`; `VITE_API_URL=/api` is baked in at build time and must be set):
```bash
cd app/frontend
docker buildx build --no-cache --platform linux/amd64,linux/arm64 \
  --build-arg VITE_API_URL=/api \
  -t vaibhavsahni0603/xooms-web:NEW_WEB_TAG --push .
```

Check the push. The output must list `linux/amd64` (the EC2 server needs it):
```bash
docker buildx imagetools inspect vaibhavsahni0603/xooms-api:NEW_API_TAG | grep Platform
docker buildx imagetools inspect vaibhavsahni0603/xooms-web:NEW_WEB_TAG | grep Platform
```

## 5. Bump the tags in the repo
Edit the defaults in `compose.prod.yaml` so new servers start the right versions:
```yaml
image: vaibhavsahni0603/xooms-api:${API_TAG:-NEW_API_TAG}
image: vaibhavsahni0603/xooms-web:${WEB_TAG:-NEW_WEB_TAG}
```
```bash
git add compose.prod.yaml && git commit -m "Release api NEW_API_TAG / web NEW_WEB_TAG" && git push origin main
```

## 6. Deploy to the server
Connect (EC2 console -> Connect -> EC2 Instance Connect, user `ubuntu`), then:
```bash
cd /opt/xooms
sudo git pull --ff-only                                  # gets the new tags
sudo docker compose -f compose.prod.yaml pull            # downloads the new images
sudo docker compose -f compose.prod.yaml up -d           # restarts only what changed
sudo docker compose -f compose.prod.yaml ps              # db, api healthy; web up
```
If `git pull` complains about local changes to `compose.prod.yaml`, someone edited
it on the server by hand: `sudo git checkout compose.prod.yaml`, then pull again.

A brand-new server needs none of this: the user-data script does the clone,
secrets and first start, and picks up the tags committed in step 5.

## 7. Smoke test (tests cannot see deployment mistakes)
```bash
curl -s http://localhost/api/health                       # {"status":"ok"}
sudo docker compose -f compose.prod.yaml images           # shows the tags actually running
sudo docker compose -f compose.prod.yaml logs --tail=20 api
```
Then in the browser, hard refresh (Ctrl+Shift+R) and try the thing you changed.
To prove the new web build is being served, compare the JS file name:
```bash
sudo docker compose -f compose.prod.yaml logs web | grep -o "assets/index-[A-Za-z0-9_-]*\.js" | tail -1
```
It should differ from the previous release's file name.

## Rollback
Old images stay on Docker Hub, so going back is one line in `/opt/xooms/.env`:
```bash
echo 'API_TAG=PREVIOUS_TAG' | sudo tee -a .env      # and/or WEB_TAG=...
sudo docker compose -f compose.prod.yaml pull && sudo docker compose -f compose.prod.yaml up -d
```
(Remove the line again once the fix is released, or the override will keep winning
over the defaults in `compose.prod.yaml`.)

## Pitfalls we have already hit
- **Built from stale code.** Your local copy was behind `main`, and Docker reused cached layers, so the "new" image held old code. Always `git pull`, check `git log`, use `--no-cache`.
- **Reused tag.** Push a new number every time.
- **Forgot `VITE_API_URL=/api`.** The site loads but every API call fails.
- **Wrong architecture.** Images must include `linux/amd64` (the `imagetools inspect` check).
- **Tags are server-side config.** Pushing an image does nothing until the server pulls.
- **Data.** Terminating the instance deletes the database. Seed/init SQL only runs on an empty volume; `down -v` wipes data.
