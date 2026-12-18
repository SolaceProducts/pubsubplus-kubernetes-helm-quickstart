# Configuration of Insights

To configure Insights, edit the Insights section of the Helm values. For more ways to override default chart values,
refer
to [Customizing the Helm Chart Before Installing](https://helm.sh/docs/intro/using_helm/#customizing-the-chart-before-installing).

Please ensure that the values are updated accordingly for each new broker deployment.

For reference, see `pubsubplus/values.yaml` from [values.yaml](values.yaml).

| Parameter                                     | Description                                                                                         | Default                                      |
|-----------------------------------------------|-----------------------------------------------------------------------------------------------------|----------------------------------------------|
| `enabled`                                     | Should be set to `true` if you want Insights enabled on the broker.                                 | `false`                                      |
| `environmentVariables`                        | Environment variables for configuring the Insights Agent                                            |                                              |
| `environmentVariables.INSIGHTS_AGENT_API_KEY` | The API key for your Solace Insights subscription. Available from the Solace Cloud Console. Required in standard mode; optional when `forwarding.enabled=true`. |                                              |
| `environmentVariables.INSIGHTS_AGENT_SITE`    | The site location where broker metrics and logs will flow. Available from the Solace Cloud Console. Required in standard mode; optional when `forwarding.enabled=true`. |                                              |
| `environmentVariables.INSIGHTS_AGENT_TAGS`    | Tags for metrics and logs. Available from the Solace Cloud Console.                                 |                                              |
| `image.repository`                            | The image repository for the Insights Agent container. Use `gcr.io/gcp-maas-prod/solace-insights-agent-fips` with the FIPS broker image, see [FIPS brokers](#fips-brokers). | `gcr.io/gcp-maas-prod/solace-insights-agent` |
| `image.tag`                                   | The image tag for the Insights Agent container                                                      | `latest`                                     |
| `image.pullSecretName`                        | The name of the image pull secret for the Insights Agent container                                  | `gcr-reg-secret`                             |
| `image.pullPolicy`                            | Image pull policy for the Insights Agent container (`Always`, `IfNotPresent`, `Never`). Set to `IfNotPresent`/`Never` for air-gapped clusters with pre-loaded images. | `Always`            |
| `resources.requests.cpu`                      | The minimum CPU resource required by the `insights-agent` container.                                | `200m`                                       |
| `resources.requests.memory`                   | The minimum memory resource required by the `insights-agent` container (must use `Mi`/`Gi` units).  | `256Mi`                                      |
| `resources.limits.cpu`                        | Max CPU for the `insights-agent` container. Used verbatim if set; otherwise computed as a fixed `200m` base plus a per-`solace.size` OTel headroom (raised to `requests.cpu` if that is higher). | computed       |
| `resources.limits.memory`                     | Max memory for the `insights-agent` container. Used verbatim if set; otherwise computed as a fixed `256Mi` base plus a per-`solace.size` OTel headroom (raised to `requests.memory` if that is higher). | computed   |
| `forwarding.enabled`                          | Set `true` to enable Insights Agent Pro (third-party forwarding via the co-resident OTel collector). | `false`                                     |
| `forwarding.otelConfig`                       | Inline `otel-config.yaml` content for all nodes. Required when `forwarding.enabled=true` unless per-node configs are set; rendered into a chart-managed Secret. | `""`        |
| `forwarding.otelConfigPrimary`                | Per-node `otel-config.yaml` for the primary node (pod-0) in an HA deployment. Falls back to `forwarding.otelConfig` when empty. | `""`                       |
| `forwarding.otelConfigBackup`                 | Per-node `otel-config.yaml` for the backup node (pod-1) in an HA deployment. Falls back to `forwarding.otelConfig` when empty. | `""`                        |
| `forwarding.otelConfigMonitor`                | Per-node `otel-config.yaml` for the monitor node (pod-2) in an HA deployment. Falls back to `forwarding.otelConfig` when empty. | `""`                       |
| `forwarding.logsConfig`                       | Inline `logs.yml` to override the agent's `/etc/datadog-agent/conf.d/solace.d/logs.yml` (rendered into a chart-managed ConfigMap, same for all nodes). Only takes effect when `forwarding.enabled=true`. | `""`        |

## Resource limits per broker size

When `resources.limits` are not set, the chart computes them as a **fixed agent base**
(`256Mi` / `200m`) plus a per-`solace.size` headroom for the co-resident OTel collector. The
base is fixed (independent of `requests`), so these are stable per-size values — and the
recommended **minimums** if you choose to set `resources.limits` explicitly:

| `solace.size` | `resources.limits.memory` | `resources.limits.cpu` | Derived `INSIGHTS_AGENT_GOMEMLIMIT` |
|---------------|---------------------------|------------------------|-------------------------------------|
| `dev`         | `768Mi`                   | `700m`                 | `409MiB`                            |
| `prod1k`      | `1280Mi`                  | `700m`                 | `819MiB`                            |
| `prod10k`     | `2304Mi`                  | `1200m`                | `1638MiB`                           |
| `prod100k`    | `4352Mi`                  | `2200m`                | `3276MiB`                           |
| `prod200k`    | `5888Mi`                  | `2200m`                | `4505MiB`                           |

Notes:

- The chart renders CPU in cores (e.g. `0.7`), which Kubernetes displays as `700m` — both are equivalent.
- The computed limit does **not** track `resources.requests`: raising requests below the value above leaves the limit unchanged. If a request *exceeds* the computed limit, the limit is raised to the request so the manifest stays valid (`limit >= request`).
- **Guaranteed QoS:** to run the agent with `requests == limits`, set `resources.requests` to the row above for your `solace.size` and leave `resources.limits` unset — the computed limit will equal your requests.
- If you set `resources.limits` explicitly they are used **verbatim** and are **not** validated against these minimums; set them at or above the row for your `solace.size` so the OTel collector has enough memory in forwarding mode.
- The `INSIGHTS_AGENT_GOMEMLIMIT` column applies only in forwarding mode and reflects the computed-limits case (80% of the memory headroom); see [Forwarding-only](#forwarding-only-via-otel-collector-no-datadog-saas-push).

## Forwarding modes

The chart natively supports the Insights forwarding modes. Each is a single
`helm install -f values.yaml` — no out-of-band `kubectl create secret` or `kubectl patch`
is required, and the configuration survives `helm upgrade`. (Note: applying a *change* to
`otelConfig`/`logsConfig` on a later upgrade needs an agent restart — see
[Applying otelConfig / logsConfig changes after an upgrade](#applying-otelconfig--logsconfig-changes-after-an-upgrade).)

### Standard (direct to Datadog SaaS)

The default. The agent ships metrics and logs straight to Datadog SaaS.

```yaml
insights:
  enabled: true
  environmentVariables:
    INSIGHTS_AGENT_API_KEY: "<your-api-key>"
    INSIGHTS_AGENT_SITE: "datadoghq.com"
    INSIGHTS_AGENT_TAGS: "<your-tags>"
```

### Forwarding-only (via OTel collector, no Datadog SaaS push)

Routes metrics and logs through the co-resident OpenTelemetry collector. Supply the
collector config inline with `forwarding.otelConfig` (rendered into a chart-managed Secret).

The collector's Go memory limit (`INSIGHTS_AGENT_GOMEMLIMIT`) is set automatically in
forwarding mode: the chart derives it as 80% of the agent memory headroom (the effective
memory limit minus the fixed `256Mi` base), i.e. 80% of the per-`solace.size` headroom when
limits are computed, or 80% of `limits.memory - 256Mi` when limits are explicit. Measuring
from the fixed base (not `requests`) means `requests == limits` does not zero the headroom.
To override the derived value, set `INSIGHTS_AGENT_GOMEMLIMIT` (e.g. `"410MiB"`) under
`environmentVariables`. If you set an explicit `resources.limits.memory` at or below the
`256Mi` base, the chart cannot derive a value and fails fast — set `INSIGHTS_AGENT_GOMEMLIMIT`
explicitly or raise the limit.

> **Note on resource limits and `solace.systemScaling`:** when `resources.limits` are not
> set, the chart computes the `insights-agent` limits as the fixed base plus a headroom
> selected by `solace.size`. If you scale the broker with `solace.systemScaling` (which makes
> the chart ignore `solace.size`), that headroom falls back to the `solace.size` default tier
> and will not track your actual broker size — set `insights.resources.limits` explicitly to
> size the agent for a custom-scaled broker.

```yaml
insights:
  enabled: true
  environmentVariables:
    # INSIGHTS_AGENT_API_KEY and INSIGHTS_AGENT_SITE are not required in forwarding mode.
    INSIGHTS_AGENT_TAGS: "<your-tags>"
  forwarding:
    enabled: true
    otelConfig: |
      receivers:
        datadog:
          endpoint: localhost:6000
      exporters:
        # ...your exporters...
      service:
        pipelines:
          # ...your pipelines...
```

### Forwarding + Datadog push (dual-write)

Forwards through the OTel collector and also dual-writes to Datadog SaaS. Dual-write is
not a separate chart setting — it is driven entirely by three agent env vars that you
provide under `insights.environmentVariables`; the chart passes them through verbatim.
Substitute your Datadog site for `<site>` (e.g. `datadoghq.com`) and your real API keys.

```yaml
insights:
  enabled: true
  environmentVariables:
    # INSIGHTS_AGENT_API_KEY and INSIGHTS_AGENT_SITE are not required in forwarding mode.
    INSIGHTS_AGENT_TAGS: "<your-tags>"
    # ── dual-write to Datadog SaaS (passed through to the agent verbatim) ──
    INSIGHTS_AGENT_LOGS_ENABLED: "true"
    INSIGHTS_AGENT_ADDITIONAL_ENDPOINTS: '{"https://app.datadoghq.com":["REAL_DD_KEY_1","REAL_DD_KEY_2"]}'
    INSIGHTS_AGENT_LOGS_CONFIG_ADDITIONAL_ENDPOINTS: '[{"api_key":"REAL_DD_KEY_1","host":"agent-http-intake.logs.datadoghq.com","use_compression":true,"compression_level":2},{"api_key":"REAL_DD_KEY_2","host":"agent-http-intake.logs.datadoghq.com","use_compression":true,"compression_level":2}]'
  forwarding:
    enabled: true
    otelConfig: |
      receivers:
        datadog:
          endpoint: localhost:6000
      # ...
```

### Overriding the agent log-collection config (`logs.yml`)

In forwarding mode you can replace the Datadog agent's Solace log-collection config
(`/etc/datadog-agent/conf.d/solace.d/logs.yml`). Supply it inline with `forwarding.logsConfig`
(rendered into a chart-managed ConfigMap and mounted over that single file). This only takes
effect when `forwarding.enabled=true`.

```yaml
insights:
  enabled: true
  environmentVariables:
    # INSIGHTS_AGENT_API_KEY and INSIGHTS_AGENT_SITE are not required in forwarding mode.
    INSIGHTS_AGENT_TAGS: "<your-tags>"
  forwarding:
    enabled: true
    otelConfig: |
      service: {}
    logsConfig: |
      logs:
        - type: file
          path: /jail/logs/*.log
          service: solace
          source: solace
```

### HA deployments: per-node OTel config

In an HA deployment (`solace.redundancy=true`) the broker runs three nodes — primary
(pod-0), backup (pod-1), and monitor (pod-2). If each node needs a different
`otel-config.yaml` (for example, an auto-generated config whose only per-node difference
is the `ha_role` attribute), supply one config per node:

- `forwarding.otelConfigPrimary` → pod-0
- `forwarding.otelConfigBackup` → pod-1
- `forwarding.otelConfigMonitor` → pod-2

The chart renders them into a single Secret under per-pod keys
(`otel-config-<release>-pubsubplus-<ordinal>.yaml`) and each pod mounts its own via
`subPathExpr` keyed on the pod name (`metadata.name`, available on all Kubernetes
versions). A node with an empty per-node value falls back to `forwarding.otelConfig`, so
you can also set just one or two of them. `logsConfig` is always shared across all nodes.

Because these values are whole files, load them with `--set-file` instead of pasting
(avoids indentation mistakes and keeps the generated files intact):

```bash
helm install my-release pubsubplus \
  -f values.yaml \
  --set solace.redundancy=true \
  --set insights.enabled=true \
  --set-file insights.forwarding.otelConfigPrimary=./otel-primary.yaml \
  --set-file insights.forwarding.otelConfigBackup=./otel-backup.yaml \
  --set-file insights.forwarding.otelConfigMonitor=./otel-monitor.yaml \
  --set-file insights.forwarding.logsConfig=./logs.yaml
```

Keep the stable settings (`forwarding.enabled: true`, `environmentVariables`, image, etc.)
in `values.yaml`; `--set-file` overrides the matching keys with each file's contents.
(`--set-file` also works for the single-config keys, e.g.
`--set-file insights.forwarding.otelConfig=./otel-config.yaml` in non-HA deployments.)

### Applying `otelConfig` / `logsConfig` changes after an upgrade

`otelConfig` and `logsConfig` are mounted into the `insights-agent` container as single files
via `subPath`/`subPathExpr`. Kubernetes does **not** live-update `subPath` mounts, and the
chart does not roll the broker pods on a config-only change. So when a `helm upgrade` changes
only `otelConfig` or `logsConfig`, the chart-managed Secret/ConfigMap is updated, but the
**running agents keep using the old config** until their container restarts. The agent picks up
the new config the next time the `insights-agent` container starts.

> **Wait for propagation first.** After the `helm upgrade`, the kubelet needs a short interval
> (up to ~1 minute) to sync the updated Secret/ConfigMap onto the node. Restart the container
> *after* that interval — restarting too early can re-mount the old content.

Choose one of these to apply the change:

**Option A — restart only the agent (no broker restart).** Restart the `insights-agent`
container in place; the broker container and the pod are left untouched (no HA failover). Run
this on every broker pod (all three in an HA deployment):

```bash
kubectl exec <release>-pubsubplus-<ordinal> -c insights-agent -n <namespace> -- kill 1
```

The container restarts (its `restartCount` increments) within the same pod and re-mounts the
updated config. Use this when you do not want the broker to restart.

**Option B — recreate the pods (broker restarts too).** Roll the StatefulSet; each pod is
recreated with a fresh volume, so the new config is guaranteed to take effect. In an HA
deployment this is a rolling restart (one pod at a time, with the usual primary/backup
failover):

```bash
kubectl rollout restart statefulset/<release>-pubsubplus -n <namespace>
```

Use this when a broker restart is acceptable.

## FIPS brokers

When the broker runs the FIPS broker image, run the FIPS build of the Insights Agent next to
it. It is published in its own repository, `gcr.io/gcp-maas-prod/solace-insights-agent-fips`,
with the same tags as the standard agent: `latest` follows the latest release, and each
release is also tagged with its version. Only the repository changes; it is in the same
registry, so the same pull secret works:

```yaml
insights:
  enabled: true
  image:
    repository: gcr.io/gcp-maas-prod/solace-insights-agent-fips
    # Pin a release in production, e.g. <version>
    tag: latest
  environmentVariables:
    INSIGHTS_AGENT_API_KEY: "<your-api-key>"
    INSIGHTS_AGENT_SITE: "datadoghq.com"
    INSIGHTS_AGENT_TAGS: "<your-tags>"
```

The default repository stays on the standard agent; the chart does not pick the FIPS build
for you. The first FIPS releases were published as `.fips` tags (for example `0.9.86.fips`)
in the standard repository. Those tags stay where they are but no longer receive releases, so
move to the `-fips` repository to get new ones.

How the FIPS build differs from the standard one:

- It is based on the Datadog Agent FIPS image, and its OTel collector is built with the Go
  Cryptographic Module. As of release 0.9.86 these are the OpenSSL FIPS provider 3.1.2 (CMVP
  certificate #4985) and the Go Cryptographic Module v1.0.0 (CMVP certificate #5247). TLS key
  exchange is limited to FIPS-approved groups.
- The agent verifies the TLS certificates of the Datadog endpoints it sends to; the standard
  build skips that check. Behind a TLS-inspecting proxy the agent would have to trust the
  proxy's CA. It reads `SSL_CERT_FILE`, which can be set under `environmentVariables`, but the
  chart cannot mount a CA file into the `insights-agent` container yet, so the FIPS build can't
  send to Datadog through such a proxy with this chart.
- The OTel collector used for [forwarding](#forwarding-modes) contains only the components
  that Insights forwarding needs:
  - receivers: `datadog`, `file_log`, `nop`
  - processors: `attributes`, `batch`, `cumulative_to_delta`, `delta_to_cumulative`, `filter`,
    `interval`, `memory_limiter`, `resource`, `transform`
  - exporters: `otlp_grpc`, `otlp_http`, `prometheus_remote_write`, `splunk_hec`, `nop`
  - extensions: `file_storage`, `health_check`, `oauth2client`

  The older names (`otlp`, `otlphttp`, `filelog`, `cumulativetodelta`, `deltatocumulative`,
  `prometheusremotewrite`) also work, so existing configs don't need renaming. A
  `forwarding.otelConfig` that uses any other component (for example the `debug` exporter)
  fails to start. The exporters accept `tls.insecure_skip_verify`, but it turns off certificate
  checks; give them your CA instead, inline as `tls.ca_pem` in `forwarding.otelConfig`, or as a
  file with `tls.ca_file`.

To check that a pod runs the FIPS build:

```bash
kubectl exec <release>-pubsubplus-<ordinal> -c insights-agent -n <namespace> -- printenv SOLACE_DATADOG_AGENT_VARIANT
```

It prints `fips` for the FIPS build and `standard` for the standard one.
