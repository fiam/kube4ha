# Home Assistant compatibility contract

This deployment deliberately automates parts of Home Assistant that do not
have stable public provisioning interfaces. A successful Helm render is not
proof that these integrations work. Every Home Assistant upgrade must be
treated as a compatibility migration and tested on a new disposable volume.

## Verified baseline

Home Assistant Core was verified in Kind on **2026-12-06**. The individual audit records below describe the scope of each service check.

| Contract | Verified value |
| --- | --- |
| Home Assistant Core image | `2026.12.0` |
| Marketplace | Built into Core. Existing HACS repositories and dashboard resources migrate during startup. |
| Matter Server / Python client | `1.6.1` / `1.6.1` |
| cloudflared image | `2026.10.5` |
| Zigbee2MQTT image | `2.14.4` |
| Resulting HTTP storage | `.storage/http`, store `3.2` |
| Resulting core configuration storage | `.storage/core.config`, store `1.4` |
| Resulting config-entry storage | `.storage/core.config_entries`, store `1.5` |
| MQTT config flow result | entry `2.1`, protocol `5`, transport `tcp` |
| Cloudflare R2 config flow result | entry `1.1` |
| Resulting backup storage | `.storage/backup`, store `1.9` |
| Seeded automatic backup | Daily, R2 only, seven copies, password protected in Kind |
| Core settings command | `config/core/update` |
| Reconciled core settings | location name, external URL, internal URL |
| Config-entry lookup command | `config_entries/get` |
| Integration flow endpoint | `/api/config/config_entries/flow` |
| HTTP settings commands | `http/config`, `http/config/configure`, `http/config/promote` |
| Onboarding steps | `user`, `core_config`, `analytics`, `integration` |
| Custom integration delivery | Native Marketplace, pinned remote archives and writable configuration volume |
| Zigbee2MQTT snapshot staging | Hourly CronJob, validated ZIP under `/config/.kube4ha/zigbee2mqtt` |

The current default is `/config/.kube4ha/zigbee2mqtt`. The staging directory is
configurable with `homeassistant.zigbee2mqttBackup.directory`.

The version pin lives in the root and Home Assistant `Chart.yaml` files and in
the Home Assistant default values. `examples/values-production.yaml` also pins
the image explicitly, and the README badge identifies the audited version.
Keep all five locations aligned.

Private deployments may retain an older image in `config/values.yaml` while
updating their kube4ha source pin. `task homeassistant:update` copies the
verified Home Assistant `appVersion` from that source into the private values
file before running Helm. It deliberately does not accept an arbitrary image
tag; a different version first requires this compatibility audit and a new
kube4ha revision.

## Private and version-coupled behavior

The following behavior is not a supported declarative provisioning API. It may
change in any Home Assistant release, including a patch release.

| Implementation | Private assumption | Failure mode |
| --- | --- | --- |
| `templates/onboarding-job.yaml` | `/api/onboarding` and its step endpoints retain their paths, payloads, order, authentication requirements, and response shapes | The owner may not be created or onboarding may remain partially complete. |
| `templates/onboarding-job.yaml` | `/auth/login_flow` accepts the `homeassistant` handler and returns an authorization code in the current flow result shape | Retry of partially completed onboarding can fail. |
| `templates/onboarding-job.yaml` | `config/core/update` retains its schema and persists name and URLs without making them YAML-managed | Declared settings may not be applied or may become read-only in the UI. |
| `templates/onboarding-job.yaml` | `config_entries/get` and config-flow HTTP views retain their paths, result shapes, authorization, and duplicate semantics | Existing integrations may not be detected, or a missing integration may not be created. |
| `templates/onboarding-job.yaml` | The MQTT broker step accepts protocol `5` and the nested TCP/no-certificate `other_settings` payload | MQTT setup can stop at a form error or use different connection defaults. |
| `templates/onboarding-job.yaml` | The Matter user flow on Container installations returns a `manual` form accepting `url` and validates the server's WebSocket schema | Matter setup can fail to connect or reject an incompatible server. Existing entries must be detected first because the flow can reconfigure them. |
| `templates/onboarding-job.yaml` | The Cloudflare R2 user step accepts the current credential, bucket, endpoint, and prefix fields and validates them with `HeadBucket` | R2 setup can fail validation or store incompatible data. |
| `templates/onboarding-job.yaml` | `http/config/configure` stages a complete configuration, restarts Home Assistant, and `http/config/promote` confirms the active pending slot before automatic rollback | The hook can lose connectivity, leave an unpromoted trial, or restore defaults after the trial window. |
| `templates/onboarding-job.yaml` | `backup/config/info`, `backup/agents/info`, and `backup/config/update` retain their schemas and authorization behavior | The automatic R2 schedule may be absent, target the wrong agent, or use incorrect protection or retention. |
| `templates/onboarding-job.yaml` | The R2 backup agent ID starts with `cloudflare_r2.` and its display name equals the config-entry title/bucket | The hook cannot identify the intended R2 destination. |
| `templates/onboarding-job.yaml` | The Home Assistant image contains compatible `python3` and `aiohttp` runtimes | The Helm hook cannot run. |
| `templates/deployment.yaml` | The `.seed` adoption rules distinguish unchanged chart-managed YAML from user-modified files | An update could overwrite YAML edits or fail to restore a missing managed file. |
| Restore mode | Starting with only `default_config:` exposes Home Assistant's native onboarding backup upload flow and a restored `/config` takes over | A release may require different bootstrap configuration or restore steps. |
| Custom integration files | A user-selected integration remains compatible with the pinned Home Assistant image and can run from its chart-managed directory on the writable configuration volume | Home Assistant can reject or fail to load the integration even though artifact verification and installation succeeded. |
| `files/kube4ha_matter_backup/backup.py` | The documented pre/post-backup platform runs before configuration archiving and propagates snapshot failures | Backups may omit current Matter state or incorrectly succeed with stale state. |
| `files/matter/supervisor.mjs` and `initialize.py` | The pinned matter.js storage uses numbered WAL segments and rotates a current and previous snapshot. It may compress or delete segments online. The supervisor must take a stable copy of all persistent files and omit runtime locks, PIDs and temporary files. | A live snapshot could be inconsistent or a restored fabric could fail to load. |
| `templates/matter-deployment.yaml` | The Matter integration reconnects to `ws://127.0.0.1:<port>/ws` on its own after the separate Matter pod restarts, and tolerates the server being absent while Home Assistant starts | The integration could stay failed after a controller restart or block Home Assistant startup. |
| `templates/zigbee2mqtt-backup-cronjob.yaml` | Home Assistant continues archiving non-excluded files beneath `/config`, including the staged Zigbee2MQTT ZIP | A native backup may omit the Zigbee2MQTT recovery snapshot even though the CronJob succeeds. |

