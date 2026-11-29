# Run our own routing server

This sets up our own walking and driving route finder (OSRM, with a Sri Lanka map) on your computer.

**It is optional.** Without it the app uses a public routing server, which routes cars only, so walking routes follow roads meant for cars. Only the computer that **runs the backend** needs this; phones using that backend need nothing.

Tested on a Mac (Apple silicon). Windows and Linux have not been tested yet.

## What you need

- **Docker Desktop**, installed and open
- **Git** and **curl**
- About **2 GB** of free disk space
- **Windows only:** WSL with Ubuntu. In Docker Desktop, turn on **Settings → Resources → WSL integration** for Ubuntu.

## 1. Get the code

```sh
git fetch origin
git switch feature/journeys-hotspots
git pull
```

Once that branch is merged, use `main` instead.

## 2. Build the map data (once)

Run this in a Mac or Linux terminal, or in the **Ubuntu (WSL)** terminal on Windows, starting from the repository folder:

```sh
cd project/infra/osrm
./prepare.sh
```

It downloads the Sri Lanka map (about 145 MB) and Docker's routing software, then builds the driving and walking data. Wait for `Done.`

On Windows, your `C:` drive is under `/mnt/c/` in Ubuntu.

## 3. Start the routing servers

In the same folder:

```sh
docker compose up -d
docker compose ps
```

Both `osrm-car` and `osrm-foot` should show **Up**.

| Server | Finds | Address |
|---|---|---|
| `osrm-car` | Driving routes | `http://localhost:5100` |
| `osrm-foot` | Walking routes | `http://localhost:5101` |

Only your own computer can reach these addresses.

## 4. Test them

```sh
curl "http://localhost:5100/route/v1/driving/79.8613,6.9022;79.8545,6.8915?overview=false"
curl "http://localhost:5101/route/v1/foot/79.8613,6.9022;79.8545,6.8915?overview=false"
```

Both replies should contain `"code":"Ok"`.

## 5. Point the backend to them

Add this single line to `project/.env` (if there is no `.env`, copy `.env.example` first):

```
OSRM_REGIONS={"lk": {"drive": "http://localhost:5100", "walk": "http://localhost:5101"}}
```

Never commit your `.env`.

## 6. Restart the backend

Stop it with Ctrl+C, then start it again from the `project` folder.

Mac or Linux:

```sh
.venv/bin/python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

First time running the backend? Set it up as described in the [backend README](../README.md#run-locally).

## 7. Confirm the app uses it

1. Reload the app, choose two places, select **Walk** and press **Compare routes**.
2. From `project/infra/osrm`, run:

   ```sh
   docker compose logs --since 5m osrm-foot
   ```

3. You should see lines containing `SafeStep` and `/route/v1/foot/`. Lines containing only `curl` come from your test in step 4.

## Everyday use

All from `project/infra/osrm`:

| To | Run |
|---|---|
| Start | `docker compose up -d` |
| Check | `docker compose ps` |
| Stop | `docker compose down` |
| Update the map | `docker compose down`, then `./prepare.sh`, then `docker compose up -d` |

Open Docker Desktop before using the app. If you did not stop the servers, they start with it.

## If something goes wrong

| Problem | Fix |
|---|---|
| `Cannot connect to the Docker daemon` | Open Docker Desktop and wait until it is running |
| `$'\r': command not found` or `Illegal option` | In `project/infra/osrm`: `sed -i 's/\r$//' prepare.sh`, then run it again |
| `RWLayer ... is unexpectedly nil` | `docker compose up -d --force-recreate` |
| Port 5100, 5101 or 8000 already in use | Stop the other program or container using it (`docker ps` lists containers) |
| Backend logs `regional router unavailable, using the shared one` | The servers are off or not answering; run step 3. The app keeps working on the public server |
| `prepare.sh` stops partway | Check your internet connection and disk space, then run it again |

## How it works

- [`prepare.sh`](../infra/osrm/prepare.sh) downloads the map and builds one data set per travel mode. The walking set also includes trunk roads, which many Colombo main streets are tagged as; the standard walking profile leaves them out.
- [`docker-compose.yml`](../infra/osrm/docker-compose.yml) runs the two servers.
- The backend picks the server from the `OSRM_REGIONS` setting and the country's routing region. If it cannot answer, the public server is used.
- Neither server knows about traffic, so driving times are optimistic in busy streets.

The built map data stays on your computer: Git ignores it.
