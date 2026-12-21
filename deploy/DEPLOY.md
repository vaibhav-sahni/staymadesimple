# Deploying XOOMS to AWS EC2

Stack: `postgres:16` + `vaibhavsahni0603/xooms-api` (uvicorn) + `vaibhavsahni0603/xooms-web` (nginx, port 80).
Both images (tag `0.1.0`) are published for **linux/amd64** (and arm64), so they run on a t3.micro.

## 1. Launch the instance
1. EC2 → Launch instance → **Ubuntu 22.04/24.04 LTS**, type **t3.micro**, 20 GB gp3 disk.
2. Security group inbound: **TCP 80** from anywhere, **TCP 22** from *your IP only*. Do not open 5432 or 8000.
3. Advanced details → **User data**: paste the contents of `deploy/ec2-user-data.sh`, then launch.
   (If the GitHub repo is private, clone it manually instead — see "Manual setup".)

## 2. Wait and verify (~3–5 min)
```bash
ssh ubuntu@<public-ip>
tail -f /var/log/xooms-setup.log          # ends after "up -d"
cd /opt/xooms && docker compose -f compose.prod.yaml ps   # db, api healthy; web up
curl -i http://localhost/api/health
```
Open `http://<public-ip>/` in a browser.

## Manual setup (without user data)
```bash
sudo bash deploy/ec2-user-data.sh        # or: REPO_URL=<url> sudo -E bash ...
```
Or, with Docker already installed: clone the repo, `cp .env.example .env`, put real values
(`openssl rand -hex 24`) in it, then `docker compose -f compose.prod.yaml up -d`.

## Operations
```bash
cd /opt/xooms
docker compose -f compose.prod.yaml logs -f api
# Update to a new image version: set API_TAG and/or WEB_TAG in .env, then
docker compose -f compose.prod.yaml pull && docker compose -f compose.prod.yaml up -d
# Reset DB (DELETES DATA; init/seed run only on an empty volume)
docker compose -f compose.prod.yaml down -v && docker compose -f compose.prod.yaml up -d
```
Containers use `restart: unless-stopped`, so they come back after a reboot.

## Notes
- `.env` is generated on the server with random secrets; it is git-ignored. Back it up — losing `DB_PASSWORD` after the DB volume exists locks you out of the DB.
- Traffic is plain HTTP. For HTTPS, put a domain in front (Route 53 + ALB/ACM, or Caddy/certbot).
- Optional: attach an Elastic IP so the address survives stop/start.
