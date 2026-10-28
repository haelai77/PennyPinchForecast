# Hosting from the laptop alongside GitHub Pages

**Checked: 28 October 2026. Proposal: one separate finance subdomain, serving both app and API from the laptop.**

## How the domain fits together

GitHub Pages hosts static HTML, CSS and JavaScript; it cannot run the private bank-integration backend. [GitHub Pages overview](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)

Use `finance.example.com` as an **illustrative placeholder**, not the owner's actual hostname. Preserve the existing apex/`www` website records; assign the finance hostname its own destination. GitHub documents independent custom subdomains. [Custom domains](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/about-custom-domains-and-github-pages)

```mermaid
flowchart TB
    Browser[Owner's browser] --> Public[Existing domain or www]
    Public --> Pages[Existing GitHub Pages site]
    Browser --> Finance[finance.example.com]
    Finance --> Gate[Identity check]
    Gate --> Tunnel[Outbound tunnel]
    Tunnel --> App[App and API on laptop]
    App --> DB[(Local financial database)]
    App --> Providers[Bank provider and Trading 212]
```

DNS maps hostnames, not URL paths or local ports. Pointing a public record at `localhost` or a home LAN address cannot make this laptop reachable from another network. Hosting under `example.com/finance` would require an HTTP proxy/router in front of the existing site; a separate hostname is simpler.

## Compare access options

| Approach | Benefits | Trade-offs | Fit |
| --- | --- | --- | --- |
| **Cloudflare Tunnel + identity gate** | Stable hostname; outbound connection avoids inbound router ports/public origin IP | Requires Cloudflare domain setup; proxy handles traffic; access policy needs configuring | Best match for a normal browser URL on the owned domain |
| **Private Tailscale network** | Good for personal devices; app need not be publicly reachable | Clients/network membership required; custom domain and bank callback compatibility need a separate design | Strong alternative if private phone/laptop access matters more than a public hostname |
| **Public IP + dynamic DNS + port forwarding** | Direct control without a tunnel provider | Router rules, TLS renewal, changing IPs; carrier-grade NAT can block inbound access | Avoid for the initial project |

Cloudflare documents outbound-only connections and public-hostname routing. Publishing does **not** itself restrict viewers. [Tunnel fundamentals](https://developers.cloudflare.com/tunnel/concepts/), [Access requirement](https://developers.cloudflare.com/cloudflare-one/networks/routes/add-routes/)

Tailscale currently offers a free personal plan; confirm current terms when choosing it. It is an alternative network design, not an automatic drop-in for the public hostname in the diagram. [Personal plan](https://tailscale.com/docs/account/manage-plans/free-plans-discounts)

## Cloudflare prerequisites and limits

- The standard published-application setup requires a domain added to Cloudflare. Do not assume the registrar is also the current DNS host.
- If moving authoritative DNS, first inventory **all** existing records, including GitHub Pages, mail and verification records. Preserve them during any future move.
- Map the finance hostname to a named tunnel and the intended local HTTP service. Temporary random tunnel URLs are a poor fit for registered bank callback addresses.
- The laptop, app and tunnel must all be running. A DNS record cannot wake the laptop or supply an offline backend.

These requirements are supported by the [tunnel setup guide](https://developers.cloudflare.com/tunnel/get-started/) and [tunnel fundamentals](https://developers.cloudflare.com/tunnel/concepts/). No DNS zone was inspected or modified for this research.

## Proposed application boundaries

**One origin:** serve UI and API at the finance hostname. Keep the current public static website as a separate project. Splitting a Pages frontend from the laptop API is possible, but introduces CORS and cross-origin session configuration without a clear initial benefit.

**Authentication:** allow only the owner through the identity gate; still validate the application's session and authorise access to every financial endpoint. A hidden URL is not access control.

**Bank callback:** use a stable registered HTTPS URL and validate one-time state. Browser redirects may work behind the owner's gate, but must be tested across the actual mobile bank flow. Server-to-server webhooks cannot satisfy an interactive login; if needed later, design a narrow signed webhook route. Do not publish an unrestricted API to solve callback failures.

**Data:** keep keys and database on the backend, bind the service locally where practical, disable shared caching of authenticated financial responses, and exclude private records and backups from Git. The tunnel provider is part of the trust boundary; this is laptop hosting, not wholly on-device processing.

## Operating model

| Event | Expected behaviour |
| --- | --- |
| Laptop asleep/offline | App unavailable remotely; no bank polling |
| Laptop wakes | One catch-up sync, respecting provider limits |
| Bank consent expires | Display last sync and reconnect action |
| App restarted | Durable data survives; no duplicate import |
| Battery use | Manual or infrequent sync; no continual forecast training |

**Before setup:** confirm domain/DNS provider, chosen hostname, personal versus managed laptop/network constraints, owner login identity, and acceptable offline behaviour.
