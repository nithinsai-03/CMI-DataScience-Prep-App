# Alwaysdata Free deployment

This route is for a small, noncommercial learner pilot. The [Free plan](https://help.alwaysdata.com/en/docs/admin-billing/billing/public-cloud-prices/) has 1 GB of storage, 256 MB of RAM and one-quarter CPU. Its storage holds the SQLite account databases and uploaded PDFs. Monitor the quota and keep your own backups.

## Prepare the hosting account

1. Create an Alwaysdata Free account and note its account name. The free website address is `https://<account>.alwaysdata.net`.
2. Open an Alwaysdata SSH console and run:

   ```sh
   git clone https://github.com/nithinsai-03/CMI-DataScience-Prep-App.git ~/cmi-studio
   cd ~/cmi-studio
   python -m pip install --user -r requirements-alwaysdata.txt
   mkdir -m 700 ~/cmi-studio-data
   ```

3. In **Web → Sites → Add a site**, add `<account>.alwaysdata.net`. Choose **Python WSGI**, Python 3.11 or newer, application path `/home/<account>/cmi-studio/wsgi.py`, and working directory `/home/<account>/cmi-studio`. Enable the site's HTTP-to-HTTPS redirect. Alwaysdata's wildcard certificate covers this address.
4. Set these site environment variables in the same screen:

   | Key | Value |
   |---|---|
   | `STUDIO_DATA` | `/home/<account>/cmi-studio-data` |
   | `STUDIO_ORIGIN` | `https://<account>.alwaysdata.net` |
   | `STUDIO_SECURE_COOKIE` | `1` |
   | `STUDIO_INVITE` | A private random invitation code that you generate and share only with invited learners |

   Generate the invitation code on the host with `python -c 'import secrets; print(secrets.token_urlsafe(32))'`. Enter it in the site settings; do not put it in Git or send it in chat.

## Verify

Open `https://<account>.alwaysdata.net/health` and check that it returns `{"ok": true}`. Create one test account using the invitation code, open its PYQ library, and submit a practice answer. Sign out and in to check persistence. Uploaded text PDFs use the `pypdf` fallback when Poppler is unavailable; scanned PDFs require OCR tools and may be unavailable on this host.

The [Alwaysdata Python guide](https://help.alwaysdata.com/en/docs/web-hosting/languages/python/configuration/) describes its WSGI application path and site environment settings. Free accounts must sign in to the administration interface at least once every 120 days during their first year to avoid suspension.
