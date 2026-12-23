# Deploy PlaylistDrop on AWS

This guide runs PlaylistDrop on one Ubuntu EC2 instance with Docker Compose.
The app uses SQLite and an in-process job runner, so keep it to one app
instance. Store `/data` on EBS so the database and downloaded MP3s survive
container rebuilds and EC2 restarts.

## 1. Create the AWS resources

In the AWS Console:

1. Launch an Ubuntu Server 24.04 LTS EC2 instance in the region you want.
   Choose an instance with at least 2 vCPUs and 2 GiB of memory as a starting
   point for the app's current low-concurrency settings.
2. Create and attach a separate encrypted EBS volume for PlaylistDrop data.
   Start with a size that fits your library; EBS volumes can be expanded later.
3. In the instance's security group, allow inbound TCP 80 and 443 from the
   internet. Allow TCP 22 only from your own IP address. Do not expose port
   8000 publicly.
4. Assign an Elastic IP if you want a stable address, then point your domain's
   DNS A record to it.

Connect to the instance over SSH. Find the new EBS device with `lsblk` and
`lsblk -f`. For a new, empty volume only, create a filesystem; this erases any
existing data on that device. Replace the example device with the one you
identified:

```bash
sudo mkfs.ext4 /dev/nvme1n1
sudo blkid /dev/nvme1n1
sudo mkdir -p /srv/playlistdrop
sudo mount /dev/disk/by-uuid/YOUR-FILESYSTEM-UUID /srv/playlistdrop
sudo chown 10001:10001 /srv/playlistdrop
```

Add this UUID-based entry to `/etc/fstab` so the volume mounts after reboots:

```text
UUID=YOUR-FILESYSTEM-UUID /srv/playlistdrop ext4 defaults,nofail 0 2
```

AWS device names can appear as NVMe names on Nitro instances; use the
filesystem UUID, not an assumed device path.

## 2. Install Docker and Caddy

On Ubuntu 24.04:

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git debian-keyring debian-archive-keyring apt-transport-https curl gnupg

curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update
sudo apt install -y caddy
sudo systemctl enable --now docker
sudo systemctl enable --now caddy
```

Clone or copy this repository onto the instance, then enter the project folder:

```bash
git clone YOUR-REPOSITORY-URL playlistdrop
cd playlistdrop
```

Create the app configuration and set a unique secret key, your hostname, and
the shared site password:

```bash
cp .env.example .env
nano .env
```

Set at least these values in `.env`:

```dotenv
DJANGO_SECRET_KEY=replace-with-a-long-random-secret
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=music.example.com
PLAYLISTDROP_USERNAME=your-user
PLAYLISTDROP_PASSWORD=replace-with-a-strong-password
PLAYLISTDROP_DATA_DIR=/data
MAX_ACTIVE_JOBS=1
TRACK_CONCURRENCY=2
DOWNLOAD_CONCURRENCY=3
CONVERSION_CONCURRENCY=1
JOB_RETENTION_SECONDS=180
KEEP_RECENT_JOBS=2
JOB_CLEANUP_INTERVAL_SECONDS=30
```

Restrict the file permissions because it contains credentials:

```bash
chmod 600 .env
```

The app runs in the container as UID 10001; the ownership command in step 1
lets it write the database and media to EBS.

## 3. Start PlaylistDrop

Use the AWS Compose override to bind the EBS mount to the app's `/data` path:

```bash
sudo docker compose -f docker-compose.yml -f deploy/docker-compose.aws.yml up -d --build
sudo docker compose -f docker-compose.yml -f deploy/docker-compose.aws.yml ps
curl http://127.0.0.1:8000/api/health/
```

Wait for the container to report healthy. The Compose configuration binds port
8000 to localhost only, so public traffic must go through Caddy.

## 4. Enable HTTPS with Caddy

Replace `music.example.com` with the DNS name that points to the EC2 instance:

```bash
sudo tee /etc/caddy/Caddyfile > /dev/null <<'EOF'
music.example.com {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8000
}
EOF

sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Caddy obtains and renews the HTTPS certificate automatically. Open
`https://music.example.com` to use the app.

## Updating and backups

To deploy a code update:

```bash
cd playlistdrop
git pull
sudo docker compose -f docker-compose.yml -f deploy/docker-compose.aws.yml up -d --build
```

This restarts the container, so wait until no download jobs are active.
Back up the EBS volume regularly with EBS snapshots. The database and media
files are both under `/srv/playlistdrop`; keep snapshots before changing or
replacing that volume.

To view logs:

```bash
sudo docker compose -f docker-compose.yml -f deploy/docker-compose.aws.yml logs -f playlistdrop
```

The app uses one machine and a single process by design. Adding EC2 instances
without first moving job state, SQLite, and media to services that all instances
can safely share can interrupt jobs or lose access to files.
