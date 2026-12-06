# Home Assistant custom integrations

The chart bundles `kube4ha_matter_backup`, a small chart-owned integration
that connects Home Assistant's native pre-backup hook to the Matter supervisor.
Its Python source is packaged in the chart and copied from a ConfigMap to the
writable configuration PVC, never mounted read-only below `/config`. The
onboarding hook creates its credential-free config entry in seed mode.

`homeassistant.matterServer.timeSync.enabled: true` also uses this helper to
keep Matter on Home Assistant's timezone through the same private Unix socket.
It works independently of backups. Disable both `backup.enabled` and
`timeSync.enabled` to opt out of the integration; remove its config entry in
Home Assistant before disabling both. The reconciler
tracks and removes only its managed directory. Its domain is reserved while
the feature is enabled. When Matter itself is disabled or restore mode is
active, the installed backup helper is inactive. See
[Matter backups](BACKUP.md#matter-data-in-native-backups).

Other custom integrations are opted into explicitly through OpenTofu or private
Helm values. Their artifact verification and delivery contract follows below.

## Recommended: OpenTofu-managed archive

Set `homeassistant_remote_custom_components` in the ignored
`config/infra/terraform.tfvars` file in a private deployment. Each entry
installs exactly one integration
domain:

```hcl
homeassistant_remote_custom_components = [{
  name         = "example_integration"
  url          = "https://github.com/example/integration/archive/0123456789abcdef0123456789abcdef01234567.tar.gz"
  sha256       = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
  archive_path = "integration-0123456789abcdef0123456789abcdef01234567/custom_components/example_integration"
}]
```

`name` is the Home Assistant integration domain and therefore permits
underscores. `archive_path` is the directory inside the archive that directly
contains `manifest.json`.

Use an immutable release artifact or a full commit archive. Download it once
to inspect its layout and calculate its digest before adding it:

```sh
archive="$(mktemp)"
curl --fail --location --output "$archive" \
  https://github.com/example/integration/archive/0123456789abcdef0123456789abcdef01234567.tar.gz
tar -tzf "$archive" | grep '/custom_components/.*/manifest.json$'
shasum -a 256 "$archive"
rm "$archive"
```

OpenTofu writes only the URL, digest, domain, and archive path to generated
non-secret Helm values. An init container downloads the archive on every Home
Assistant pod creation, verifies the SHA-256, rejects unsafe archive paths,
checks for `manifest.json`, and atomically replaces only the declared
integration directory under `/config/custom_components`. These directories
stay writable so Home Assistant's native restore can replace `/config`.

The chart records the integration domains it manages. Removing a domain from
the deployment deletes its managed directory on the next rollout while leaving
unmanaged custom integrations alone. A native restore replaces that record
along with the rest of `/config`; deploy the chart again after restoration to
reconcile the configured artifacts.

URLs must use HTTPS and must not contain credentials, private access tokens, or
expiring signed parameters. The current mechanism supports public archives. A
private repository should publish a separately accessible immutable artifact
or be supplied through the repository-local Helm method below; do not put a
repository token in OpenTofu's non-secret Helm output.

Apply and deploy after changing the list:

```sh
task plan
task deploy
```

## Direct Helm values

Deployments that do not use OpenTofu can provide the equivalent values in an
ignored `values.yaml`:

```yaml
homeassistant:
  customComponents:
    remote:
      - name: example_integration
        url: https://github.com/example/integration/archive/0123456789abcdef0123456789abcdef01234567.tar.gz
        sha256: 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
        archivePath: integration-0123456789abcdef0123456789abcdef01234567/custom_components/example_integration
```

For source already packaged below the Home Assistant chart's `files/`
directory, use a local entry instead:

```yaml
homeassistant:
  customComponents:
    local:
      - name: example_integration
        source: files/repositories/example/custom_components/example_integration
```

The local directory can be ordinary vendored source or a user-managed Git
submodule. It must be present before Helm renders the chart and must contain
the integration's `manifest.json`. No local repository is configured or
required by this project itself.

## Iterating against Kind

For local development, copy the current working tree of one or more custom
integrations directly into the Home Assistant volume:

```sh
task dev:integrations:sync SOURCE=../my-integration
```

`SOURCE` may be an integration repository containing `custom_components`, the
`custom_components` directory itself, or one integration directory containing
`manifest.json`. The task validates every domain, refuses symbolic links and
read-only chart-managed mounts, stages the new files on the Home Assistant
volume, preserves the replaced files, and restarts Home Assistant once.
It discovers the only Home Assistant deployment in the Kind cluster; set
`HA_NAMESPACE` and `HA_INSTANCE` to disambiguate if the cluster contains more
than one.

The synced files are intentionally outside OpenTofu and Helm. They survive pod
restarts but not deletion of the Kind cluster. This workflow is for testing a
local working tree only; use an immutable, checksum-pinned artifact for a
long-lived deployment.

## Marketplace and existing HACS installations

Home Assistant includes Marketplace starting with Core 2026.11. The chart
leaves initial setup and migration to Home Assistant. Older Core versions retain
an existing chart-installed HACS release. When the deployment selects Core
2026.11.0 or a newer stable release, the reconciler removes the old release
directory recorded in the chart’s ownership file.
It preserves development checkouts and symlinks. Core migrates the HACS storage,
repository metadata and dashboard resources during startup. Keep a native backup
from the older release for rollback. [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/)

Use the chart’s checksum-pinned remote integration mechanism for components
whose exact version the deployment manages.

## Upgrades and removal

Custom integrations execute inside Home Assistant and are coupled to its
internal Python APIs. Before upgrading Home Assistant, verify every configured
integration against the proposed exact Home Assistant version. The deployment
mechanism verifies artifact identity; it cannot establish compatibility or
trustworthiness.

To upgrade an integration, change its immutable URL, digest, and archive path
together, then run the normal OpenTofu and Helm workflow. The pod-template
checksum changes and forces a Home Assistant rollout.

Before removing an integration from the list, remove its config entries from
Home Assistant when possible. Otherwise Home Assistant retains those entries
and reports that their integration code is missing after the next rollout.
