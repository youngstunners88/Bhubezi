# Moving Bhubezi from Vercel to Dokploy

How to run Bhubezi on one server with [Dokploy](https://docs.dokploy.com/docs/core), and
how to move production there. **Vercel stays production until step 5.** The move itself is
an open owner decision (`hosting` in `decisions.md`).

The stack is `ops/dokploy/docker-compose.yml`: nginx with the built app, the API and
MongoDB. Photos and voice notes go to a private Cloudflare R2 bucket.

## Before you start

- **A domain.** Everyone who installed the app from `bhubezi-chi.vercel.app` has to install
  it again from the new address, so choose the address once.
- **A server** in Johannesburg: Ubuntu 24.04, 2 vCPU, 4 GB RAM, at least 30 GB disk, and a
  CPU with AVX (MongoDB 5 and later need it: `grep -c avx /proc/cpuinfo` must not print 0).
- **Two private R2 buckets:** one for media, one for database backups, each with its own key.
- **The MongoDB version Atlas runs.** If it is newer than 7, set `MONGO_IMAGE` to match
  (for example `mongo:8.0`) before the first start.

## 1. Secure the server

1. In the **provider's firewall**, allow only 80, 443 and SSH. Docker's published ports
   bypass `ufw`, so a firewall on the server itself is not enough.
2. Sign in over SSH with keys only, and turn on automatic security updates.
3. Install Dokploy (0.29.13 or later: earlier versions have known remote-code flaws). Keep
   its panel, port 3000, closed to the internet: reach it through
   `ssh -L 3000:127.0.0.1:3000 <server>` or a VPN. Turn on two-factor sign-in.

## 2. Create the app in Dokploy

1. New project, then **Compose**, type Docker Compose. Repository: this one. Branch: `main`.
   Compose Path: `ops/dokploy/docker-compose.yml`.
2. **Environment:**

   | Variable | Value |
   |---|---|
   | `MONGO_PASSWORD` | `openssl rand -hex 32`. Hex only: it goes into a URL. It is fixed at the first start |
   | `JWT_SECRET` | `openssl rand -hex 48`. A new one signs everybody out once; Vercel can't show the old one |
   | `ADMIN_PHONES`, `SENTRY_DSN` | As on Vercel |
   | `E2E_SECRET` | A new value, so the journeys' accounts are erased |
   | `S3_ENDPOINT` | `https://<account id>.r2.cloudflarestorage.com` |
   | `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | The media bucket and its key |

3. **Domains:** a staging name such as `staging.<domain>`, service `bhubezi-web`, port
   `8080`, HTTPS with Let's Encrypt. Then deploy.

If you put Cloudflare's proxy (the orange cloud) in front, let only Cloudflare's addresses
reach ports 80 and 443, and set `CLIENT_IP_HEADER=CF-Connecting-IP`. Without that, everyone
shares one rate limit. With DNS only (the grey cloud), leave it empty.

## 3. Test it, with no real data

```bash
python3 ops/scripts/stack_check.py https://staging.<domain>
```

```bash
cd frontend && BHUBEZI_URL=https://staging.<domain> npm run e2e -- --trace off
```

## 4. Prove the backups

In the Compose app's **Backups** tab, schedule a daily MongoDB backup of `bhubezi` (service
`bhubezi-mongo`, user `bhubezi`) to the backup bucket. Run one by hand, restore it, and
check that the app still works. Do not go on until a restore has worked.

## 5. Move production (needs the owner's go-ahead on the day)

Plan about an hour when few people are riding.

1. **Stop writes:** pause the Vercel project. Anything written there after the copy is lost.
2. **Stop the new API**, then copy the database. On the server, with `ATLAS_URI` exported
   in your shell and `<mongo>` the MongoDB container's name from `docker ps`:

   ```bash
   docker run --rm -e ATLAS_URI mongo:7 sh -c 'mongodump --uri "$ATLAS_URI" --db bhubezi --archive --gzip' > bhubezi.gz
   ```

   ```bash
   docker exec -i <mongo> sh -c 'mongorestore -u bhubezi -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --archive --gzip --drop' < bhubezi.gz
   ```

3. **Start the API and copy the media**, with `BLOB_READ_WRITE_TOKEN` exported. The first
   command only counts; every copy is read back and compared. Vercel Blob is only read.

   ```bash
   docker exec -e BLOB_READ_WRITE_TOKEN <api> python -m bhubezi_api.blob_to_s3
   ```

   ```bash
   docker exec -e BLOB_READ_WRITE_TOKEN <api> python -m bhubezi_api.blob_to_s3 --copy
   ```

4. Add the real domain in Dokploy, point its DNS at the server, and run step 3's checks on it.
5. Delete `bhubezi.gz`: it holds personal data.

**Going back:** unpause Vercel and point the DNS back. Anything written on the new server
since the move is then missing on Vercel, so decide quickly.

## 6. Afterwards

- **Privacy notice:** `PrivacyNotice.tsx` names Vercel and MongoDB Atlas as hosts. It has to
  name the server's provider and Cloudflare on the day of the move. The owner approves the wording.
- **Ops scripts:** `ship.py`, `prod_check.py` and `bhubezi_ops.py` read deployments from
  Vercel's API and check the `vercel.app` address. Point them at the new domain. Until then use
  `prod_check.py --url https://<domain> --no-sentry`.
- **CLAUDE.md and `ops/CONTEXT.md`:** the shipping rule and environments describe Vercel.
- **After two quiet weeks**, and only with the owner's yes: redirect the `vercel.app` address to
  the domain, then delete the Atlas and Blob copies. They hold personal data too.

## Growing

1. A bigger server. MongoDB and the API share it, so watch memory first.
2. Cache the shared part of `/api/snapshot`. Each open app asks every 5 s, and each request
   makes about 12 database queries, even when the answer is a 304.
3. Move MongoDB to its own server or a nearby managed one, then run several API servers. Rate
   limits and locks already live in MongoDB, so the API can be copied freely.

One server is one point of failure: if it is down, Bhubezi is down until it is restored.
