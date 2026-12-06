# Hosting on Azure

The game runs on one small Azure VM that hibernates when nobody is playing.
Players start at the loading page, which wakes the VM and sends them on when
the game answers.

- **Loading page:** https://msu-denver.github.io/rokos-tasks/ (GitHub Pages, `gh-pages` branch)
- **Game:** https://rokos-tasks.northcentralus.cloudapp.azure.com

## How it fits together

| Piece | What it does |
| :--- | :--- |
| `wake-page/` → GitHub Pages | Calls the wake Function every 2 s and shows a loading bar. Redirects to the game once it answers. |
| `wake_function/` → Azure Function (Flex Consumption) | `POST /api/wake`: reports the VM's power state and whether the game answers, and starts the VM if it's asleep. Its identity can only read and start this one VM. |
| VM `rokos-vm` (`Standard_B2als_v2`, Ubuntu 24.04) | Runs `docker-compose.yml` plus `compose.prod.yml`. Caddy is the only public service (80/443, automatic HTTPS). Hibernation is on. |
| `vm/idle_check.py` (systemd timer, every 5 min) | After `IDLE_MINUTES` (60) with no visitors, hibernates the VM using the VM's own identity, which may only hibernate itself. A visitor is a request to the game's host name that carries a cookie, so bots don't keep it awake. |

Waking from hibernation restores memory, so the containers are already
running: no boot, no Compose start, no migrations. Measured 2026-12-06:
the VM runs 17 s after the wake call, and the game answers at **40 s**
(a cold boot takes 2–4 minutes).

Going to sleep is slower: Azure took about **12 minutes** to write the
VM's memory to disk. A visitor who arrives during that window waits for it
to finish, then for the 40 s wake; the loading page waits up to 15 minutes
before offering a retry.

## Security

- Inbound: ports 80 and 443 only. No SSH; manage the VM with `az vm run-command`.
- Postgres and the web app publish no ports. The runner stays on its internal network.
- Secrets (`SECRET_KEY`, the database password) are generated on the VM by
  `vm/bootstrap.sh` into `/etc/rokos/prod.env` (root-only). They never leave the VM.
- No Azure OpenAI key exists. In live mode the refill job signs in with the
  VM's managed identity (`AZURE_OPENAI_AUTH=managed-identity`), whose role
  allows chat completions on this one account and nothing else.
- Player programs (the runner) can't reach the internet or Azure's
  instance metadata service, so they can't borrow the VM's identity.
- **Known limit:** the other containers (web, db, caddy, refill) share
  the default Docker network and can all reach the metadata service, so
  each could get the VM's OpenAI and hibernate tokens. The spend caps are
  enforced by the refill job's ledger, not by Azure, so a break-in to the
  web app could call the model outside the caps, up to the
  subscription's $100 limit. `stop-live.sh` turns live mode off and
  removes that access (Azure can take a few minutes to stop honoring
  tokens it already issued).
- `scripts/create_admin.py` never promotes an existing player account.
- Admin passwords are hashed on your Mac; only the hash reaches the VM
  (see "Create or reset the admin" below).

## Spending

The VM is on the Azure for Students subscription, and Azure **disables the
whole subscription at $100** (hosting and LLM combined).

| Cost | About |
| :--- | :--- |
| VM while awake | $0.038 an hour |
| Always (static IP, disk, Function storage) | $7 a month |
| Worst case, if it never slept | $35 a month |

LLM caps on the VM (`/etc/rokos/prod.env`): **$3 a day, $50 total**. The
admin page (`/admin/budget`) can change them up to the **$60 ceiling**,
which leaves room for the worst-case hosting bill. Only `LLM_BUDGET_CEILING_USD`
in the VM's settings file can raise the ceiling.

## Commands

All run from your Mac with the Azure CLI signed in.

| Command | Use |
| :--- | :--- |
| `deploy/azure/provision.sh` | Create everything (safe to rerun) |
| `deploy/azure/update.sh` | Deploy the latest commit of `dev` (`BRANCH=main deploy/azure/update.sh` after the release). Refuses if your local wake Function differs from what's pushed |
| `deploy/azure/publish-pages.sh` | Republish the loading page. Refuses if your local page or CSS differs from what's pushed |
| `deploy/azure/go-live.sh` | **Human only.** Turn on live LLM generation |
| `deploy/azure/stop-live.sh` | Kill switch: turn live mode off and remove OpenAI access |

Create or reset the admin (username `admin`). Run from the repo root with
the project's virtual environment; the password is printed once, here
only, and never stored in the repo:

```bash
PW="$(python -c 'import secrets; print(secrets.token_urlsafe(18))')"
HASH="$(printf '%s' "$PW" | python -c 'import sys; from werkzeug.security import generate_password_hash as g; print(g(sys.stdin.read()))')"
az vm start -g rokos-hosting-rg -n rokos-vm
az vm run-command invoke -g rokos-hosting-rg -n rokos-vm --command-id RunShellScript --query 'value[0].message' -o tsv --scripts "cd /opt/rokos && printf '%s\n' '$HASH' | deploy/azure/vm/compose.sh exec -T web python scripts/create_admin.py admin"
echo "admin password: $PW"
```

It prints `Administrator saved.` A username that belongs to a player is
refused.

Read the refill job's log:

```bash
az vm run-command invoke -g rokos-hosting-rg -n rokos-vm --command-id RunShellScript --scripts '/opt/rokos/deploy/azure/vm/compose.sh logs --tail 50 refill'
```

Wake or hibernate by hand:

```bash
az vm start -g rokos-hosting-rg -n rokos-vm
```

```bash
az vm deallocate -g rokos-hosting-rg -n rokos-vm --hibernate true
```
