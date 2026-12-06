# OpenRemote – auto-updating remote jobs board
1. Create a GitHub repo and upload these files (keep the folder structure).
2. Settings → Pages → deploy from branch `main`, root.
3. Actions → "Update jobs" → Run workflow. After that it refreshes every 3 hours and the site updates itself.
Local test: `pip install -r requirements.txt && python scripts/fetch_jobs.py && python -m http.server`
Add a source: write a generator in scripts/fetch_jobs.py yielding the same fields and add it to the tuple in main().
