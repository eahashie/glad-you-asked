---
id: traffic-spikes
title: How scaling works during traffic spikes
updated: 2026-10-15
owner: Product
audience: ok to share
---

# How scaling works during traffic spikes

Growth and Scale plans add servers on their own when a site gets busy. Starter does not.

## How it works
1. We check how busy the servers are every 30 seconds.
2. When they pass 70% busy for 2 checks in a row, we add a server.
3. A new server is ready in about 90 seconds.
4. When traffic drops for 15 minutes, we remove the extra servers.

A load balancer is included with Growth and Scale. It spreads visitors across the servers.

## Planned busy days
For events like Black Friday, customers can schedule extra servers ahead of time so they are already running. We ask for 5 business days notice.

## Limits
Growth stops at 12 servers and Scale stops at 60. Scaling will not fix a slow database or slow code, so ask what is actually causing the crash.
