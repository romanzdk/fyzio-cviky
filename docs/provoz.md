# Provoz fyzio-cviky (ruční příručka)

> Konkrétní hodnoty (admin účet, kontakt, ID tunelu) jsou tu nahrazené značkami `<…>`. Skutečné hodnoty má vlastník v soukromé poznámce.

Tahle příručka má stačit k tomu, aby šlo appku opravit, nasadit, obnovit nebo smazat **bez AI**: jen s terminálem, SSH a prohlížečem. Všechny příkazy jsou kompletní a dají se zkopírovat.

Obsah:

1. [Co kde běží](#1-co-kde-běží)
2. [Přístupy](#2-přístupy)
3. [Nejčastější úkoly](#3-nejčastější-úkoly)
4. [Nasazení](#4-nasazení)
5. [Nastavení (.env) a klíče](#5-nastavení-env-a-klíče)
6. [Databáze: záloha a obnova](#6-databáze-záloha-a-obnova)
7. [Když něco nefunguje](#7-když-něco-nefunguje)
8. [Postavení od nuly na jiném stroji](#8-postavení-od-nuly-na-jiném-stroji)
9. [Smazání celé appky](#9-smazání-celé-appky)
10. [Jak appka funguje uvnitř](#10-jak-appka-funguje-uvnitř)
11. [Lokální vývoj](#11-lokální-vývoj)

---

## 1. Co kde běží

```
iPhone (appka na ploše)
   │  HTTPS
   ▼
Cloudflare (cviky.romanzdk.com, CNAME → tunel, Proxied; HTTPS dělá Cloudflare)
   │  Cloudflare Tunnel "aplikace-cviky" (odchozí spojení z domu, žádný otevřený port)
   ▼
domácí VM "aplikace" (Proxmox doma v ČR), složka ~/apps/cviky (docker compose, projekt "cviky"):
   ├─ tunnel     cloudflared, posílá cviky.romanzdk.com na http://web:8000
   ├─ web        Django + gunicorn, port 8000
   ├─ scheduler  každých 60 s spustí `python manage.py send_reminders`
   └─ db         Postgres 17, data ve volume cviky_pgdata
         │
         ├─ OpenRouter (LLM: diktát → karta cviku)
         └─ Apple Push (upozornění na iPhone)
```

| Věc | Kde |
|---|---|
| Kód | GitHub `romanzdk/fyzio-cviky` (veřejné), větev `main` |
| Image | `ghcr.io/romanzdk/fyzio-cviky:<commit>` a `:latest` (veřejný balíček na GitHubu) |
| Server | domácí VM `aplikace` (ssh alias `aplikace`), sdílí ho s dalšími appkami (repo `homeserver`) |
| Složka appky | `~/apps/cviky` (klon repa), compose v `~/apps/cviky/deploy` |
| Tajné hodnoty | jen na VM v `~/apps/cviky/deploy/.env` (práva 600), **nejsou v GitHubu** |
| Aktualizace | systemd user timer `cviky-update.timer` (každých 5 min `git pull` + `docker compose pull` + `up -d`), soubory v `deploy/systemd/` |
| HTTPS | Cloudflare (proxy + tunel), na VM žádný Caddy |
| Tunel | Cloudflare → Networking → Tunnels → `aplikace-cviky`; route `cviky.romanzdk.com` → `http://web:8000` |
| DNS | Cloudflare, doména `romanzdk.com`, záznam `cviky` (CNAME na `<id tunelu>.cfargotunnel.com`, Proxied) |
| Administrace | https://cviky.romanzdk.com/sprava/ |
| Kontrola, že běží | https://cviky.romanzdk.com/healthz → `ok` |
| CI | GitHub Actions, `.github/workflows/ci.yml` (testy + image do GHCR; na VM nic neposílá) |
| Úkoly | GitHub issues v repu, projekt „Úkoly“ |

Hlídání: appku nic průběžně nehlídá. Stav tunelu ukazuje Cloudflare (Tunnels → `aplikace-cviky` → Healthy).

---

## 2. Přístupy

| Kam | Jak |
|---|---|
| VM | `ssh aplikace` (přes Tailscale). Uživatel je ve skupině `docker`. |
| GitHub | `gh` v terminálu, nebo web. |
| Cloudflare | https://dash.cloudflare.com → `romanzdk.com` → DNS → Records; tunel: Networking → Tunnels |
| OpenRouter | https://openrouter.ai → Settings → Keys |

---

## 3. Nejčastější úkoly

Skoro všechno se dělá na VM ve složce appky:

```bash
ssh aplikace
cd ~/apps/cviky/deploy
```

### Stav a logy

```bash
docker compose ps                         # běží db, web, scheduler?
docker compose logs --tail 100 web        # chyby webu
docker compose logs -f scheduler          # připomínky; každou minutu "Odesláno: N"
curl -s https://cviky.romanzdk.com/healthz   # má vrátit: ok
free -m; df -h /                          # paměť a disk VM
```

### Restart

```bash
docker compose restart web scheduler      # jen appka
docker compose up -d                      # spustí, co neběží (po rebootu se spustí samo: restart: unless-stopped)
```

### Pozvat nového uživatele

1. Přihlas se na https://cviky.romanzdk.com/sprava/ (účet s právem správce).
2. V sekci „Cviky“ → „Invites“ → „Přidat“ → „Uložit“ (názvy tabulek jsou v administraci anglicky).
3. Ve sloupci „Registrační odkaz“ zkopíruj odkaz a pošli ho. Jeden odkaz = jedna registrace.

Bez administrace, přímo na VM:

```bash
docker compose exec -T web python manage.py shell -c "from cviky.models import Invite; print('https://cviky.romanzdk.com/registrace/%s/' % Invite.objects.create().token)"
```

### Udělat z uživatele správce

```bash
docker compose exec -T web python manage.py shell -c "from cviky.models import User; User.objects.filter(username='JMENO').update(is_staff=True, is_superuser=True)"
```

Nový správce úplně od nuly (zeptá se na jméno a heslo):

```bash
docker compose exec web python manage.py createsuperuser
```

### Zapomenuté heslo

```bash
docker compose exec web python manage.py changepassword JMENO
```

### Smazat uživatele (i se všemi jeho cviky, sériemi a odběry)

V administraci: „Users“ → uživatel → „Odstranit“. Nebo:

```bash
docker compose exec -T web python manage.py shell -c "from cviky.models import User; print(User.objects.filter(username='JMENO').delete())"
```

### Ručně poslat připomínky hned

```bash
docker compose exec scheduler python manage.py send_reminders
```

Pošle jen série, které jsou právě „na řadě“ (viz kap. 10). Každá série nejvýš jednou za den.

---

## 4. Nasazení

### Normálně (automaticky)

1. Push do `main` spustí `.github/workflows/ci.yml`: ruff, kontrola migrací, pytest proti Postgresu, pak postaví image a nahraje ho do GHCR jako `:<commit>` a `:latest`.
2. Na VM běží `cviky-update.timer` (2 min po startu, pak každých 5 min). Spustí `cviky-update.service`: `git pull --ff-only` v `~/apps/cviky`, `docker compose pull`, `docker compose up -d --remove-orphans` a `docker image prune -f`.

Nová verze tedy naběhne pár minut po dokončení CI. Migrace databáze se spustí samy při startu kontejneru `web`.

Stav:

```bash
gh run list -R romanzdk/fyzio-cviky                       # CI
ssh aplikace 'systemctl --user list-timers cviky-update.timer; journalctl --user -u cviky-update -n 30'
```

Hned teď (bez čekání na timer): `ssh aplikace systemctl --user start cviky-update.service`.

Instalace timeru (na nové VM, jednou):

```bash
mkdir -p ~/.config/systemd/user
ln -sf ~/apps/cviky/deploy/systemd/cviky-update.service ~/apps/cviky/deploy/systemd/cviky-update.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now cviky-update.timer
loginctl enable-linger "$USER"        # aby user služby běžely i bez přihlášení
```

### Ručně, když nejde GHCR (postavit image přímo na VM)

```bash
ssh aplikace
systemctl --user stop cviky-update.timer   # jinak příští pull přepíše image z GHCR
cd ~/apps/cviky && git pull
docker build -t ghcr.io/romanzdk/fyzio-cviky:latest .
cd deploy && docker compose up -d
```

Až GHCR zase jde: `systemctl --user start cviky-update.timer`.

### Návrat na starší verzi

Každý image má tag podle commitu. Pozor: když novější verze přidala migraci databáze, starší kód s ní nemusí fungovat. Pak nejdřív obnov zálohu (kap. 6).

```bash
ssh aplikace
systemctl --user stop cviky-update.timer
cd ~/apps/cviky/deploy
CVIKY_IMAGE=ghcr.io/romanzdk/fyzio-cviky:<celý-sha-commitu> docker compose up -d
```

Trvalý návrat = `git revert` v repu, push, a zase `systemctl --user start cviky-update.timer`.

---

## 5. Nastavení (.env) a klíče

Soubor `~/apps/cviky/deploy/.env` (práva 600). Čte ho `db`, `web` i `scheduler`. `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS` a `DJANGO_CSRF_TRUSTED_ORIGINS` jsou přímo v `deploy/docker-compose.yml`.

| Proměnná | K čemu | Jak získat nový |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_DB` | jméno uživatele a databáze (`cviky`) | — |
| `POSTGRES_PASSWORD` | heslo databáze | `openssl rand -hex 32`. Pozor: Postgres si heslo pamatuje z prvního startu, změna v `.env` nestačí, viz níže. |
| `DATABASE_URL` | `postgres://cviky:<heslo>@db:5432/cviky` | složit z hodnot výše |
| `DJANGO_SECRET_KEY` | podpis přihlášení | `openssl rand -hex 32`. Změna odhlásí všechny. |
| `OPENROUTER_API_KEY` | LLM | openrouter.ai → Settings → Keys → Create. |
| `OPENROUTER_MODEL` | model, teď `deepseek/deepseek-v4.1-flash` | libovolný model z openrouter.ai/models, který umí „structured outputs“ |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | podpis push upozornění | viz níže. Změna = všichni musí znovu zapnout upozornění. |
| `CLOUDFLARE_TUNNEL_TOKEN` | připojení tunelu `aplikace-cviky` | Cloudflare → Networking → Tunnels → `aplikace-cviky` → token v instalačním příkazu; nový přes „Refresh token“ |
| `VAPID_SUBJECT` | kontakt pro Apple, `mailto:<kontakt>` | skutečná adresa, jinak Apple upozornění odmítá a appka při startu spadne |

Úprava:

```bash
ssh aplikace
cd ~/apps/cviky/deploy
nano .env                                  # nebo vi
docker compose up -d                       # přenačte .env (kontejnery se vymění)
```

### Nové VAPID klíče

Na Macu v repu:

```bash
cd ~/Repos/fyzio-cviky
uv run python -c "
from py_vapid import Vapid01, b64urlencode
from cryptography.hazmat.primitives import serialization as s
v=Vapid01(); v.generate_keys()
print('VAPID_PUBLIC_KEY='+b64urlencode(v.public_key.public_bytes(s.Encoding.X962, s.PublicFormat.UncompressedPoint)))
print('VAPID_PRIVATE_KEY='+b64urlencode(v.private_key.private_numbers().private_value.to_bytes(32,'big')))"
```

Oba řádky přepiš v `.env` a dej `docker compose up -d`. Staré odběry pak nefungují. Smaž je, aby se zbytečně neposílaly:

```bash
docker compose exec -T web python manage.py shell -c "from cviky.models import PushSubscription; print(PushSubscription.objects.all().delete())"
```

Potom každý na iPhonu otevře appku z plochy → Profil → Připomínky → „Zapnout připomínky“.

### Změna hesla databáze

```bash
cd ~/apps/cviky/deploy
docker compose exec db psql -U cviky -d cviky -c "ALTER USER cviky PASSWORD 'NOVE_HESLO';"
nano .env        # přepiš POSTGRES_PASSWORD i heslo v DATABASE_URL
docker compose up -d
```

---

## 6. Databáze: záloha a obnova

**Automatická záloha zatím není nastavená.** Data jsou jen ve volume `cviky_pgdata` na VM `aplikace`. Když VM zmizí, zmizí i data.

### Ruční záloha

```bash
ssh aplikace
cd ~/apps/cviky/deploy
docker compose exec -T db pg_dump -U cviky cviky | gzip > ~/cviky-$(date +%F).sql.gz
# stáhnout na Mac:
exit
scp aplikace:~/cviky-*.sql.gz ~/Downloads/
```

### Obnova ze zálohy

Přepíše současná data.

```bash
scp ~/Downloads/cviky-2026-11-27.sql.gz aplikace:~/
ssh aplikace
cd ~/apps/cviky/deploy
docker compose stop web scheduler
docker compose exec -T db psql -U cviky -d postgres -c "DROP DATABASE cviky;" -c "CREATE DATABASE cviky OWNER cviky;"
gunzip -c ~/cviky-2026-11-27.sql.gz | docker compose exec -T db psql -U cviky -d cviky -q
docker compose start web scheduler
```

### Přímý přístup do databáze

```bash
docker compose exec db psql -U cviky cviky
# užitečné: \dt (tabulky), SELECT username FROM cviky_user;, \q (konec)
```

Tabulky: `cviky_user`, `cviky_invite`, `cviky_exercise`, `cviky_series`, `cviky_seriesexercise`, `cviky_completion`, `cviky_pushsubscription`, `cviky_remindersent`.

---

## 7. Když něco nefunguje

Vždycky začni tímhle:

```bash
ssh aplikace 'cd ~/apps/cviky/deploy && docker compose ps && docker compose logs --tail 50 web tunnel'
curl -sI https://cviky.romanzdk.com/healthz
```

| Příznak | Pravděpodobná příčina | Co udělat |
|---|---|---|
| Cloudflare stránka **Error 1033** | tunel neběží: VM nebo kontejner `tunnel` je dole, nebo je špatný token | `docker compose ps`, `docker compose logs tunnel`, `docker compose up -d`. V Cloudflare má být tunel Healthy. Když je VM vypnutá, zapni ji v Proxmoxu. |
| Stránka vrací **502** | tunel běží, ale `web` ne | `docker compose logs web` a `docker compose up -d` |
| `web` hned spadne, v logu `RuntimeError: ... must be set` | chybí `DJANGO_SECRET_KEY` nebo `VAPID_SUBJECT` v `.env` | doplň `.env` (kap. 5), `docker compose up -d` |
| `web` spadne na databázi | `db` neběží nebo nesedí heslo | `docker compose logs db`; heslo v `DATABASE_URL` = `POSTGRES_PASSWORD` |
| Nová verze nenaběhla | timer neběží nebo `git pull` selhal (lokální změny v klonu) | `journalctl --user -u cviky-update -n 50`; `git -C ~/apps/cviky status` |
| Diktát vytvoří **prázdnou kartu** s poznámkou „Automatické zpracování se nepovedlo“ | LLM selhalo (klíč, kredit, model, výpadek) | `docker compose logs web \| grep -i openrouter`; kredit na openrouter.ai; zkus klíč: `curl -s -H "Authorization: Bearer KLIC" https://openrouter.ai/api/v1/key`. Karta jde mezitím vyplnit ručně. |
| **Upozornění nechodí** | appka není přidaná na plochu, upozornění nejsou zapnutá, série nemá dny/čas, nebo Apple odmítá | 1) na iPhonu otevřít appku **z plochy** → Profil → Připomínky → Zapnout. 2) v administraci „Push subscriptions“ musí být řádek pro uživatele. 3) série musí mít vybraný den a čas. 4) `docker compose logs scheduler` hledej `Push failed`. 403 = špatné VAPID klíče nebo `VAPID_SUBJECT`. |
| Upozornění přišlo dvakrát / nepřišlo dnes | — | každá série max. 1× denně (tabulka `cviky_remindersent`). Pro test smaž dnešní řádek: `docker compose exec -T web python manage.py shell -c "from cviky.models import ReminderSent; ReminderSent.objects.all().delete()"` |
| Plánovač v logu `send_reminders failed` | chyba v kódu nebo DB | vypíše se traceback nad tím řádkem; smyčka běží dál a zkusí to za minutu |
| Dochází paměť (VM sdílí paměť s dalšími appkami) | moc procesů | `free -m`, `docker stats --no-stream`. Limity jsou v `deploy/docker-compose.yml` (`mem_limit`). Méně workerů: do `.env` přidat `WEB_CONCURRENCY=1`. |
| Plný disk | logy/image | `docker system df`; `docker image prune -f` |
| Přihlášení v appce na ploše pořád padá | smazané cookies na iPhonu | přihlásit znovu; přihlášení vydrží rok |

---

## 8. Postavení od nuly na jiném stroji

Předpoklad: Linux s Dockerem, uživatel ve skupině `docker`, odchozí internet (příchozí porty nejsou potřeba).

1. **Kód**: `git clone https://github.com/romanzdk/fyzio-cviky.git ~/apps/cviky`
2. **`.env`**: vytvoř `~/apps/cviky/deploy/.env` a dej `chmod 600`. Vzor:
   ```
   POSTGRES_USER=cviky
   POSTGRES_PASSWORD=<openssl rand -hex 32>
   POSTGRES_DB=cviky
   DATABASE_URL=postgres://cviky:<stejné heslo>@db:5432/cviky
   DJANGO_SECRET_KEY=<openssl rand -hex 32>
   OPENROUTER_API_KEY=sk-or-v1-...
   OPENROUTER_MODEL=deepseek/deepseek-v4.1-flash
   VAPID_PUBLIC_KEY=<kap. 5>
   VAPID_PRIVATE_KEY=<kap. 5>
   VAPID_SUBJECT=mailto:<kontakt>
   CLOUDFLARE_TUNNEL_TOKEN=<kap. 5>
   ```
   Tunel může zůstat stejný, stačí stejný token. Na starém stroji appku vypni (`docker compose down`), jinak Cloudflare posílá provoz na oba.
3. **Spustit**: `cd ~/apps/cviky/deploy && docker compose up -d`
4. **Data**: obnov zálohu (kap. 6).
5. **Timer**: kap. 4, „Instalace timeru“.
6. **Ověřit**: `curl https://cviky.romanzdk.com/healthz` → `ok`; přihlásit se. Upozornění fungují dál, jen když se přenesly stejné VAPID klíče.

Nový tunel (jen když starý nejde použít): Cloudflare → Networking → Tunnels → Create (cloudflared) → token do `.env` → route `cviky.romanzdk.com` → `http://web:8000`. Když už existuje DNS záznam `cviky`, nejdřív ho smaž, jinak ho Cloudflare nevytvoří.

---

## 9. Smazání celé appky

Nevratné. Nejdřív záloha (kap. 6), pokud data chceš.

1. **Kontejnery a data**:
   ```bash
   ssh aplikace
   systemctl --user disable --now cviky-update.timer
   rm ~/.config/systemd/user/cviky-update.*
   cd ~/apps/cviky/deploy && docker compose down -v      # -v smaže i databázi (volume cviky_pgdata)
   rm -rf ~/apps/cviky
   ```
2. **Cloudflare**: smaž tunel `aplikace-cviky` (Networking → Tunnels) a DNS záznam `cviky`.
3. **GitHub**: balíček GHCR smaž na github.com → profil → Packages → `fyzio-cviky` → Package settings → Delete. Repo archivuj nebo smaž (`gh repo archive romanzdk/fyzio-cviky`).
4. **OpenRouter**: pokud appka měla vlastní klíč, smaž ho na openrouter.ai → Settings → Keys.
5. **Přehledy**: smaž záznam „Fyzio cviky“ v `~/Repos/prehled-projektu/projects.yaml` (commit, `./deploy.sh`) a zmínku v README repa `homeserver`.

---

## 10. Jak appka funguje uvnitř

### Soubory

| Soubor | Co dělá |
|---|---|
| `config/settings.py` | nastavení z proměnných prostředí, časová zóna `Europe/Prague` |
| `config/urls.py` | všechny adresy |
| `cviky/models.py` | databázové tabulky (viz níže) |
| `cviky/choices.py` | pevné seznamy oblastí, poloh a dnů |
| `cviky/llm.py` | volání OpenRouteru: text → `ExerciseDraft`; při chybě vrátí prázdný návrh, nikdy nespadne |
| `cviky/today.py` | výpočty pro „Dnes“: dnešní série, co je odkliknuté, „Dlouho nedělané“ |
| `cviky/reminders.py` | kdy poslat připomínku, text upozornění, odeslání přes Web Push |
| `cviky/management/commands/send_reminders.py` | příkaz, který spouští plánovač |
| `cviky/views/*.py` | stránky: `auth` (registrace), `exercises`, `series`, `today`, `profile`, `push` (PWA a odběr), `health` |
| `cviky/templates/` | HTML šablony (`base.html` = hlavička, spodní lišta a tlačítko „Nadiktovat cvik“; `cviky/check_button.html` = kulaté odškrtávátko) |
| `cviky/static/cviky/app.css` | celý vzhled appky (barvy nahoře v `:root`, tmavý režim v `@media (prefers-color-scheme: dark)`) |
| `cviky/static/cviky/icon.svg` | ikona appky; PNG verze (`icon-192.png`, `icon-512.png`, `apple-touch-icon.png`) jsou z ní vykreslené |
| `cviky/static/sw.js` | service worker: zobrazí upozornění a po klepnutí otevře appku |
| `cviky/static/manifest.webmanifest` | údaje pro „Přidat na plochu“ |
| `cviky/static/cviky/push.js` | tlačítko „Zapnout připomínky“ |
| `cviky/static/cviky/body/*.svg`, `poloha/*.svg` | ikonky oblasti těla a polohy |
| `tests/` | testy (pytest) |

### Tabulky

- **User**: uživatel; `neglect_days` = po kolika dnech je cvik „dlouho nedělaný“ (výchozí 7).
- **Invite**: pozvánka; `used_at` vyplněné = použitá.
- **Exercise**: karta cviku (název, oblast, poloha, štítky, kroky, na co dát pozor, opakování, původní text diktátu).
- **Series** + **SeriesExercise**: série (dny 0 = pondělí … 6 = neděle, čas připomínky) a pořadí cviků v ní.
- **Completion**: odkliknutí cviku (kdy, případně v jaké sérii).
- **PushSubscription**: odběr upozornění jednoho telefonu.
- **ReminderSent**: že série dnes už dostala připomínku.

### Diktát → karta

1. `/cviky/novy/` → uživatel diktuje do textového pole (mikrofon v klávesnici iPhonu).
2. Server pošle text na OpenRouter (`cviky/llm.py`) s pevným JSON schématem a `provider: {zdr: true, data_collection: deny}`. Limit 20 s.
3. Uživatel vidí předvyplněnou kartu a původní text, upraví ji a uloží.
4. Když LLM selže, název se předvyplní ze začátku diktátu a zbytek se vyplní ručně.

### Připomínky

Plánovač každých 60 s spustí `send_reminders`. Série dostane připomínku, když:

- má nastavený čas a dnešní den v týdnu,
- je teď mezi časem připomínky a +60 minut (do půlnoci), takže restart serveru připomínku neztratí,
- má aspoň jeden cvik a ne všechny jsou dnes odkliknuté,
- ještě dnes nedostala připomínku (`ReminderSent`).

Text: název série a „4 cviky + 2 dlouho nedělané“. Odběry, které Apple hlásí jako zaniklé (404/410), se smažou.

### „Dlouho nedělané“

Cvik, který je v nějaké sérii a nebyl odkliknutý aspoň `neglect_days` dní. Když nebyl odkliknutý nikdy, počítá se od přidání do série.

---

## 11. Lokální vývoj

Na Macu: Postgres z Homebrew (`brew services start postgresql@18`, databáze `createdb fyzio_cviky`) a `uv`.

```bash
cd ~/Repos/fyzio-cviky
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver          # http://localhost:8000
uv run pytest -q                           # testy
uv run ruff check .                        # kontrola kódu
```

Bez `OPENROUTER_API_KEY` diktát vždy vrátí prázdnou kartu, bez `VAPID_*` se upozornění neposílají. Pro vyzkoušení LLM lokálně: `OPENROUTER_API_KEY=... OPENROUTER_MODEL=deepseek/deepseek-v4.1-flash uv run python manage.py runserver`.

