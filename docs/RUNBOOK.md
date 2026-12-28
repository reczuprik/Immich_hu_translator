# Runbook: install, remove, check after an Immich update

Tested against Immich 4.0.1. The build needs internet and takes a few minutes; the running service needs none.

## Before you start
Find the Docker network of the Immich server (normally `immich_default`):

```bash
docker inspect immich_server --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}'
```

Note the current machine learning URL in Immich (normally `http://immich-machine-learning:3003`).

| Setting | Set it only if | Default |
|---|---|---|
| `IMMICH_NETWORK` | the command above shows another name | `immich_default` |
| `HU_SEARCH_ML_URL` | the current URL in Immich is another one | `http://immich-machine-learning:3003` |

## Install
1. Start the service, on the same Docker host as Immich.
   - **Portainer:** Stacks, Add stack, Git repository. URL `https://github.com/reczuprik/Immich_hu_translator`,
     reference `refs/heads/main`, compose path `compose.yaml`. Add the settings above as environment variables if
     needed, then deploy.
   - **Command line:** clone the repository, then in it: `docker compose up -d --build`.
2. Wait until the container `immich-hu-search` is `healthy`.
3. Immich: Administration, Settings, Machine Learning Settings.
   - Replace the first URL with `http://immich-hu-search:3003`.
   - Press **Add URL** and enter the old URL in the second field.
   - Save.
4. Check: search in Immich for a Hungarian word you have not searched since the Immich server started, then:

```bash
docker logs --tail 5 immich-hu-search
```

   It must show `search: translated`. The log never holds the search text.

If the URL fields are greyed out, the server uses a configuration file: edit `machineLearning.urls` there instead.

## Remove
1. Immich, same screen: delete the field with `http://immich-hu-search:3003` (bin icon), Save. Searches now go to Immich's
   own service; this step alone takes the service out.
2. Delete the Portainer stack, or `docker compose down`. To free the disk space: `docker image rm immich-hu-search:local`.

## Update this service
Portainer: the stack's **Pull and redeploy**. Command line: `git pull`, then `docker compose up -d --build`.

## After every Immich update
An update can change the request Immich sends. The service then forwards it untranslated, or the log warns.

1. `immich-hu-search` is `healthy`.
2. The machine learning settings still list both URLs, this service first.
3. Search a Hungarian word, then check `docker logs --tail 20 immich-hu-search`:

| Log shows | Meaning | Do |
|---|---|---|
| `search: translated` | working | nothing |
| `search: left as typed` | it arrived and was judged English | try a longer Hungarian phrase |
| `unreadable form` or `text handling failed` | the request or the translator changed or broke | Remove step 1, then report it |
| no new line | searches do not come here, or their fields changed | check the URLs (step 2); else Remove step 1 |

4. Upload a photo: it appears, and a search finds it after its jobs ran.
5. Optional, compares Hungarian with English results (needs an API key with `asset.read` and `asset.view`):

```bash
IMMICH_URL=http://<immich-server>:2283 IMMICH_API_KEY=<key> python3 scripts/baseline.py
```

What the service relies on, with the Immich source files: [ADR-0001](adr/0001-python-service-in-front-of-immich-ml.md),
[ADR-0002](adr/0002-two-processes-language-decision-and-time-limits.md).

## Memory, as `docker stats` shows it
Measured on the build machine: 29 MiB before the first search, up to 264 MiB while searching and passing photos, 53 MiB
after 5 minutes without a search. The compose file caps the container at 600 MB.
