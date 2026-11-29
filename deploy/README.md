# SwaddleShift Server Setup (Debian 12)

Step-by-step guide to run SwaddleShift on a small Debian 12 server as a normal user (`USERNAME`).

## 1. Install `git` and `uv`

```bash
sudo apt update && sudo apt install -y git
```

Install `uv` following the official instructions:
https://docs.astral.sh/uv/getting-started/installation/

## 2. Add a 1 GB swap file

```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

## 3. Clone the repository with a read-only GitHub deploy key

1. Generate an SSH key on the server:
   ```bash
   ssh-keygen -t ed25519 -C "swaddleshift-deploy"
   cat ~/.ssh/id_ed25519.pub
   ```
2. In your GitHub repository: **Settings → Deploy keys → Add deploy key**, paste the public key, and leave **Allow write access** unchecked (read-only).
3. Clone the repo:
   ```bash
   cd /home/USERNAME
   git clone git@github.com:OWNER/swaddleshift.git
   cd swaddleshift
   ```

## 4. Install dependencies and configure `.env`

```bash
uv sync
mkdir -p /home/USERNAME/data
```

Create `/home/USERNAME/swaddleshift/.env`:

```dotenv
GEMINI_API_KEY=your-api-key-here
SWADDLE_DB=/home/USERNAME/data/swaddleshift.db
BACKUP_BUCKET=your-gcs-bucket-name
```

Lock down permissions on `.env`:

```bash
chmod 600 /home/USERNAME/swaddleshift/.env
```

## 5. Install and enable the systemd service

Replace `USERNAME` in `deploy/swaddleshift.service` with your Linux username, then install and start it:

```bash
sed "s/USERNAME/$USER/g" deploy/swaddleshift.service | sudo tee /etc/systemd/system/swaddleshift.service > /dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now swaddleshift
sudo systemctl status swaddleshift
```

## 6. Add a daily 3:30 AM backup cron job

Ensure `gcloud` is authenticated on the server (`gcloud auth login`), then edit your crontab (`crontab -e`) and add:

```cron
30 3 * * * cd /home/USERNAME/swaddleshift && set -a && . ./.env && set +a && /home/USERNAME/.local/bin/uv run python deploy/backup.py >> /home/USERNAME/backup.log 2>&1
```

## 7. Updating the app

```bash
cd /home/USERNAME/swaddleshift
git pull && uv sync && sudo systemctl restart swaddleshift
```

