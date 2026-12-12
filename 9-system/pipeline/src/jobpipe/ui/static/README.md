# Static files of the web UI

Served at `/static/`. Nothing loads from a CDN, so the UI works offline and inside
Obsidian (Custom Frames).

| File | What | Version | From |
|---|---|---|---|
| `htmx.min.js` | htmx | 2.0.11 | https://cdn.jsdelivr.net/npm/htmx.org@2.0.11/dist/htmx.min.js |
| `echarts.min.js` | Apache ECharts | 6.1.0 | https://cdn.jsdelivr.net/npm/echarts@6.1.0/dist/echarts.min.js |
| `app.css` | the UI's own look | | written here |

SHA-256 when vendored (2026-12-04):

- `htmx.min.js` d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717
- `echarts.min.js` b66b25aeb4df84e33199dc21694014d336d222cbd9deb0e5a7c14bd6aa0d0fd0

To update one, download the new version from the same place, replace the file and
change this table.