The chart does not write private `.storage` files. In seed mode, the
authenticated hook creates MQTT only when no MQTT entry exists, creates Matter
only when enabled and no Matter entry exists, creates R2 only
when no entry matches the declared bucket title, and reconciles HTTP settings
through Home Assistant's trial-and-promotion workflow. It never updates
existing integration credentials. Restore mode must never run the hook or any
config flow, and keeps the Matter controller stopped until its native snapshot
has been recovered. OpenTofu seed mode supplies admin credentials so chart-derived
settings are never silently skipped. Restore mode remains the credential-free
path for manual onboarding or native backup recovery.

The token exchange and revocation endpoints are documented, but the automated
login-flow and onboarding calls around them remain implementation-coupled. Do
not broaden the claim of stability merely because they are HTTP endpoints.

Custom integrations are selected entirely by the deployment owner. The chart
verifies artifact identity and isolation, not source trust or Home Assistant
compatibility. Follow [CUSTOM_INTEGRATIONS.md](CUSTOM_INTEGRATIONS.md) whenever
changing their delivery contract.

## Sources to inspect for every upgrade

Replace `2026.12.0` in these links with the proposed exact tag and compare the
code, constants, schemas, migrations, and tests—not just release notes.

- [Onboarding views and payloads](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/onboarding/views.py)
- [Login-flow HTTP views](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/auth/login_flow.py)
- [Documented token and revocation API](https://developers.home-assistant.io/docs/auth_api/)
- [Core-settings WebSocket command](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/config/core.py)
- [Config-entry flow HTTP views and lookup command](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/config/config_entries.py)
- [HTTP user-configuration WebSocket commands](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/http/websocket_api.py)
- [HTTP storage schema](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/http/config.py)
- [Config-entry storage and migrations](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/config_entries.py)
- [MQTT config flow](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/mqtt/config_flow.py)
- [MQTT config-flow tests](https://github.com/home-assistant/core/blob/2026.12.0/tests/components/mqtt/test_config_flow.py)
- [MQTT constants](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/mqtt/const.py)
- [Matter config flow](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/matter/config_flow.py)
- [Matter config-flow tests](https://github.com/home-assistant/core/blob/2026.12.0/tests/components/matter/test_config_flow.py)
- [Matter client requirements](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/matter/manifest.json)
- [Matter integration setup](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/matter/__init__.py)
- [Documented pre/post-backup platform](https://developers.home-assistant.io/docs/core/platform/backup/)
- [Matter Server 1.6.1 CLI and container contract](https://github.com/matter-js/matterjs-server/blob/v1.6.1/docs/docker.md)
- [Cloudflare R2 config flow](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/cloudflare_r2/config_flow.py)
- [Backup WebSocket command schemas](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/backup/websocket.py)
- [Automatic schedule and retention model](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/backup/config.py)
- [Backup agent ID contract](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/backup/agent.py)
- [Cloudflare R2 backup agent](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/cloudflare_r2/backup.py)
- [Native onboarding backup views](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/backup/onboarding.py)
- [Startup-time backup restoration](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/backup_restore.py)
- [Native backup documentation](https://www.home-assistant.io/integrations/backup/)
- [Core backup archive construction and exclusions](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/backup/manager.py)
- [Zigbee2MQTT backup request](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html#zigbee2mqttbridgerequestbackup)

Inspect the tests beside these source files as well. They often document
required payloads and migration behavior more precisely than user-facing docs.

## Mandatory upgrade procedure

1. Select an exact patch release. Never deploy the moving `stable` tag.
2. Audit every source above at that tag. Update the version table, API
   payloads, onboarding client, and tests before changing the image pin.
3. Audit every user-configured custom integration against the proposed image.
   Exercise their config flows and offline suites. Verify Marketplace on a fresh
   volume and migrate a populated HACS fixture when crossing that boundary.
4. Run `task check`.
5. Create a fresh Kind cluster and Home Assistant PVC. Bootstrap isolated R2
   state and backup buckets, then supply the required seed-mode credentials
   through encrypted OpenTofu state.
6. Deploy and verify onboarding, login, MQTT, Cloudflare R2, HTTP promotion,
   local routing, tunnel routing, and every configured custom integration.
7. Inspect storage without printing credentials:

   ```sh
   kubectl --context kind-ha -n kind-ha exec deploy/kind-ha-homeassistant -- \
     python3 -c 'import json; d=json.load(open("/config/.storage/core.config_entries")); print("store", d["version"], d["minor_version"]); [print(e["domain"], e["version"], e["minor_version"], sorted(e["data"])) for e in d["data"]["entries"] if e["domain"] in ("mqtt", "cloudflare_r2")]'

   kubectl --context kind-ha -n kind-ha exec deploy/kind-ha-homeassistant -- \
     python3 -c 'import json; d=json.load(open("/config/.storage/http")); print(d["version"], d["minor_version"], sorted(d["data"]), sorted(d["data"]["stable"]))'

   kubectl --context kind-ha -n kind-ha exec deploy/kind-ha-homeassistant -- \
     python3 -c 'import json; d=json.load(open("/config/.storage/core.config")); print(d["version"], d["minor_version"], sorted(d["data"]))'
   ```

   Confirm that `configuration.yaml` has no `homeassistant:` block and that the
   UI permits editing Home information and both URLs.
8. Restart the Home Assistant Deployment and repeat login, integration, route,
   and log checks. This catches schemas accepted only during migration and
   verifies that remote custom-integration installation is repeatable.
9. When automatic R2 backups are enabled, verify only the expected R2 agent is
   selected, recurrence and retention match the inputs, protection matches
   whether a password was supplied, and `next_automatic_backup` is populated.
   Re-run the hook and confirm it preserves stored settings.
10. Test restore mode separately with a disposable native backup. Confirm that
    neither integration config flows nor owner seeding runs and that restored
    configuration survives another restart. Include a configured custom
    integration: `/config` must not contain read-only submounts that prevent
    Home Assistant from clearing it during restoration.
11. Create and restore a test backup through the Cloudflare R2 integration.
12. Confirm the Zigbee2MQTT snapshot CronJob shares Home Assistant's node,
    produces a valid archive without replacing the last good file on failure,
    and that a native backup and restore preserve the staged ZIP. Exercise the
    separate empty-volume Zigbee2MQTT recovery procedure before relying on it.
13. Update the README badge and the verified date, versions, source links, and
    observations in this document. Record only what was actually exercised.
14. Exercise the pinned Matter Server with the proposed Home Assistant client:
    fresh config flow, loaded state, idempotent hook, container restart, disabled
    mode, and recovery onto an empty Matter volume. Verify existing external
    Matter entries are preserved. Inspect only entry schema/key names and
    redacted state. Test device commissioning and reconnection on the physical
    LAN; Kind's WebSocket connection alone cannot verify multicast/IPv6.

Do not test an upgrade first against the production PVC. Preserve a native
Home Assistant backup, encrypted OpenTofu state, and the Zigbee network
identity before changing production.

## December 2026 Core upgrade audit

On 2026-12-06, two disposable Kind clusters exercised Core `2026.12.0`.
One upgraded an existing `2026.10.4` volume. The other started from a
blank configuration. The candidate image digest was
`sha256:c9919da0a62f34530d1c640e15c4ec145e86360e22c30d6c55fb59304824f6b6`.

| Exercise | Observation |
| --- | --- |
| First boot and reconciliation | Owner creation, login, token revocation, editable core settings and HTTP trial/promotion worked. MQTT, Matter, its backup helper and the R2 backup agent loaded. A repeated hook corrected the declared core name and preserved a user change from seven retained backups to nine. |
| Partial onboarding and missing files | With only the owner step complete, the hook finished the other three steps on its first run and promoted HTTP settings. Removing an included YAML file while HA was running prevented the HTTP trial restart. On the next pod startup the seed initializer restored the missing file, kept an edited script, and the hook completed. |
| Existing volume | The owner and integration IDs survived the upgrade and restart. HTTP storage migrated from 2.2 to 3.2 and backup storage from 1.8 to 1.9. Core settings stayed at 1.4 and config entries at 1.5. |
| HACS retirement | A fresh install started Marketplace. An upgrade removed the previously chart-installed HACS directory even when nobody had set it up. A populated migration preserved the config-entry ID, a renamed update entity, installed files, themes and dashboard resources. Core rewrote the dashboard card URL. The reconciler also passed tests for unmanaged directories, symlinks, development checkouts and repeated runs. |
| Routes | Traefik served the HA and Zigbee2MQTT frontends. An authenticated WebSocket returned the expected Core version. A temporary Cloudflare Tunnel served HTTPS and the secure WebSocket authentication challenge through a header-restricted route. |
| Matter | Client and server 1.6.1 communicated on WebSocket schema 15. HA reconnected after a controller restart. A separate controller selected by the user retained its URL and entry ID after the hook ran. Disabling Matter for a new installation created no Matter entry. |
| Zigbee2MQTT | A snapshot job on the HA node fetched and validated a coordinator ZIP through MQTT. A forced response timeout preserved the last good ZIP byte for byte. Restoring it to an empty volume brought the simulated coordinator back online and another snapshot succeeded. |
| Native backup and recovery | The R2 integration used isolated S3-compatible storage in Kind. An encrypted backup downloaded through HA, rejected a wrong password, and restored the original owner, entries and custom files onto an empty HA volume. The Matter initializer recovered the original fabric on a separate empty volume. A 57,364,480-byte encrypted backup used three upload parts and reproduced the original test payload digest after download and decryption. |
| Rollback | The pre-upgrade native backup restored onto a fresh October volume. The October image accepted the original owner login and loaded the same integration entries. |

The source comparison covered onboarding, config flows, HTTP, backup, native
restore, registry migrations and Marketplace takeover. The candidate passed
1,123 upstream tests across those interfaces and Matter entities. The
chart verification also passed Helm rendering, OpenTofu checks, installer
retry and cleanup tests, and the Matter supervisor suite.

Kind used a simulated Zigbee coordinator and a Matter fabric with zero paired
devices. Physical commissioning, Thread reachability and vendor-cloud sessions
require the deployed LAN. The Matter server image stays at 1.6.1, but its
initializer uses the HA image. This chart upgrade therefore rolls the Matter
pod as well as Home Assistant.

A Chromium session signed in as the owner, opened Settings → Marketplace,
and found both declared URLs in editable Network settings fields.

## October 2026 upgrade audit

The exact `2026.10.4` image was audited against `2026.9.0`. Onboarding,
login/token revocation, core settings, config-entry lookup, MQTT, HTTP trial and
promotion, backup commands, R2, and native restore source and adjacent tests
were compared at both tags. The hook's payloads remain accepted. Schema
validation moved from Voluptuous to Probatio; the image retains its
Voluptuous compatibility shim. Login adds optional PKCE without requiring it
for the existing login exchange. The R2 endpoint default changed, while the
explicit endpoint and credential fields used by the hook remain supported.
The Matter client remains `1.4.0`, and the manual flow and helper APIs remain
compatible.

A fresh disposable Kind cluster with fresh PVCs exercised:

- Automated owner creation, real login and token revocation, editable core URLs,
  MQTT setup, and HTTP trial/promotion with no pending configuration left over.
- Exactly one loaded MQTT, Matter, and `kube4ha_matter_backup` entry, followed by
  HA restart and repeated reconciliation without duplicate entries.
- HTTP storage `2.2`, core settings storage `1.4`, and config-entry storage
  `1.5`; no chart-managed `homeassistant:` YAML block.
- HACS `2.0.5` installation and its initial user flow. A real GitHub account
  was not connected in the disposable instance.
- A native local backup, upload through blank-instance onboarding, recovery
  into a fresh HA PVC, return to seed mode, and another HA restart. The separate
  empty Matter PVC recovered its native snapshot; MQTT, Matter and the backup
  helper returned to `loaded`.
- An in-place `2026.9.0` to `2026.10.4` upgrade on a separate synthetic PVC.
  MQTT and an external Matter entry retained their IDs and returned to `loaded`;
  the chart's Matter controller was disabled for this release. Core URLs and
  the promoted HTTP settings also survived.

The first Matter startup included an initialization restart and one shutdown
that exceeded its grace period. The restored instance reached ready with no
container restarts. These checks establish the API and empty-fabric restore
contract, not physical Thread commissioning or radio reliability.

`task check` passed with Python 3.14 and Node 22, including the chart, installation, Matter backup/restore,
and supervisor tests. A test-only startup race was corrected: the synthetic
Matter child records its start before listening, so the post-restart snapshot
assertion now waits for actual health. The custom-integration checks used exact HA 2026.10.4
containers: Domus40 `0.11.0` (99 tests), Midea Connect `2026.9.1` (348 tests),
and Jablotron Cloud `0.1.0` (79 tests). Initial config flows also opened for
these integrations, iAquaLink Robots `3.0.0`, HACS, and Cloudflare R2. Live
vendor accounts and physical controls were not exercised.

### Comelit compatibility blocker

Comelit Cloud `0.7.1`/`0.7.2` require released `aiortc==1.15.0`, which requires
PyAV below 18; HA 2026.10.4 constrains PyAV to `19.0.0`. Its real config flow
fails dependency installation. An unconstrained unit-test image can hide this
by downgrading PyAV, so compatibility checks must enforce HA's
`package_constraints.txt`.

Upstream aiortc has merged [PyAV 19 support](https://github.com/aiortc/aiortc/pull/1447)
but had not released it at audit time. Comelit `0.7.3` temporarily pins upstream
commit `10ccd168528d93996d013d0ecfae679c3a764b68` and its archive SHA-256
`57a636dda0ff21397b1c4a5b3c796dda26c22c7e1c43598bf9e769aa3324f62c`.
This passed 157 tests on each of HA 2026.9.0 and 2026.10.4 and opened the real
config flow while retaining PyAV 19. Replace the temporary source pin after
validating a compatible official aiortc release. Deployments still using
Comelit `0.7.1`/`0.7.2` must update that dependency before upgrading HA.
The optional integration is not installed by kube4ha's defaults.

### Scope and rollout limits

Isolated Cloudflare R2 bucket, encrypted-state bootstrap, tunnel, and R2
backup/restore tests were explicitly waived for this upgrade. Their source
contracts were reviewed; the earlier results below remain historical evidence.
Local authenticated HTTP/WebSocket and native local backup/restore were tested.
No new physical Matter commissioning or empty-volume Zigbee2MQTT recovery was
performed. Neither cloudflared, Zigbee2MQTT, HACS nor Matter Server was bumped.

A render comparison found that an HA version/chart bump changes the Matter
pod's chart labels and HA-based initialization image. Despite separate
Deployments, this upgrade therefore rolls the Matter controller too. Preserve
its native snapshot and allow paired devices time to reconnect; a separate
Deployment alone does not guarantee an unchanged Matter pod on chart upgrades.
The released aiortc dependency remains incompatible until replaced as described above.

## September baseline observations

The `2026.9.0` baseline was exercised with a fresh Kind cluster and PVC,
automated owner creation, real login and token revocation, MQTT and Cloudflare
R2 reporting `loaded`, storage checks, a rollout restart, a second idempotent
hook run, and local HTTP and WebSocket route checks.

The source audit found no payload changes in the onboarding, core settings,
config-entry lookup, MQTT broker, Cloudflare R2, or backup commands used by the
hook. Login-flow forms now use the newer field serializer, and IndieAuth has
expanded client metadata handling; the hook's identical client and redirect
origins continue to take the direct validation path. HTTP configuration now
rejects forwarded headers unless at least one trusted proxy is present. The
chart already supplies both settings together and the fresh-volume trial and
promotion succeeded.

MQTT and Cloudflare R2 creation were re-exercised on a blank PVC through their
native config flows. The resulting entries had fresh generated IDs and MQTT
included the flow-applied `transport` field. An in-place upgrade over the older
direct-storage baseline detected and preserved both entries. No private
storage seed is rendered by the chart.

HTTP reconciliation was exercised with zero Job retries: one run staged,
restarted into, and promoted a changed trusted-proxy set; a second restored the
declared set. Core settings were exercised without a `homeassistant:` YAML
block and survived rollout restart while remaining UI-editable.

Automatic backup seeding was exercised against the real test R2 bucket. It
selected only the intended R2 agent, used daily recurrence, Home Assistant's
randomized time, seven-copy retention, and a non-empty protection password. A
second hook run preserved the complete backup configuration. Native backup
objects were confirmed in the configured R2 prefix without exposing secrets.

Cloudflare R2 currently emits blocking-call warnings while botocore loads its
service data and CA bundle. The integration still reaches `loaded`; recheck
these warnings on upgrade instead of hiding them or treating them as proof of
failure.

An encrypted native backup was created through Home Assistant's R2 agent,
downloaded from the private bucket, uploaded through the blank-instance
onboarding flow, decrypted, and restored into a fresh Kind PVC. The restored
owner login, recorder database, MQTT and R2 entries, automatic backup settings,
core URLs, and a dedicated marker all survived. Normal seed-mode
reconciliation then completed without creating another owner.

Cloudflare Tunnel routing was not attached to the isolated compatibility
cluster. It was subsequently exercised on the recreated development
deployment: the public route returned the Home Assistant frontend, upgraded a
WebSocket connection, and completed a fresh owner login. The local Gateway
route and its WebSocket upgrade were also verified.

cloudflared `2026.8.3` and Zigbee2MQTT `2.14.1` were pinned after exercising
those exact images in Kind. Both Deployments became ready, the tunnel returned
the frontend and upgraded a WebSocket connection, and a fresh Zigbee2MQTT
snapshot Job completed through the broker after transient MQTT startup errors.

The Zigbee2MQTT snapshot CronJob was exercised against the live Kind test
broker. Required pod affinity placed it on Home Assistant's node, and the
documented MQTT request produced a valid staged ZIP. A forced MQTT failure
preserved the last valid archive and removed its temporary files. Inclusion in
a native R2 backup and recovery of the valid staged ZIP were verified. Import
into a new Zigbee2MQTT volume has not yet been exercised.

The chart used in this audit installed HACS from a checksum-pinned release
archive. User-selected integrations were opt-in. A checksum-pinned
remote integration was installed at runtime and survived the R2 backup and
restore test. The first restore attempt also exposed why read-only submounts
below `/config` are unsafe: Home Assistant must clear that directory during
startup restoration. The installer now writes and reconciles only its managed
directories on the PVC, leaving unrelated integrations alone. Managed removal
and checksum-pinned reinstallation were both exercised after the restore.
Runtime compatibility remains an obligation of whichever integrations a
deployment chooses.

## Matter addition (2026-09-11)

Home Assistant remains pinned to `2026.9.0`. Its Matter manifest requires
`matter-python-client==1.4.0`. The chart adds the maintained OHF
`ghcr.io/matter-js/matterjs-server:1.4.0` image; the retired Python server is not
used. The tested image manifest digest is
`sha256:54232d0d3e7dff5a54759469d2753399270412b4c30c55b31750a4595e4cb236`.

The source audit at the exact tags confirmed the Container user flow leads
directly to a `manual` form accepting `url`. It calls `MatterClient.connect()`
to validate the server, then stores `url`, `use_addon=false`, and
`integration_created_addon=false`. The same flow can update an existing entry,
so the hook queries all Matter entries first and preserves any existing one.
The server's image uses UID/GID 1000, supports loopback binding and a selected
primary Matter interface, and supplies `/usr/local/bin/healthcheck.sh`.

A new disposable Kind cluster and fresh Home Assistant and Matter PVCs were
used for a real seed-mode deployment. The hook created exactly one Matter
entry, schema `1.1`, and the integration reported `loaded`. The server reported
WebSocket schema `13`, minimum supported schema `11`. A second hook run
preserved the entry; after reconfiguring it through Home Assistant to a
separate test server, another hook run also preserved that URL and entry ID.
Disabling Matter removed its container while retaining its PVC; re-enabling
reused that claim and preserved the original fabric identity.

A full pod rollout preserved the entry and fabric identity. The server ran as
UID/GID 1000, and its control API was reachable on loopback but not through the
node's network address.

The bundled `kube4ha_matter_backup` integration uses Home Assistant's documented
pre/post-backup platform. Its seed-mode config entry is created through the
same private config-flow endpoint used elsewhere. A Unix socket shared only
between the two containers requests a bounded, graceful stop, validated archive,
and restart from the Matter supervisor. The runtime script resolves Kubernetes
ConfigMap symlinks when detecting its entrypoint; the fresh-cluster test caught
and corrected that startup requirement.

A real native Home Assistant backup included the generated Matter archive under
`/config/.kube4ha/matter/latest.tar.gz`, with format and image metadata. A forced
snapshot validation failure failed the native backup and restarted Matter; unit
tests also confirm a forced process kill cannot replace a valid snapshot.

The native upload endpoint rejected the 19 MiB test backup at its 16 MiB HTTP
body limit. For the complete restore test, the unchanged native archive was
placed in the fresh instance's local backup directory, Home Assistant was
restarted to refresh its agent inventory, and the native onboarding restore API
was used. This is an existing limitation of the pinned HTTP/upload path, not a
Matter archive size limit; the Matter snapshot itself was about 300 KiB.

The full native restore recovered Home Assistant's configuration and embedded
Matter snapshot into a fresh Home Assistant PVC. Returning to seed mode created
an empty Matter PVC and automatically restored the snapshot before starting the
server. The original Matter entry ID and hashed fabric identity were preserved,
the integration reached `loaded`, and a subsequent native backup succeeded.

The full `task check` suite includes unsafe/corrupt archive rejection, existing
fabric preservation, snapshot serialization, graceful flush ordering, process
restart after failure, and the default/disabled/restore Helm renderings.
The live deployment exposed a WebSocket close handshake that exceeded the
original 20-second shutdown limit. The supervisor now allows 60 seconds, covering
the pinned `ws` library's 30-second close timeout before Matter flushes storage.
A regression test exercises a 31-second graceful stop; the native backup hook
and pod termination budgets also cover shutdown and archive validation.
Restore-mode rendering contains no Matter process, initializer, or onboarding
hook. The live Matter PVC remains separate, while native backups include the
cold snapshot. See [BACKUP.md](BACKUP.md#restore-onto-a-new-cluster) for recovery.

Physical device commissioning, Thread routes, and device reconnection are
not verified by this Kind test. They require testing on the production LAN;
the Colima/Kind bridge and VM topology does not establish those capabilities.

## Matter isolation (2026-09-19)

Home Assistant stays pinned to `2026.9.0` and the Matter image to `1.4.0`. The
controller moved from a sidecar into its own `<release>-homeassistant-matter`
Deployment after a production incident: eleven Home Assistant rollouts in one
day, each restarting the sidecar, drove a Thread door lock from 30-second
reconnects to a Matter stack that stopped answering session handshakes while
its Thread and IP layers stayed reachable. The Matter server logged
`peer-unresponsive` on every CASE attempt; the recorder history showed each
outage matching a rollout and recovery times growing with each restart.

The new pod keeps host networking, the loopback bind, UID/GID 1000, the
retained fabric claim, and the supervisor. It is pinned to Home Assistant's
node by a required pod affinity because it mounts the ReadWriteOnce
configuration claim for snapshots, and the control socket moved from a pod
`emptyDir` to a node-local `hostPath` directory (mode 0700, owned by the Matter
user) so the Home Assistant container can still reach the supervisor. The
initializer now waits for a previous controller to release the loopback port
before opening the fabric volume, which covers the one-time migration from the
sidecar while the old Home Assistant pod is still terminating.

Verified with `task check`: default, disabled, restore, and backup-disabled
renderings; the Home Assistant Deployment no longer carries the Matter
container, initializer, volumes, or rollout annotation; the Service selects
only Home Assistant pods; the initializer's port wait. The Matter integration's
reconnect behavior was audited in the pinned source: setup raises
`ConfigEntryNotReady` while the server is unreachable, and the entry reloads
itself when the client's listener disconnects. Production verification of the
migration is recorded in the private deployment repository.

## Online Matter snapshots (2026-09-19)

The pre-backup snapshot no longer stops the controller. The audit of the
pinned image (matter.js 0.17.9, `@matter/general` WAL storage) confirmed the
storage contract recorded above: `WalWriter` only appends to the newest
segment with `fsync`, rotated segments are compressed through a `.tmp` name and
then removed, `WalSnapshot.save` writes `snapshot.tmp.json.gz` and renames it,
and segment deletion runs only on close. `WalReader` skips malformed lines with
a warning and `WalStorageDriver` replays only commits after the loaded
snapshot's commit ID. The supervisor therefore copies subdirectories before
files, so `wal/` precedes `snapshot.json.gz`, excludes `matter.lock`,
`matter.pid`, and `*.tmp*`, retries the copy if a segment vanishes between
listing and copying, and archives the copy. The stale-lock handling in
`lock-utils.js` would also tolerate an included lock, but the copy omits it.

Verified with `task check`: the supervisor test suite exercises a live
snapshot with the child never receiving `SIGTERM`, rejection of concurrent
requests, failure preserving the previous archive while Matter keeps running,
transient-file exclusion, and graceful shutdown. Restoring an online snapshot
into an empty volume has not yet been exercised on the production LAN; record
that test in the private deployment repository when it happens.


## Matter time synchronization (2026-09-26)

Home Assistant remains `2026.9.0` and Matter Server remains `1.4.0`. Time sync
is opt-in through `matterServer.timeSync.enabled`; operators must verify host
NTP before enabling it. The existing helper domain now carries the timezone
bridge independently of its backup hook.

Audited the installed pinned sources: `hass.config.time_zone` contains the
active IANA zone, `EVENT_CORE_CONFIG_UPDATE` fires after core config updates,
and `ConfigEntry.async_create_background_task` cancels its tasks on unload and
shutdown without blocking startup. The helper registers its event listener
with `entry.async_on_unload`, retries errors, and periodically reconciles the
current zone so a replaced Matter server is updated without restarting HA.
These integration APIs are version-coupled and must be rechecked on upgrades.

The pinned Matter CLI defaults `ENABLE_TIME_SYNC` to false and reads `TZ`
through Node's Intl API for timezone/DST commands. The supervisor validates and
atomically persists the zone outside fabric storage, applies both variables to
the child process, and serializes graceful timezone restarts with snapshots.
It never restarts for an unchanged canonical zone. Until HA supplies an initial
zone it leaves synchronization disabled. Invalid saved settings are ignored.
The Matter image's existing time sync manager handles reconnection, timeFailure
events, daily updates and DST boundaries after its startup window.

Regression coverage includes bridge startup, outage retry, changes arriving
during a request, cancellation, saved/invalid timezone startup, repeated-update
idempotence, invalid requests, snapshot/restart exclusion, and independent
backup/time-sync rendering including disabled and restore modes. `task check`
and a Helm server dry run passed. All nine supervisor tests also passed in an
isolated Kubernetes Job using the pinned Matter image and production security
context. Production verification is recorded in the private deployment repository.


## Supporting-service upgrade (2026-10-28)

Home Assistant stays at `2026.10.4` with `matter-python-client==1.4.0`.
The selected service images are Matter Server `1.5.5`, Zigbee2MQTT `2.14.2`,
and cloudflared `2026.10.5`. Mosquitto, HACS, and Kubernetes are unchanged.

Source review at the exact tags confirmed:

- Matter Server advertises WebSocket schema 14 with minimum schema 11, which
  accepts the existing HA client. The CLI entrypoint, UID/GID 1000, health
  endpoint, loopback binding, storage path and time-sync environment variables
  used by the chart remain supported.
- The seven `Wal*.ts` storage files in `@matter/general` are byte-identical
  between the old image's 0.17.9 and the new image's 0.18.0. The live-copy
  snapshot assumptions above therefore still apply. The initializer continues
  to require an exact snapshot image match when recovering an empty volume;
  create a new native backup after the upgrade. Recover an old snapshot using
  its original server image, then upgrade the recovered storage.
- Zigbee2MQTT's backup request and ZIP response are unchanged. Its configuration
  migration changes are coverage annotations only; no new configuration
  migration is introduced by this patch.
- cloudflared retains the named-tunnel token environment variable, command-line
  flags and `/ready` endpoint used by the chart. The release range includes
  transport fixes and security dependency updates. Tunnel routing is checked
  independently of Home Assistant's Cloudflare R2 backup integration.

Validation used a fresh, dedicated Colima/Kind cluster and disposable volumes:

- `task check` passed with Python 3.14 and Node 22. All nine supervisor tests
  also passed inside the exact Matter Server 1.5.5 image as UID/GID 1000.
- HA 2026.10.4 was seeded with Matter 1.4.0, then upgraded to 1.5.5. MQTT,
  Matter and the backup helper loaded. Fabric identity and config-entry IDs
  survived the upgrade, repeated onboarding hook, controller replacement and
  empty-volume Matter recovery from the new native backup. Timezone
  synchronization remained enabled through the existing helper.
- Zigbee2MQTT 2.14.2 started with the repository's Z-Stack emulator. The actual
  snapshot CronJob produced a valid ZIP containing coordinator state and the
  device database. Restoring it into an empty Zigbee PVC and restarting the
  service succeeded. A native HA backup included both recovery archives.
- cloudflared 2026.10.5 served the isolated HA instance through a temporary
  Quick Tunnel. Fresh owner login and authenticated HTTP/WebSocket operations
  succeeded. This does not exercise named-tunnel token authentication; that
  and the existing public route are verified during production rollout.
- Three server-side production dry runs isolated the changed pod templates:
  Zigbee2MQTT first; HA and Matter second (the HA chart version label also
  restarts HA); cloudflared last. Mosquitto's pod template stayed unchanged.

No new physical Matter commissioning or Zigbee coordinator firmware update
was performed. The emulator does not verify physical Zigbee radio traffic;
existing device reconnection and availability require the production checks.
Cloudflare R2 infrastructure and credentials are unchanged; no OpenTofu apply
or new R2 bucket test is part of this service-image update.

Sources: [Matter 1.5.5 changelog](https://github.com/matter-js/matterjs-server/blob/v1.5.5/CHANGELOG.md),
[Zigbee2MQTT 2.14.2](https://github.com/Koenkk/zigbee2mqtt/releases/tag/2.14.2),
[cloudflared changes](https://github.com/cloudflare/cloudflared/compare/2026.8.3...2026.10.5).


## December 2026 Matter Server upgrade

The chart upgrades Matter Server from `1.5.5` to `1.6.1`. Home Assistant
`2026.10.4` and its `1.4.0` Python client connected to WebSocket schema 15.
The new image still runs as UID/GID 1000 with the existing CLI entrypoint,
loopback health endpoint, storage mount and time synchronization settings.
[Upstream release](https://github.com/matter-js/matterjs-server/releases/tag/v1.6.1).

The bundled matter.js `0.18.1` WAL driver keeps a previous snapshot and
prunes old log segments during online maintenance. The supervisor now verifies
the file inventory around the copy and retries if it changes. It preserves
modification times because the reader uses them to choose between snapshot
encodings. A rotation-and-pruning regression test exercises this behavior.

A fresh Kind installation first ran the previous chart with HA, MQTT and
Matter Server 1.5.5. An in-place Helm upgrade preserved the fabric and config
entry IDs. A native HA backup staged a snapshot tagged with the new image.
Restoring into an empty Matter PVC recovered the same fabric. HA reconnected
automatically after the restored controller applied its timezone. The Matter,
MQTT and backup-helper entries loaded. The chart and script checks passed,
including all ten supervisor tests in the exact Matter Server image.

## December 2026 Zigbee2MQTT upgrade

The chart upgrades Zigbee2MQTT from `2.14.2` to `2.14.4`. The bridge adds
validation for group IDs and join durations. The settings writer changes how
it handles secret references under environment overrides, and the frontend
adds a WebSocket ping interval. The chart continues to seed configuration from
its existing ConfigMap and Secret.
[Upstream changes](https://github.com/Koenkk/zigbee2mqtt/compare/2.14.2...2.14.4).

A fresh Kind installation ran the previous chart with the Z-Stack emulator,
two synthetic end-device records, Mosquitto and Home Assistant. The in-place
Helm upgrade and rollback both preserved the coordinator identity, network
settings and device records. MQTT health requests received matching responses,
and the frontend served HTTP and reported the online bridge over WebSocket.

After the upgrade, the chart's snapshot job produced a verified ZIP that was
also present byte-for-byte in a native Home Assistant backup. Starting 2.14.4
on an empty volume restored from that backup recovered the same coordinator,
devices and Home Assistant entity registry.
