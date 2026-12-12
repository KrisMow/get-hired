"""The web UI beside Obsidian: a local FastAPI + HTMX app over the vault.

It keeps no data of its own. Reads go straight to the vault through the read-only
readers in `data`; every write runs a pipeline command (`commands`). It never reads
or serves a path `layout.is_private` covers.

  app.py        the FastAPI app, its guards and one router per screen (screens/)
  shell.py      the page shell every screen renders into: sidebar, header, filter
  data.py       read-only readers of the vault (notes, settings, runs)
  commands.py   run a pipeline command as a subprocess and read its JSON body
  guards.py     Host, Origin and HX-Request checks (no other site can press a button)
  cli.py        the `jobpipe-ui` command
"""
