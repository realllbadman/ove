# Deploy OVEX Research on the VPS

Real config: app dir `/opt/ovex`, runs on `127.0.0.1:8013`, systemd unit
`ovex`, nginx vhost for `ovexresearch.com`, user `www-data`.

**A) first-time deploy** below, **B) redeploy** further down. Already live and you
only changed code? Jump to **B**.

---

## Pre-flight (once)

- VPS with sudo (Ubuntu/Debian), Python 3.10+.
- DNS: **A record** for `ovexresearch.com` (and `www`) → the VPS IP.
- Port **8013** must be free — this box already runs peptides on 8005 and
  another app on 8006:
  ```bash
  sudo ss -ltnp | grep 8013      # empty = free
  ```
  If taken, pick a new port and change it in the systemd unit **and** nginx.

---

## A) First-time deploy

### 1. Get the code onto the server
```bash
sudo mkdir -p /opt/ovex
sudo chown $USER:$USER /opt/ovex
git clone https://github.com/realllbadman/ove.git /opt/ovex
cd /opt/ovex
```

### 2. Virtualenv + dependencies
```bash
cd /opt/ovex
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

### 3. Create the server .env  (NEVER comes from git — set it by hand)
```bash
cp .env.example .env
nano .env
```
Fill in for real:
- `SMTP_PASSWORD=` the Gmail App Password (16 chars, spaces are stripped)
- `SMTP_USER=ovexreseaarch@gmail.com`
- `OWNER_EMAIL=ovexreseaarch@gmail.com` and `BUSINESS_EMAIL=ovexreseaarch@gmail.com` — orders, messages and the
  contact address shown on the site all use this one inbox. Gmail files mail an
  account sends to itself under All Mail / Sent, so if order alerts don't show
  in the Inbox, look there (or add a filter: from:ovexreseaarch@gmail.com → Never send to Spam).
- `ADMIN_USERNAME` / `ADMIN_PASSWORD` — make this long and random. `/admin` is
  HTTP Basic on the public internet and exposes every order and customer.
- `BUSINESS_NAME=OVEX Research`, `WHATSAPP=+10000000000`,
  `DIRECT_PHONE=+10000000000`, `OWNER_PHONE=+1 (000) 000-0000`
- `MIN_ORDER=0`, `FREE_SHIP_THRESHOLD=250`,
  `PAYMENT_METHODS=Cash App,Zelle,Apple Pay,Chime,PayPal,Bitcoin`

> **The server `.env` overrides the code defaults.** If a value looks wrong on
> the live site, it's almost always this file.

### 4. Permissions (SQLite + uploaded COAs must be writable by www-data)
```bash
sudo chown -R www-data:www-data /opt/ovex
sudo chmod 640 /opt/ovex/.env
```

### 5. Install the systemd service
```bash
sudo cp /opt/ovex/deploy/ovex.service /etc/systemd/system/ovex.service
sudo systemctl daemon-reload
sudo systemctl enable --now ovex
systemctl status ovex --no-pager        # active (running)
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8013/   # 200
# NB: use a GET. `curl -I` sends HEAD, which these routes don't allow, so it
# returns "405 Method Not Allowed" with "allow: GET" — that means the app is
# UP, not broken.
journalctl -u ovex -f                    # live logs (Ctrl-C to stop)
```

### 6. Install the nginx vhost
```bash
sudo cp /opt/ovex/deploy/nginx.conf /etc/nginx/sites-available/ovex
sudo ln -s /etc/nginx/sites-available/ovex /etc/nginx/sites-enabled/ovex
sudo nginx -t && sudo systemctl reload nginx
```
`http://ovexresearch.com` should now load — check DNS first with
`dig +short ovexresearch.com`.

### 7. SSL — the SAFE method (multi-site VPS)

`certonly` obtains the cert **without** rewriting any vhost. Do not use plain
`certbot --nginx` here — that's what once made a domain serve the used-cars site.

```bash
sudo certbot certonly --nginx -d ovexresearch.com -d www.ovexresearch.com
```

Then swap in the finished HTTPS vhost — no hand-editing needed:

```bash
sudo cp /opt/ovex/deploy/nginx-ssl.conf /etc/nginx/sites-available/ovex
sudo nginx -t && sudo systemctl reload nginx
```

For reference, that file contains:

```nginx
server {
    listen 80;
    server_name ovexresearch.com www.ovexresearch.com;
    return 301 https://$host$request_uri;
}
server {
    listen 443 ssl;
    server_name ovexresearch.com www.ovexresearch.com;

    ssl_certificate     /etc/letsencrypt/live/ovexresearch.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/ovexresearch.com/privkey.pem;

    client_max_body_size 20M;

    location /static/ { alias /opt/ovex/static/; expires 7d; access_log off; }
    location / {
        proxy_pass         http://127.0.0.1:8013;
        proxy_http_version 1.1;
        proxy_set_header   Host              $host;
        proxy_set_header   X-Real-IP         $remote_addr;
        proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }
}
```
```bash
sudo nginx -t && sudo systemctl reload nginx
sudo certbot renew --dry-run
```

### 8. Verify
- `https://ovexresearch.com` loads with a padlock.
- 21+ age gate appears, catalog shows **47 products**.
- Place a test order → owner email arrives (check spam / All Mail).
- Log into `/admin`, upload one COA → the COA button appears on that product
  only (products without a certificate show no COA affordance at all).
- **Re-check your other sites still load** — proves nothing was disturbed.

---

## B) Redeploy (site already live, you pushed new code)

From your laptop: `git push`. Then on the server:
```bash
cd /opt/ovex
sudo -u www-data git pull                 # .env / ovex.db / static/coa NOT touched
.venv/bin/pip install -r requirements.txt # only if deps changed
sudo chown -R www-data:www-data /opt/ovex
sudo systemctl restart ovex
systemctl status ovex --no-pager
```
Changed a business value (payment methods, phone, thresholds)? Edit the **server
`.env`** too — `git pull` never changes it — then restart.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| 502 Bad Gateway | app not running → `journalctl -u ovex -n 50 --no-pager`. Most common cause: a value in the server `.env` with an inline `# comment` — systemd does **not** strip those (only a `#` starting a line). Put comments on their own line. |
| Change didn't show up | server `.env` still has the old value; or hard-refresh (assets are `?v=`-busted) |
| Wrong site served on the domain | another vhost grabbed it — give this site its own `server_name` block and reload |
| Orders save but no email | `SMTP_PASSWORD` blank in server `.env`, or `OWNER_EMAIL == SMTP_USER` |
| COA upload fails / DB read-only | `sudo chown -R www-data:www-data /opt/ovex` |
| Port 8013 in use | `sudo ss -ltnp \| grep 8013`; new port in unit + nginx, or `sudo fuser -k 8013/tcp` if stale |
| Product images missing | they're committed under `static/images/vials/` — confirm `git pull` brought them |

## Back up (before big changes)
```bash
cp /opt/ovex/ovex.db ~/ovex-$(date +%F).db
cp /opt/ovex/.env ~/ovex.env.bak
tar czf ~/ovex-coa-$(date +%F).tgz -C /opt/ovex static/coa
```

---

## Shortcut

`deploy/deploy.sh` does steps 2, 4, 5 and 6 in one pass and refuses to run if the
port belongs to another site, `.env` is missing, or `ADMIN_PASSWORD` is still the
default. Steps 1, 3 and 7 stay manual.

```bash
sudo DOMAIN=ovexresearch.com bash /opt/ovex/deploy/deploy.sh
```
